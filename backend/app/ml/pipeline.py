import json
import os
import math
from pathlib import Path

from .providers import MockFinalModel, MockSensorModel, MockVisionModel


def _json_env(name: str, fallback: dict) -> dict:
    raw = os.getenv(name)
    if not raw:
        return fallback
    try:
        value = json.loads(raw)
    except (ValueError, TypeError) as exc:
        raise RuntimeError(f"{name} must contain valid JSON") from exc
    if not isinstance(value, dict):
        raise RuntimeError(f"{name} must contain a JSON object")
    return value


SENSOR_CLASS_LABELS = {
    "ph": ["Strongly_Acidic", "Acidic", "Neutral", "Slightly_Alkaline", "Strongly_Alkaline"],
    "turbidity": ["Very_Low_Turbidity", "Low_Turbidity", "Moderate_Turbidity", "High_Turbidity", "Very_High_Turbidity"],
    "tds": ["Very_Low_TDS", "Low_TDS", "Moderate_TDS", "High_TDS", "Very_High_TDS"],
    "temperature": ["Very_Low_Temperature", "Low_Temperature", "Moderate_Temperature", "High_Temperature", "Very_High_Temperature"],
    "mq136": ["Very_Low_Gas_Response", "Low_Gas_Response", "Moderate_Gas_Response", "High_Gas_Response", "Very_High_Gas_Response"],
}
DEFAULT_SENSOR_CONFIG = {
    "ph": {"label": "pH", "unit": "", "rules": [[None, 4.5, 0, False, False], [4.5, 6.5, 1, True, False], [6.5, 7.6, 2, True, False], [7.6, 8.5, 3, True, True], [8.5, None, 4, False, False]]},
    "turbidity": {"label": "Turbidity", "unit": "NTU", "rules": [[0, 1, 0, True, True], [1, 5, 1, False, True], [5, 10, 2, False, True], [10, 50, 3, False, True], [50, None, 4, False, False]]},
    "tds": {"label": "TDS", "unit": "mg/L", "rules": [[0, 50, 0, True, True], [50, 150, 1, False, True], [150, 300, 2, False, True], [300, 500, 3, False, True], [500, None, 4, False, False]]},
    "temperature": {"label": "DS18B20 Temperature", "unit": "°C", "rules": [[None, 10, 0, False, False], [10, 20, 1, True, False], [20, 30, 2, True, False], [30, 35, 3, True, False], [35, None, 4, True, False]]},
    # MQ-136 categories are named, but numeric response thresholds depend on
    # the actual module, ADC, heater, and calibration. Do not invent them.
    "mq136": {"label": "MQ-136 Gas Response", "unit": "calibrated response", "rules": []},
}
SENSOR_CONFIG = _json_env("SENSOR_CONFIG_JSON", DEFAULT_SENSOR_CONFIG)
if len(SENSOR_CONFIG) != 5 or set(SENSOR_CONFIG) != set(SENSOR_CLASS_LABELS) or any(not isinstance(value, dict) for value in SENSOR_CONFIG.values()):
    raise RuntimeError("SENSOR_CONFIG_JSON must define the five named sensor objects")
CAMERA_CLASS_LABELS = ["Normal_Water", "Discolored_or_Muddy_Water", "Algal_Growth", "Floating_Waste", "Surface_Contamination"]
FINAL_VERDICT_LABELS = ["Good", "Moderate", "Warning", "Poor", "Critical_or_Verification_Required"]
FINAL_VERDICT_DESCRIPTIONS = [
    "Sensor readings are within the selected acceptable ranges, and the camera detects normal-looking water.",
    "Some readings or water-color indicators show a minor deviation that needs monitoring.",
    "One or more readings or visual indicators show a concerning deviation requiring inspection.",
    "Multiple readings or strong visual evidence indicate potentially degraded water quality.",
    "A severe sensor anomaly, major visual concern, conflicting results, or unreliable data requires urgent checking.",
]
MOCKS_ENABLED = os.getenv("MOCK_MODELS_ENABLED", "1" if os.getenv("APP_ENV", "development") != "production" else "0") == "1"
APP_ENV = os.getenv("APP_ENV", "development").lower()
if APP_ENV == "production" and MOCKS_ENABLED:
    raise RuntimeError("Mock inference is forbidden in production; set MOCK_MODELS_ENABLED=0")
