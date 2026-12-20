"""Optional adapter for trusted scikit-learn RandomForest joblib artifacts."""
from pathlib import Path
from .providers import Prediction


class SklearnRandomForestModel:
    def __init__(self, model_dir: Path, filename: str, feature_order: list[str], version: str):
        root = model_dir.resolve()
        artifact = (root / filename).resolve()
        if root not in artifact.parents or not artifact.is_file():
            raise RuntimeError(f"Configured model artifact is missing or outside MODEL_DIR: {filename}")
        # joblib/pickle artifacts can execute code at load time: only load model
        # files produced and controlled by this deployment.
        try:
            import joblib
        except ImportError as exc:
            raise RuntimeError("Install requirements-ml.txt to load scikit-learn artifacts") from exc
        self.model = joblib.load(artifact)
        self.feature_order = feature_order
        self.version = version

    def predict(self, features):
        import math
        if isinstance(features, dict):
            if set(features) != set(self.feature_order):
                raise ValueError("Feature names do not match the configured model feature order")
            row = [features[name] for name in self.feature_order]
        else:
            row = list(features)
            if len(row) != len(self.feature_order):
                raise ValueError("Feature count does not match the configured model feature order")
        predicted = int(self.model.predict([row])[0])
        probabilities = None
        confidence = None
        if hasattr(self.model, "predict_proba"):
            raw = self.model.predict_proba([row])[0]
            labels = getattr(self.model, "classes_", range(1, len(raw) + 1))
            probabilities = {str(int(label)): float(value) for label, value in zip(labels, raw)}
            confidence = max(probabilities.values()) if probabilities else None
        if confidence is not None and not math.isfinite(confidence):
            raise ValueError("Model returned a non-finite confidence")
        return Prediction(predicted, confidence, probabilities, self.version)
