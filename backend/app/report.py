"""
Report generation (summary statistics + PDF with charts).
Pure Python / reportlab - no web framework imports, so it is easy to test.
"""
import io
import math
import os
from datetime import datetime, timezone
from statistics import mean

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from . import quality_rules as ml

KEYS = ["ph", "turbidity", "tds", "temperature", "mq136"]
SENSOR_COLORS = {
    "ph": "#159b78",
    "turbidity": "#d7a83e",
    "tds": "#4c9bd8",
    "temperature": "#d46b6b",
    "mq136": "#a678c4",
}
STATUS_COLORS = {  # (background, text)
    "Normal": ("#d9f1df", "#18733c"),
    "Watch": ("#f8e6c3", "#9a5c00"),
    "Alert": ("#f4cccc", "#a52222"),
}
BRAND = colors.HexColor("#075f4d")


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _values(r) -> dict:
    return {k: float(getattr(r, k)) for k in KEYS}


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
def compute_summary(readings: list, hours: int, max_points: int = 200) -> dict:
    """readings: SensorReading-like objects ordered oldest -> newest."""
    n = len(readings)
    latest = readings[-1]
    analyses = [ml.analyze(_values(r)) for r in readings]
    latest_analysis = analyses[-1]
    scores = [a.score for a in analyses]

    sensors = []
    for k in KEYS:
        vals = [float(getattr(r, k)) for r in readings]
        low, high = ml.THRESHOLDS[k]["normal"]
        sensors.append(
            {
                "key": k,
                "name": ml.LABELS[k],
                "unit": ml.UNITS[k],
                "latest": vals[-1],
                "min": min(vals),
                "avg": round(mean(vals), 2),
                "max": max(vals),
                "status": ml.sensor_status(k, vals[-1]),
                "normal_low": low,
                "normal_high": high,
                "normal_range": ml.range_text(k),
            }
        )

    trend = "Stable"
    if n >= 4:
        half = n // 2
        diff = mean(scores[half:]) - mean(scores[:half])
        trend = "Improving" if diff > 3 else "Declining" if diff < -3 else "Stable"

    step = max(1, math.ceil(n / max_points))
    idx = list(range(0, n, step))
    if idx[-1] != n - 1:
        idx.append(n - 1)
    series = [
        {
            "timestamp": _utc(readings[i].timestamp).isoformat(),
            **_values(readings[i]),
            "score": scores[i],
        }
        for i in idx
    ]

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "demo_readings": sum(bool(getattr(r, "is_demo", False)) for r in readings),
        "period": {
            "hours": hours,
            "start": _utc(readings[0].timestamp).isoformat(),
            "end": _utc(latest.timestamp).isoformat(),
            "count": n,
        },
        "overall": {
            "status": latest_analysis.status,
            "score": latest_analysis.score,
            "confidence": latest_analysis.confidence,
            "issue": latest_analysis.issue,
            "solution": latest_analysis.solution,
            "avg_score": round(mean(scores)),
            "min_score": min(scores),
            "trend": trend,
            "polluted_readings": sum(a.status == "Polluted" for a in analyses),
            "attention_readings": sum(a.status == "Needs Attention" for a in analyses),
        },
        "location": {
            "latitude": getattr(latest, "latitude", None),
            "longitude": getattr(latest, "longitude", None),
        },
        "sensors": sensors,
        "series": series,
    }


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------
def _nice_axis(lo: float, hi: float, ticks: int = 4):
    """Round the axis to tidy numbers. Returns (lo, hi, step)."""
    span = (hi - lo) or 1.0
    raw = span / ticks
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    lo_n = math.floor(lo / step) * step
    hi_n = math.ceil(hi / step) * step
    if hi_n == lo_n:
        hi_n = lo_n + step
    return lo_n, hi_n, step


def _n(x: float) -> str:
    """Compact number: max 2 decimals, no trailing zeros."""
    return f"{x:.2f}".rstrip("0").rstrip(".")


def _fmt_for(span: float) -> str:
    return "%.0f" if span >= 20 else "%.1f" if span >= 2 else "%.2f"