WATER_QUALITY_CLASSES = _json_env("WATER_QUALITY_CLASSES_JSON", {
    str(number): {"class": number, "label": label, "description": FINAL_VERDICT_DESCRIPTIONS[number - 1], "severity": None}
    for number, label in enumerate(FINAL_VERDICT_LABELS, start=1)
})
if set(WATER_QUALITY_CLASSES) == {"1", "2"} and {item.get("label") for item in WATER_QUALITY_CLASSES.values() if isinstance(item, dict)} == {"Acceptable", "Not Acceptable"}:
    # Upgrade legacy local configuration to the supplied five-class taxonomy.
    WATER_QUALITY_CLASSES = {
        str(number): {"class": number, "label": label, "description": FINAL_VERDICT_DESCRIPTIONS[number - 1], "severity": None}
        for number, label in enumerate(FINAL_VERDICT_LABELS, start=1)
    }
if set(WATER_QUALITY_CLASSES) != {"1", "2", "3", "4", "5"}:
    raise RuntimeError("WATER_QUALITY_CLASSES_JSON must define the five named final classification classes")
for class_key, metadata in WATER_QUALITY_CLASSES.items():
    if not isinstance(metadata, dict) or metadata.get("class") != int(class_key) or not isinstance(metadata.get("label"), str):
        raise RuntimeError(f"Invalid metadata for water-quality class {class_key}")


def sensor_label(key: str, class_number: int | None) -> str | None:
    labels = SENSOR_CLASS_LABELS.get(key)
    if labels and isinstance(class_number, int) and not isinstance(class_number, bool) and 0 <= class_number < len(labels):
        return labels[class_number]
    return None


def camera_label(class_number: int | None) -> str | None:
    if isinstance(class_number, int) and not isinstance(class_number, bool) and 1 <= class_number <= len(CAMERA_CLASS_LABELS):
        return CAMERA_CLASS_LABELS[class_number - 1]
    return None


def final_label(class_number: int | None) -> str | None:
    if isinstance(class_number, int) and not isinstance(class_number, bool) and 1 <= class_number <= len(FINAL_VERDICT_LABELS):
        return WATER_QUALITY_CLASSES.get(str(class_number), {}).get("label", FINAL_VERDICT_LABELS[class_number - 1])
    return None
FINAL_CLASS_FEATURES = [*(f"{key}Class" for key in SENSOR_CONFIG), "cameraWaterClass"]
sensor_model = MockSensorModel() if MOCKS_ENABLED else None
vision_model = MockVisionModel() if MOCKS_ENABLED else None
final_model = MockFinalModel() if MOCKS_ENABLED else None

INFERENCE_PROVIDER = os.getenv("INFERENCE_PROVIDER", "mock" if MOCKS_ENABLED else "none")
if INFERENCE_PROVIDER == "none":
    sensor_model = None
    final_model = None
elif INFERENCE_PROVIDER == "sklearn":
    from .sklearn_provider import SklearnRandomForestModel
    model_dir = Path(os.getenv("MODEL_DIR", "models")).resolve()
    sensor_model = SklearnRandomForestModel(model_dir, os.getenv("SENSOR_MODEL_FILE", "sensor-rf.joblib"), list(SENSOR_CONFIG), os.getenv("SENSOR_MODEL_VERSION", "unversioned"))
    final_order = FINAL_CLASS_FEATURES
    final_model = SklearnRandomForestModel(model_dir, os.getenv("FINAL_MODEL_FILE", "final-rf.joblib"), final_order, os.getenv("FINAL_MODEL_VERSION", "unversioned"))
elif INFERENCE_PROVIDER != "mock":
    raise RuntimeError("INFERENCE_PROVIDER must be 'mock', 'sklearn', or 'none'")
elif not MOCKS_ENABLED:
    raise RuntimeError("INFERENCE_PROVIDER='mock' requires MOCK_MODELS_ENABLED=1")

VISION_PROVIDER = os.getenv("VISION_PROVIDER", "mock" if MOCKS_ENABLED else "none")
if VISION_PROVIDER == "none":
    vision_model = None
elif VISION_PROVIDER == "mock":
    if not MOCKS_ENABLED:
        raise RuntimeError("VISION_PROVIDER='mock' requires MOCK_MODELS_ENABLED=1")
    vision_model = MockVisionModel()
