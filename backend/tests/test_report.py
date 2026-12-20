from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.report import build_pdf, compute_summary, make_chart


def _readings():
    now = datetime.now(timezone.utc)
    values = [
        (7.1, 3.2, 275, 24.8, 0.41),
        (7.2, 3.5, 278, 25.1, 0.44),
        (7.3, 3.8, 281, 25.6, 0.46),
    ]
    return [SimpleNamespace(timestamp=now - timedelta(hours=2-i), ph=ph, turbidity=turbidity,
                            tds=tds, temperature=temperature, mq136=mq136)
            for i, (ph, turbidity, tds, temperature, mq136) in enumerate(values)]


def test_matplotlib_chart_flowable_and_pdf_report():
    chart = make_chart("Sensor trend", ["10:00", "11:00"], [
        {"values": [1.0, 2.0], "color": "#159b78"},
        {"values": [0.5, 1.5], "color": "#d46b6b", "dash": True},
    ], 400, 150, note="safe range")
    assert chart.drawWidth == 400
    summary = compute_summary(_readings(), 24)
    pdf = build_pdf(summary, "Test User")
    assert pdf.startswith(b"%PDF-")