def make_chart(title, labels, series, width, height, vmin=None, vmax=None, note=None):
    """Render a Matplotlib chart as a ReportLab flowable for PDF reports."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    n = len(labels)
    all_values = [value for item in series for value in item["values"]]
    if not all_values:
        raise ValueError("Chart series cannot be empty")
    if vmin is not None and vmax is not None:
        lo, hi = vmin, vmax
    else:
        raw_lo = min(all_values) if vmin is None else vmin
        raw_hi = max(all_values) if vmax is None else vmax
        pad = (raw_hi - raw_lo) * 0.08 or 1.0
        if vmin is None:
            raw_lo = max(0.0, raw_lo - pad) if min(all_values) >= 0 else raw_lo - pad
        if vmax is None:
            raw_hi += pad
        lo, hi, _ = _nice_axis(raw_lo, raw_hi)

    figure = Figure(figsize=(width / 72, height / 72), dpi=144, facecolor="white")
    axis = figure.add_subplot(1, 1, 1)
    x_values = list(range(n))
    for item in series:
        axis.plot(
            x_values,
            item["values"],
            color=item["color"],
            linewidth=1.4 if not item.get("dash") else 0.9,
            linestyle="--" if item.get("dash") else "-",
            marker="o" if n <= 30 and not item.get("dash") else None,
            markersize=2.2,
        )
    axis.set_title(title, loc="left", color="#0b3d33", fontsize=8, fontweight="bold", pad=8)
    if note:
        axis.text(1.0, 1.04, note, transform=axis.transAxes, ha="right", va="bottom", fontsize=6, color="#a52222")
    axis.set_xlim(0, max(n - 1, 1))
    axis.set_ylim(lo, hi)
    tick_step = max(1, math.ceil(n / 6))
    ticks = list(range(0, n, tick_step))
    if n and ticks[-1] != n - 1:
        ticks.append(n - 1)
    axis.set_xticks(ticks, [labels[index] for index in ticks])
    axis.tick_params(axis="both", labelsize=6, length=2, colors="#53635d")
    axis.grid(axis="y", color="#dfe8e4", linewidth=0.5)
    axis.set_axisbelow(True)
    for side in ("top", "right"):
        axis.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        axis.spines[side].set_color("#c9d8d2")
        axis.spines[side].set_linewidth(0.6)

    output = io.BytesIO()
    FigureCanvasAgg(figure).print_png(output)
    output.seek(0)
    return Image(output, width=width, height=height)


def _labels(series_pts, hours):
    fmt = "%H:%M" if hours <= 24 else "%d %b"
    out = []
    for p in series_pts:
        out.append(datetime.fromisoformat(p["timestamp"]).strftime(fmt))
    return out


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------
def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.grey)
    canvas.drawString(2 * cm, 1.1 * cm, "CWPRS - Integrated Water Quality & Pollution Detection System")
    canvas.drawRightString(A4[0] - 2 * cm, 1.1 * cm, f"Page {doc.page}")
    canvas.restoreState()


def build_pdf(summary: dict, user_name: str, image_path: str | None = None) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
        topMargin=1.8 * cm, bottomMargin=2 * cm, title="Water Quality Report",
        author="CWPRS",
    )
    styles = getSampleStyleSheet()
    body = styles["Normal"]
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], textColor=BRAND, spaceBefore=14, spaceAfter=6)
    small = ParagraphStyle("small", parent=body, fontSize=8.5, textColor=colors.HexColor("#4a5a55"))
    banner_title = ParagraphStyle("bt", parent=styles["Title"], textColor=colors.white, fontSize=20, alignment=0, spaceAfter=2)
    banner_sub = ParagraphStyle("bs", parent=body, textColor=colors.HexColor("#c5eee1"), fontSize=9)

    period, overall = summary["period"], summary["overall"]
    generated = datetime.fromisoformat(summary["generated_at"])
    start = datetime.fromisoformat(period["start"])
    end = datetime.fromisoformat(period["end"])
    loc = summary["location"]
    loc_text = (
        f"{loc['latitude']:.4f}, {loc['longitude']:.4f}"
        if loc["latitude"] is not None and loc["longitude"] is not None
        else "Not available"
    )
    width = A4[0] - 4 * cm

    story = []

    # --- Banner
    banner = Table(
        [[[Paragraph("CWPRS", banner_title),
           Paragraph("Integrated Water Quality &amp; Pollution Detection System", banner_sub)]]],
        colWidths=[width],
    )
    banner.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), BRAND),
        ("LEFTPADDING", (0, 0), (-1, -1), 14),
        ("TOPPADDING", (0, 0), (-1, -1), 12),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
    ]))
    story += [banner, Spacer(1, 10), Paragraph("Water Quality Analysis Report", styles["Heading1"])]
    if summary.get("demo_readings", 0):
        story += [Paragraph("Contains synthetic demo readings; not a live monitoring result.", small), Spacer(1, 6)]

    # --- Meta table
    meta = [
        ["Report ID", f"CWPRS-{generated.strftime('%Y%m%d-%H%M')}", "Generated by", user_name],
        ["Generated", generated.strftime("%d %b %Y, %H:%M UTC"), "Location", loc_text],
        ["Period", f"{start.strftime('%d %b %H:%M')} - {end.strftime('%d %b %H:%M')} UTC",
         "Readings", str(period["count"])],
    ]
    mt = Table(meta, colWidths=[2.4 * cm, 5.8 * cm, 2.6 * cm, width - 10.8 * cm])
    mt.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#4a5a55")),
        ("TEXTCOLOR", (2, 0), (2, -1), colors.HexColor("#4a5a55")),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("LINEBELOW", (0, -1), (-1, -1), 0.5, colors.HexColor("#c9d8d2")),
    ]))
    story += [mt, Spacer(1, 10)]

    # --- Overall result tiles
    ok = overall["status"] == "Acceptable"
    status_bg = "#d9f1df" if ok else "#f8e6c3" if overall["status"] == "Needs Attention" else "#f4cccc"
    tiles = [
        ["Overall Status", "Quality Score", "Average Score", "Trend", "Model Confidence"],
        [overall["status"], f"{overall['score']}%", f"{overall['avg_score']}%",
         overall["trend"], f"{overall['confidence']}%"],
    ]
    tt = Table(tiles, colWidths=[width * 0.24, width * 0.18, width * 0.18, width * 0.18, width * 0.22])
    tt.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef5f2")),
        ("BACKGROUND", (0, 1), (0, 1), colors.HexColor(status_bg)),
        ("FONTSIZE", (0, 0), (-1, 0), 7.5),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#4a5a55")),
        ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 1), (-1, 1), 12),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 1), (-1, 1), 8),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 8),
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#c9d8d2")),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d8d2")),
    ]))
    story += [tt]

    quality_note = (
        f"{overall['polluted_readings']} reading(s) flagged as polluted and "
        f"{overall['attention_readings']} needing attention out of {period['count']} in this period "
        f"(lowest score {overall['min_score']}%)."
    )
    story += [Spacer(1, 6), Paragraph(quality_note, small)]

    # --- Statistics table
    story.append(Paragraph("Sensor Statistics", h2))
    rows = [["Sensor", "Latest", "Min", "Avg", "Max", "Safe range", "Status"]]
    style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), BRAND),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ALIGN", (1, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d8d2")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f4f8f6")]),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    for i, s in enumerate(summary["sensors"], start=1):
        u = f" {s['unit']}" if s["unit"] else ""
        rows.append([s["name"], f"{_n(s['latest'])}{u}", _n(s["min"]), _n(s["avg"]),
                     _n(s["max"]), s["normal_range"], s["status"]])
        bg, fg = STATUS_COLORS[s["status"]]
        style_cmds += [
            ("BACKGROUND", (6, i), (6, i), colors.HexColor(bg)),
            ("TEXTCOLOR", (6, i), (6, i), colors.HexColor(fg)),
            ("FONTNAME", (6, i), (6, i), "Helvetica-Bold"),
        ]
    st = Table(rows, colWidths=[3.1 * cm, 2.5 * cm, 1.8 * cm, 1.8 * cm, 1.8 * cm, 3.2 * cm, width - 14.2 * cm])
    st.setStyle(TableStyle(style_cmds))
    story.append(st)

    # --- Charts
    series = summary["series"]
    labels = _labels(series, period["hours"])

    story.append(Paragraph("Trend Charts", h2))
    story.append(
        make_chart(
            "Water Quality Score (0-100)", labels,
            [{"values": [p["score"] for p in series], "color": "#159b78"}],
            width, 170, vmin=0, vmax=100,
        )
    )
    story.append(Spacer(1, 8))

    half = (width - 0.4 * cm) / 2
    charts = []
    for s in summary["sensors"]:
        k = s["key"]
        ser = [{"values": [p[k] for p in series], "color": SENSOR_COLORS[k]}]
        has_range = True
        ser.append({"values": [s["normal_high"]] * len(series), "color": "#d46b6b", "dash": True})
        if s["normal_low"] > 0:
            ser.append({"values": [s["normal_low"]] * len(series), "color": "#d46b6b", "dash": True})
        title = f"{s['name']}" + (f" ({s['unit']})" if s["unit"] else "")
        charts.append(make_chart(title, labels, ser, half, 150, note="- - safe limit"))
    grid = []
    for i in range(0, len(charts), 2):
        pair = charts[i:i + 2]
        if len(pair) == 1:
            pair.append("")
        grid.append(pair)
    gt = Table(grid, colWidths=[half + 0.2 * cm, half + 0.2 * cm])
    gt.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0),
                            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                            ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(gt)

    # --- Analysis
    analysis_block = [
        Paragraph("ML Analysis", h2),
        Paragraph(f"<b>Prediction:</b> {overall['status']} ({overall['confidence']}% confidence)", body),
        Spacer(1, 3),
        Paragraph(overall["issue"], body),
        Paragraph("Recommended Action", h2),
        Paragraph(overall["solution"], body),
    ]
    story.append(KeepTogether(analysis_block))

    # --- Latest sample image
    if image_path and os.path.exists(image_path):
        try:
            img = Image(image_path)
            iw, ih = img.imageWidth, img.imageHeight
            scale = min((10 * cm) / iw, (7 * cm) / ih)
            img.drawWidth, img.drawHeight = iw * scale, ih * scale
            story.append(KeepTogether([Paragraph("Latest Sample Image", h2), img]))
        except Exception:
            pass  # unsupported / corrupt image - skip it, keep the report

    story += [Spacer(1, 14),
              Paragraph("Generated automatically by the CWPRS monitoring system. "
                        "Thresholds follow common drinking/surface-water guidelines and should be "
                        "verified against local regulations.", small)]

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buf.getvalue()
