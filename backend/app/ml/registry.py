"""Safe artifact storage and device-scoped Random Forest activation."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import DeviceMLState, MLModelVersion
from .pipeline import FINAL_VERDICT_LABELS, sensor_class
from .providers import Prediction
from .training import train_random_forest


_DEVICE_ID = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
_CACHE_LOCK = threading.RLock()
_TRAIN_LOCK = threading.RLock()
_DEVICE_LOCKS: dict[str, threading.RLock] = {}
_MODEL_CACHE: dict[tuple[int, str], object] = {}


def model_root() -> Path:
    default = Path(__file__).resolve().parents[2] / "models" / "trained"
    root = Path(os.getenv("MODEL_DIR", str(default))).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def dataset_root() -> Path:
    default = Path(__file__).resolve().parents[2] / "data" / "ml-training"
    root = Path(os.getenv("ML_DATA_DIR", str(default))).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def device_training_lock(device_id: str):
    if not _DEVICE_ID.fullmatch(device_id):
        raise ValueError("Invalid device ID")
    with _TRAIN_LOCK:
        return _DEVICE_LOCKS.setdefault(device_id, threading.RLock())


def get_active_version(db: Session, device_id: str) -> MLModelVersion | None:
    state = db.get(DeviceMLState, device_id)
    return db.get(MLModelVersion, state.active_model_version_id) if state and state.active_model_version_id else None


def active_model_status(db: Session, device_id: str, sensor_config: dict) -> dict:
    version = get_active_version(db, device_id)
    mq_configured = bool((sensor_config.get("mq136") or {}).get("rules"))
    return {
        "deviceId": device_id,
        "modelAvailable": version is not None,
        "modelName": "Random Forest" if version else None,
        "modelVersion": version.version if version else None,
        "trainedAt": version.created_at if version else None,
        "trainingSamples": version.training_samples if version else 0,
        "classCounts": version.class_counts if version else None,
        "metrics": version.metrics if version else None,
        "featureOrder": version.feature_order if version else None,
        "mq136Classified": mq_configured,
        "provisional": not mq_configured,
        "provisionalReason": None if mq_configured else "MQ-136 numeric class ranges still require calibration.",
        "versions": [
            {"modelVersion": row.version, "trainedAt": row.created_at, "trainingSamples": row.training_samples,
             "datasetSha256": row.dataset_sha256, "active": bool(version and row.id == version.id), "metrics": row.metrics}
            for row in db.scalars(select(MLModelVersion).where(MLModelVersion.device_id == device_id)
                                  .order_by(MLModelVersion.created_at.desc()).limit(10)).all()
        ],
    }


def _write_atomic(root: Path, relative_path: str, contents: bytes) -> Path:
    target = (root / relative_path).resolve()
    if root != target and root not in target.parents:
        raise ValueError("Generated model path escaped its storage directory")
    target.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(prefix=".candidate-", suffix=".tmp", dir=target.parent, delete=False)
    staged = Path(handle.name)
    try:
        with handle:
            handle.write(contents)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(staged, target)
    except Exception:
        staged.unlink(missing_ok=True)
        raise
    return target


def stage_model_version(
    db: Session,
    *,
    device_id: str,
    csv_bytes: bytes,
    sensor_config: dict,
    trained_by_user_id: int | None,
) -> tuple[MLModelVersion, list[Path]]:
    """Train, write versioned files, and stage a new active pointer in db.

    The caller owns the transaction and must commit only after any related
    sensor configuration changes are ready. Returned files should be removed
    if that transaction rolls back.
    """
    if not _DEVICE_ID.fullmatch(device_id):
        raise ValueError("Invalid device ID")
    trained = train_random_forest(csv_bytes, sensor_config)
    config_bytes = json.dumps(sensor_config, sort_keys=True, separators=(",", ":")).encode("utf-8")
    fingerprint = hashlib.sha256(csv_bytes + b"\0" + config_bytes).hexdigest()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    nonce = os.urandom(3).hex()
    version_name = f"rf-{stamp}-{fingerprint[:10]}-{nonce}"
    relative_dir = Path(device_id)
    model_relative = (relative_dir / f"{version_name}.joblib").as_posix()
    data_relative = (relative_dir / f"{version_name}.csv").as_posix()
    model_path = _write_atomic(model_root(), model_relative, trained.artifact_bytes)
    created_files = [model_path]
    try:
        data_path = _write_atomic(dataset_root(), data_relative, csv_bytes)
        created_files.append(data_path)
        record = MLModelVersion(
            device_id=device_id,
            version=version_name,
            artifact_path=model_relative,
            artifact_sha256=hashlib.sha256(trained.artifact_bytes).hexdigest(),
            dataset_path=data_relative,
            dataset_sha256=trained.dataset_sha256,
            feature_order=trained.feature_order,
            labels=trained.labels,
            metrics=trained.metrics,
            class_counts=trained.class_counts,
            sensor_config=sensor_config,
            training_samples=trained.row_count,
            trained_by_user_id=trained_by_user_id,
        )
        db.add(record)
        db.flush()
        state = db.scalar(select(DeviceMLState).where(DeviceMLState.device_id == device_id).with_for_update())
        if state is None:
            state = DeviceMLState(device_id=device_id, active_model_version_id=record.id)
            db.add(state)
        else:
            state.active_model_version_id = record.id
        db.flush()
        return record, created_files
    except Exception:
        for path in created_files:
            path.unlink(missing_ok=True)
        raise


def read_training_data(version: MLModelVersion) -> bytes:
    root = dataset_root()
    path = (root / version.dataset_path).resolve()
    if root not in path.parents or not path.is_file():
        raise RuntimeError("The active model's labeled training dataset is missing")
    contents = path.read_bytes()
    if hashlib.sha256(contents).hexdigest() != version.dataset_sha256:
        raise RuntimeError("The active model's labeled training dataset failed its integrity check")
    return contents


def _load_estimator(version: MLModelVersion):
    root = model_root()
    path = (root / version.artifact_path).resolve()
    if root not in path.parents or not path.is_file():
        raise RuntimeError("The active Random Forest artifact is missing")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != version.artifact_sha256:
        raise RuntimeError("The active Random Forest artifact failed its integrity check")
    cache_key = (version.id, digest)
    with _CACHE_LOCK:
        if cache_key in _MODEL_CACHE:
            return _MODEL_CACHE[cache_key]
        try:
            import joblib
        except ImportError as exc:
            raise RuntimeError("Install backend/requirements-ml.txt to run Random Forest inference") from exc
        estimator = joblib.load(path)
        if not callable(getattr(estimator, "predict", None)) or not callable(getattr(estimator, "predict_proba", None)):
            raise RuntimeError("The registered artifact is not a supported probabilistic classifier")
        _MODEL_CACHE[cache_key] = estimator
        while len(_MODEL_CACHE) > 8:
            _MODEL_CACHE.pop(next(iter(_MODEL_CACHE)))
        return estimator


def build_sensor_features(values: dict[str, float], sensor_config: dict) -> tuple[list[float], dict]:
    expected_keys = {"ph", "turbidity", "tds", "temperature", "mq136"}
    if set(values) != expected_keys:
        raise ValueError("Overall prediction requires all five sensor readings")
    sensor_classes = {}
    for key in ("ph", "turbidity", "tds", "temperature"):
        sensor_classes[key] = sensor_class(key, float(values[key]), sensor_config)
    mq_rules = (sensor_config.get("mq136") or {}).get("rules") or []
    if mq_rules:
        sensor_classes["mq136"] = sensor_class("mq136", float(values["mq136"]), sensor_config)
        mq_value = sensor_classes["mq136"]
        mq_feature_name = "mq136_class"
    else:
        sensor_classes["mq136"] = None
        mq_value = float(values["mq136"])
        mq_feature_name = "mq136_raw"
    features = [sensor_classes[key] for key in ("ph", "turbidity", "tds", "temperature")] + [mq_value]
    details = {
        "sensorClasses": sensor_classes,
        "modelFeatureOrder": ["ph_class", "turbidity_class", "tds_class", "temperature_class", mq_feature_name],
        "mq136Calibrated": bool(mq_rules),
        "sensorValues": {key: float(values[key]) for key in expected_keys},
    }
    return features, details


def predict_overall(db: Session, device_id: str, values: dict[str, float], sensor_config: dict):
    version = get_active_version(db, device_id)
    if version is None:
        return None
    features, details = build_sensor_features(values, sensor_config)
    if details["modelFeatureOrder"] != version.feature_order:
        raise RuntimeError("Active model feature schema no longer matches the sensor calibration settings")
    estimator = _load_estimator(version)
    predicted = int(estimator.predict([features])[0])
    if predicted not in range(1, len(FINAL_VERDICT_LABELS) + 1):
        raise ValueError("Random Forest returned an unknown overall class")
    raw_probabilities = estimator.predict_proba([features])[0]
    model_classes = list(estimator.classes_)
    probabilities = {str(int(class_id)): float(probability) for class_id, probability in zip(model_classes, raw_probabilities)}
    if any(not math.isfinite(value) or not 0 <= value <= 1 for value in probabilities.values()):
        raise ValueError("Random Forest returned invalid class probabilities")
    confidence = max(probabilities.values()) if probabilities else None
    return Prediction(predicted, confidence, probabilities, version.version), details