else:
    raise RuntimeError("VISION_PROVIDER must be 'mock' or 'none'; register a real provider in app/ml/pipeline.py")


def validate_sensor_mapping(key: str, cfg: dict):
    if not cfg:
        raise ValueError(f"No sensor class mapping configured for '{key}'")
    rules = cfg.get("rules")
    if not isinstance(rules, list):
        raise ValueError(f"Invalid class mapping for '{key}'")
    if not rules:
        if key == "mq136":
            return []  # Numeric response calibration is pending.
        raise ValueError(f"Sensor '{key}' must define all five named classes")
    mapped_classes = set()
    previous_high = None
    previous_include_high = None
    for rule_index, rule in enumerate(rules):
        if not isinstance(rule, list) or len(rule) != 5:
            raise ValueError(f"Invalid class rule for '{key}'; expected [minimum, maximum, classId, includeMinimum, includeMaximum]")
        low, high, class_number, include_low, include_high = rule
        if (low is not None and (not isinstance(low, (int, float)) or isinstance(low, bool) or not math.isfinite(low))
                or high is not None and (not isinstance(high, (int, float)) or isinstance(high, bool) or not math.isfinite(high))
                or low is not None and high is not None and low >= high
                or low is None and high is None):
            raise ValueError(f"Invalid class range for '{key}'")
        if not isinstance(include_low, bool) or not isinstance(include_high, bool):
            raise ValueError(f"Class range boundary flags must be booleans for '{key}'")
        class_count = len(SENSOR_CLASS_LABELS.get(key, []))
        if isinstance(class_number, bool) or not isinstance(class_number, int) or class_number not in range(class_count):
            raise ValueError(f"Sensor '{key}' class mappings must use its named class IDs 0–{class_count - 1}")
        if class_number != rule_index:
            raise ValueError(f"Sensor '{key}' ranges must stay in the order of their named classes")
        if previous_high is None and mapped_classes and low is None:
            raise ValueError(f"Class ranges are unordered for '{key}'")
        if mapped_classes:
            if low is None or previous_high is None or low < previous_high:
                raise ValueError(f"Class ranges overlap or are unordered for '{key}'")
            if low > previous_high or include_low == previous_include_high:
                raise ValueError(f"Class ranges must meet exactly once at each boundary for '{key}'")
        previous_high = high
        previous_include_high = include_high
        mapped_classes.add(class_number)
    first_low, _, _, first_includes_low, _ = rules[0]
    last_high = rules[-1][1]
    minimum_value = {"ph": 0, "turbidity": 0, "tds": 0, "mq136": 0}.get(key)
    if minimum_value is None and first_low is not None:
        raise ValueError(f"Sensor '{key}' first class must cover values below its first cutoff")
    if minimum_value is not None and first_low is not None and (
        first_low > minimum_value or first_low == minimum_value and not first_includes_low
    ):
        raise ValueError(f"Sensor '{key}' first class must include its minimum valid reading ({minimum_value})")
    if last_high is not None:
        raise ValueError(f"Sensor '{key}' final class must cover values above its last cutoff")
    expected_classes = set(range(len(SENSOR_CLASS_LABELS.get(key, []))))
    if mapped_classes != expected_classes:
        raise ValueError(f"Sensor '{key}' must define each of its five named class IDs")
    return rules


def sensor_class(key: str, value: float, sensor_config: dict | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"Sensor '{key}' reading must be a finite number")
    if key == "ph" and not 0 <= value <= 14:
        raise ValueError("pH reading must be between 0 and 14")
    if key in {"turbidity", "tds", "mq136"} and value < 0:
        raise ValueError(f"Sensor '{key}' reading cannot be negative")
    cfg = (sensor_config or SENSOR_CONFIG).get(key)
    if not cfg or not cfg.get("rules"):
        raise ValueError(f"No sensor class mapping configured for '{key}'")
    rules = validate_sensor_mapping(key, cfg)
    for low, high, class_number, include_low, include_high in rules:
        lower_matches = low is None or value > low or include_low and value == low
        upper_matches = high is None or value < high or include_high and value == high
        if lower_matches and upper_matches:
            return int(class_number)
    raise ValueError(f"Value {value} is outside configured ranges for '{key}'")


