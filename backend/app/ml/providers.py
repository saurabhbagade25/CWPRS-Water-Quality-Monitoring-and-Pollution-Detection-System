from dataclasses import dataclass
from typing import Protocol


@dataclass
class Prediction:
    predicted_class: int | None
    confidence: float | None = None
    probabilities: dict[str, float] | None = None
    model_version: str = "unconfigured"


class SensorModel(Protocol):
    def predict(self, features: list[int]) -> Prediction: ...


class VisionModel(Protocol):
    def analyze(self, image_path: str) -> dict: ...


class FinalModel(Protocol):
    def predict(self, features: dict) -> Prediction: ...


class MockSensorModel:
    """Transparent development placeholder; not a trained or validated model."""
    def predict(self, features: list[int]) -> Prediction:
        if not isinstance(features, list) or len(features) != 5 or any(
            isinstance(value, bool) or not isinstance(value, int) for value in features
        ):
            raise ValueError("Sensor demo inference requires five named sensor category IDs")
        # These IDs come from different sensor vocabularies and cannot be
        # averaged into a meaningful, named output class.
        return Prediction(None, None, None, "mock-dev-v1")


class MockVisionModel:
    def analyze(self, image_path: str) -> dict:
        # No pollution class is asserted by the synthetic clear-looking image.
        return {"waterClass": None, "waterConfidence": None,
                "algaeDetected": False, "algaeConfidence": None,
                "plantDetected": False, "plantConfidence": None,
                "microorganismDetected": False, "microorganismConfidence": None,
                "garbageDetected": False, "garbageConfidence": None,
                "plasticDetected": False, "plasticConfidence": None,
                "modelVersion": "mock-dev-v1", "mock": True}


class MockFinalModel:
    def predict(self, features: dict) -> Prediction:
        class_limits = {"phClass": 5, "turbidityClass": 5, "tdsClass": 5,
                        "temperatureClass": 5, "mq136Class": 5, "cameraWaterClass": 6}
        if set(features) != set(class_limits) or any(
            isinstance(value, bool) or not isinstance(value, int)
            or (value not in range(1, 6) if key == "cameraWaterClass" else value not in range(5))
            for key, value in features.items()
        ):
            raise ValueError("Demo fusion requires five sensor classes and one camera class")
        # No calibrated thresholds or trained fusion model are bundled. Do not
        # invent a final water-quality class from ordinal category IDs.
        return Prediction(None, None, None, "mock-dev-v1")
