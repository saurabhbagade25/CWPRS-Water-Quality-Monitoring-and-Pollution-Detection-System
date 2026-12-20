"""Apply the supplied CWPRS named classes and refresh derived history labels."""
from alembic import op
import sqlalchemy as sa

revision = "0004_project_named_sensor_classes"
down_revision = "0003_device_history_indexes"
branch_labels = None
depends_on = None


LABELS = {
    "ph": ["Strongly_Acidic", "Acidic", "Neutral", "Slightly_Alkaline", "Strongly_Alkaline"],
    "turbidity": ["Very_Low_Turbidity", "Low_Turbidity", "Moderate_Turbidity", "High_Turbidity", "Very_High_Turbidity"],
    "tds": ["Very_Low_TDS", "Low_TDS", "Moderate_TDS", "High_TDS", "Very_High_TDS"],
    "temperature": ["Very_Low_Temperature", "Low_Temperature", "Moderate_Temperature", "High_Temperature", "Very_High_Temperature"],
    "mq136": ["Very_Low_Gas_Response", "Low_Gas_Response", "Moderate_Gas_Response", "High_Gas_Response", "Very_High_Gas_Response"],
}

RULES = {
    "ph": [[None, 4.5, 0, False, False], [4.5, 6.5, 1, True, False], [6.5, 7.6, 2, True, False], [7.6, 8.5, 3, True, True], [8.5, None, 4, False, False]],
    "turbidity": [[0, 1, 0, True, True], [1, 5, 1, False, True], [5, 10, 2, False, True], [10, 50, 3, False, True], [50, None, 4, False, False]],
    "tds": [[0, 50, 0, True, True], [50, 150, 1, False, True], [150, 300, 2, False, True], [300, 500, 3, False, True], [500, None, 4, False, False]],
    "temperature": [[None, 10, 0, False, False], [10, 20, 1, True, False], [20, 30, 2, True, False], [30, 35, 3, True, False], [35, None, 4, True, False]],
    "mq136": [],
}


def _class_for(key, value):
    if key == "mq136" or value is None:
        return None
    for low, high, class_id, include_low, include_high in RULES[key]:
        low_ok = low is None or value > low or include_low and value == low
        high_ok = high is None or value < high or include_high and value == high
        if low_ok and high_ok:
            return class_id
    return None


def upgrade():
    bind = op.get_bind()
    metadata = sa.MetaData()
    measurements = sa.Table("sensor_measurements", metadata, autoload_with=bind)
    definitions = sa.Table("sensor_definitions", metadata, autoload_with=bind)
    predictions = sa.Table("model_predictions", metadata, autoload_with=bind)
    analyses = sa.Table("camera_analyses", metadata, autoload_with=bind)

    # Keep all readings and replace only derived categories whose old IDs used
    # different labels or incompatible per-sensor ranges.
    for row in bind.execute(sa.select(measurements.c.id, measurements.c.sensor_key,
                                      measurements.c.raw_value)).mappings():
        class_id = _class_for(row["sensor_key"], row["raw_value"]) if row["sensor_key"] in LABELS else None
        bind.execute(measurements.update().where(measurements.c.id == row["id"])
                     .values(class_number=class_id))

    for row in bind.execute(sa.select(definitions.c.id, definitions.c.key)).mappings():
        key = row["key"]
        if key in LABELS:
            labels = {
                "ph": ("pH", ""),
                "turbidity": ("Turbidity", "NTU"),
                "tds": ("TDS", "mg/L"),
                "temperature": ("DS18B20 Temperature", "°C"),
                "mq136": ("MQ-136 Gas Response", "calibrated response"),
            }[key]
            bind.execute(definitions.update().where(definitions.c.id == row["id"]).values(
                label=labels[0], unit=labels[1], class_rules=RULES[key]))

    # Normalize the earlier six-class camera vocabulary into an intermediate
    # zero-based list. Migration 0005 maps these into the current 1–5 taxonomy.
    camera_map = {1: 0, 2: 1, 3: 2, 4: 3, 5: 4}
    for row in bind.execute(sa.select(analyses.c.id, analyses.c.water_class,
                                      analyses.c.detections)).mappings():
        mapped = camera_map.get(row["water_class"])
        detections = dict(row["detections"] or {})
        detections["waterClass"] = mapped
        bind.execute(analyses.update().where(analyses.c.id == row["id"]).values(
            water_class=mapped, detections=detections))

    for row in bind.execute(sa.select(predictions.c.id, predictions.c.model_name,
                                      predictions.c.predicted_class, predictions.c.features)).mappings():
        model_name = row["model_name"]
        if model_name == "camera-vision":
            mapped = camera_map.get(row["predicted_class"])
            features = dict(row["features"] or {})
            features["waterClass"] = mapped
            bind.execute(predictions.update().where(predictions.c.id == row["id"]).values(
                predicted_class=mapped, features=features))
        elif model_name in ("sensor-random-forest", "final-water-quality-random-forest"):
            # Existing model outputs were generated with incompatible class
            # vocabularies. Retain their rows/provenance but clear the stale
            # derived verdict instead of displaying it as a new named class.
            bind.execute(predictions.update().where(predictions.c.id == row["id"]).values(
                predicted_class=None, confidence=None, probabilities=None,
                features={} if model_name == "final-water-quality-random-forest" else row["features"]))


def downgrade():
    # Derived categories are recalculated from raw readings; reverting would
    # restore invalid legacy labels, so preserve the corrected data.
    pass