def sensor_features(classes: dict[str, int]) -> list[int]:
    if len(SENSOR_CONFIG) != 5 or set(classes) != set(SENSOR_CONFIG) or any(
        isinstance(classes[key], bool) or not isinstance(classes[key], int)
        or classes[key] not in range(len(SENSOR_CLASS_LABELS.get(key, [])))
        for key in SENSOR_CONFIG
    ):
        raise ValueError("Sensor inference requires a valid named class for each of the five sensors")
    return [classes[key] for key in SENSOR_CONFIG]


def predict_sensor(classes: dict[str, int]):
    if sensor_model is None:
        raise RuntimeError("Sensor model provider is not configured")
    result = sensor_model.predict(sensor_features(classes))
    return _validate_prediction(result, "Sensor")


def analyze_image(path: str):
    if vision_model is None:
        raise RuntimeError("Vision model provider is not configured")
    result = vision_model.analyze(path)
    if not isinstance(result, dict):
        raise ValueError("Vision model must return a result object")
    if not isinstance(result.get("modelVersion"), str) or not result["modelVersion"].strip():
        raise ValueError("Vision model must return a non-empty modelVersion")
    water_class = result.get("waterClass")
    if water_class is not None and (isinstance(water_class, bool) or not isinstance(water_class, int) or water_class not in range(1, len(CAMERA_CLASS_LABELS) + 1)):
        raise ValueError("Vision model returned an invalid water class")
    for name in ("algaeDetected", "plantDetected", "microorganismDetected", "garbageDetected", "plasticDetected"):
        if name not in result or not isinstance(result[name], bool):
            raise ValueError(f"Vision model returned an invalid {name} value")
    for name in ("waterConfidence", "algaeConfidence", "plantConfidence", "microorganismConfidence", "garbageConfidence", "plasticConfidence"):
        value = result.get(name)
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 1):
            raise ValueError(f"Vision model returned an invalid {name}")
    return result


def final_features(sensor_classes: dict[str, int], camera: dict | None):
    """Build the planned fusion input: five sensor classes plus one camera class."""
    if set(sensor_classes) != set(SENSOR_CONFIG):
        raise ValueError("Final inference requires one class from each of the five configured sensors")
    features = {f"{key}Class": sensor_classes[key] for key in SENSOR_CONFIG}
    features["cameraWaterClass"] = (camera or {}).get("waterClass")
    _validate_final_features(features)
    return features


def predict_final(features: dict):
    _validate_final_features(features)
    if final_model is None:
        raise RuntimeError("Final model provider is not configured")
    result = final_model.predict(features)
    return _validate_prediction(result, "Final", allowed_classes=range(1, len(FINAL_VERDICT_LABELS) + 1))


def _validate_final_features(features: dict):
    if len(SENSOR_CONFIG) != 5:
        raise ValueError("Final model requires exactly five configured sensors")
    if set(features) != set(FINAL_CLASS_FEATURES):
        raise ValueError("Final inference requires exactly five sensor classes and one camera water class")
    for key in SENSOR_CONFIG:
        value = features[f"{key}Class"]
        if isinstance(value, bool) or not isinstance(value, int) or value not in range(len(SENSOR_CLASS_LABELS.get(key, []))):
            raise ValueError(f"Final inference received an invalid named class for sensor '{key}'")
    camera_class = features["cameraWaterClass"]
    if isinstance(camera_class, bool) or not isinstance(camera_class, int) or camera_class not in range(1, len(CAMERA_CLASS_LABELS) + 1):
        raise ValueError("Final inference requires a named camera surface class")


def _validate_prediction(result, name, allowed_classes=range(1, 6)):
    if result.predicted_class is not None and (isinstance(result.predicted_class, bool) or not isinstance(result.predicted_class, int) or result.predicted_class not in allowed_classes):
        raise ValueError(f"{name} model returned an invalid class")
    if result.confidence is not None and (isinstance(result.confidence, bool) or not isinstance(result.confidence, (int, float)) or not math.isfinite(result.confidence) or not 0 <= result.confidence <= 1):
        raise ValueError(f"{name} model returned an invalid confidence")
    if result.probabilities is not None:
        if not isinstance(result.probabilities, dict) or any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 1 for value in result.probabilities.values()):
            raise ValueError(f"{name} model returned invalid probabilities")
    return result
