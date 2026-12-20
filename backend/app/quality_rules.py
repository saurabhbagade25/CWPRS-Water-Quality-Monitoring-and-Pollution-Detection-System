"""
Water-quality classification.

This is a transparent rule-based model so the system works out of the box.
To plug in a trained scikit-learn model later, replace `analyze()` and keep the
same return shape (status, confidence, issue, solution, score, per-sensor status).

NOTE: thresholds below are typical drinking/surface-water guideline values.
The MQ-136 (H2S) thresholds depend on your circuit/calibration - adjust them.
"""
from dataclasses import dataclass

# (normal_range, watch_range) - outside watch range => Alert
THRESHOLDS = {
    "ph":          {"normal": (6.5, 8.5),  "watch": (6.0, 9.0)},
    "turbidity":   {"normal": (0.0, 5.0),  "watch": (0.0, 10.0)},   # NTU
    "tds":         {"normal": (0.0, 500.0), "watch": (0.0, 900.0)},  # mg/L
    "temperature": {"normal": (10.0, 30.0), "watch": (5.0, 35.0)},   # deg C
    "mq136":       {"normal": (0.0, 1.0),  "watch": (0.0, 1.8)},     # V
}

LABELS = {
    "ph": "pH",
    "turbidity": "Turbidity",
    "tds": "TDS",
    "temperature": "Temperature",
    "mq136": "MQ-136 Gas",
}

UNITS = {"ph": "", "turbidity": "NTU", "tds": "mg/L", "temperature": "°C", "mq136": "calibrated response"}

SOLUTIONS = {
    "ph": "Check for acidic/alkaline discharge upstream and neutralise before use.",
    "turbidity": "Filter or let the sample settle; check for sediment or runoff sources.",
    "tds": "High dissolved solids detected. Consider reverse osmosis or dilution; inspect for industrial discharge.",
    "temperature": "Abnormal temperature. Check for thermal discharge or sensor placement.",
    "mq136": "Elevated sulfide gas. Possible sewage or organic decay; aerate and inspect the source.",
}

ISSUE_NAMES = {
    "ph": "abnormal pH",
    "turbidity": "high turbidity",
    "tds": "high dissolved solids",
    "temperature": "abnormal temperature",
    "mq136": "elevated sulfide (H2S) gas",
}


def sensor_status(key: str, value: float) -> str:
    t = THRESHOLDS[key]
    if t["normal"][0] <= value <= t["normal"][1]:
        return "Normal"
    if t["watch"][0] <= value <= t["watch"][1]:
        return "Watch"
    return "Alert"


@dataclass
class Analysis:
    status: str
    confidence: int
    issue: str
    solution: str
    score: int
    sensor_status: dict


def analyze(values: dict) -> Analysis:
    """values: dict with keys ph, turbidity, tds, temperature, mq136"""
    statuses = {k: sensor_status(k, values[k]) for k in THRESHOLDS}
    alerts = [k for k, s in statuses.items() if s == "Alert"]
    watches = [k for k, s in statuses.items() if s == "Watch"]

    score = max(0, 100 - 25 * len(alerts) - 8 * len(watches))

    if alerts:
        status = "Polluted"
        names = ", ".join(ISSUE_NAMES[k] for k in alerts)
        issue = f"Pollution indicators detected: {names}"
        solution = " ".join(SOLUTIONS[k] for k in alerts)
        confidence = min(99, 80 + 5 * len(alerts))
    elif watches:
        status = "Needs Attention"
        names = ", ".join(ISSUE_NAMES[k] for k in watches)
        issue = f"Some readings are borderline: {names}"
        solution = " ".join(SOLUTIONS[k] for k in watches)
        confidence = 85
    else:
        status = "Acceptable"
        issue = "No significant pollution detected"
        solution = "Water quality parameters are within acceptable range."
        confidence = 94

    return Analysis(status, confidence, issue, solution, score, statuses)


def range_text(key: str) -> str:
    low, high = THRESHOLDS[key]["normal"]
    unit = f" {UNITS[key]}" if UNITS[key] else ""
    if low == 0:
        return f"≤ {high:g}{unit}"
    return f"{low:g} – {high:g}{unit}"
