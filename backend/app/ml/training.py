"""Supervised Random Forest training from administrator-supplied labeled CSV data.

Labels are never synthesized here. Every row must contain a ground-truth
``overall_class`` from the project's five final classes.
"""

from __future__ import annotations

import csv
import hashlib
import io
import math
from dataclasses import dataclass
from typing import Any

from .pipeline import FINAL_VERDICT_LABELS, sensor_class


TRAINING_COLUMNS = ("ph", "turbidity", "tds", "temperature", "mq136", "overall_class")
BASE_FEATURE_ORDER = ("ph_class", "turbidity_class", "tds_class", "temperature_class")
MAX_TRAINING_BYTES = 20 * 1024 * 1024
MAX_TRAINING_ROWS = 100_000
# Twenty examples per class keeps at least four examples of each class in
# every held-out fold of the stratified five-fold evaluation.
MIN_ROWS_PER_CLASS = 20
_LABEL_TO_ID = {label: index for index, label in enumerate(FINAL_VERDICT_LABELS, start=1)}


class TrainingDataError(ValueError):
    """The supplied labeled training data cannot safely train the model."""


@dataclass
class TrainedClassifier:
    estimator: Any
    metrics: dict[str, Any]
    row_count: int
    class_counts: dict[str, int]
    dataset_sha256: str
    feature_order: list[str]
    labels: list[str]
    artifact_bytes: bytes


def _parse_finite_number(value: str | None, column: str, row_number: int) -> float:
    try:
        number = float(value) if value is not None else math.nan
    except (TypeError, ValueError) as exc:
        raise TrainingDataError(f"Row {row_number}: '{column}' must be numeric") from exc
    if not math.isfinite(number):
        raise TrainingDataError(f"Row {row_number}: '{column}' must be a finite number")
    return number


def prepare_labeled_dataset(csv_bytes: bytes, sensor_config: dict):
    """Validate the CSV and derive class features from the active sensor rules.

    Four calibrated sensors are represented by their configured class IDs.
    MQ-136 remains individually unclassified; its raw calibrated-device
    response is retained as the fifth numeric model feature.
    """
    if not isinstance(csv_bytes, bytes) or not csv_bytes:
        raise TrainingDataError("Upload a non-empty CSV training file")
    if len(csv_bytes) > MAX_TRAINING_BYTES:
        raise TrainingDataError("Training CSV must be 20 MB or smaller")
    try:
        content = csv_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise TrainingDataError("Training CSV must use UTF-8 encoding") from exc

    reader = csv.DictReader(io.StringIO(content, newline=""))
    headers = reader.fieldnames or []
    if len(headers) != len(set(headers)):
        raise TrainingDataError("Training CSV contains duplicate column names")
    missing = [column for column in TRAINING_COLUMNS if column not in headers]
    if missing:
        raise TrainingDataError("Missing required CSV columns: " + ", ".join(missing))

    mq_rules = (sensor_config.get("mq136") or {}).get("rules") or []
    feature_order = [*BASE_FEATURE_ORDER, "mq136_class" if mq_rules else "mq136_raw"]
    features: list[list[float]] = []
    targets: list[int] = []
    counts = {label: 0 for label in FINAL_VERDICT_LABELS}
    for row_number, row in enumerate(reader, start=2):
        if row_number > MAX_TRAINING_ROWS + 1:
            raise TrainingDataError(f"Training CSV may contain at most {MAX_TRAINING_ROWS:,} rows")
        if not row or all(value is None or not value.strip() for value in row.values()):
            continue
        if "is_demo" in row and str(row["is_demo"]).strip().lower() in {"1", "true", "yes", "demo"}:
            raise TrainingDataError(f"Row {row_number}: synthetic/demo rows cannot be used as real training data")

        values = {key: _parse_finite_number(row.get(key), key, row_number) for key in TRAINING_COLUMNS[:-1]}
        if not 0 <= values["ph"] <= 14:
            raise TrainingDataError(f"Row {row_number}: pH must be between 0 and 14")
        if values["turbidity"] < 0 or values["tds"] < 0 or values["mq136"] < 0:
            raise TrainingDataError(f"Row {row_number}: turbidity, TDS, and MQ-136 response cannot be negative")

        class_features = []
        for key in ("ph", "turbidity", "tds", "temperature"):
            try:
                class_features.append(sensor_class(key, values[key], sensor_config))
            except (KeyError, TypeError, ValueError) as exc:
                raise TrainingDataError(f"Row {row_number}: cannot classify '{key}' with current ranges: {exc}") from exc

        if mq_rules:
            try:
                mq_feature = sensor_class("mq136", values["mq136"], sensor_config)
            except (KeyError, TypeError, ValueError) as exc:
                raise TrainingDataError(f"Row {row_number}: cannot classify 'mq136' with current ranges: {exc}") from exc
        else:
            mq_feature = values["mq136"]

        label = (row.get("overall_class") or "").strip()
        if label not in _LABEL_TO_ID:
            raise TrainingDataError(
                f"Row {row_number}: overall_class must be one of: " + ", ".join(FINAL_VERDICT_LABELS)
            )
        counts[label] += 1
        features.append([*class_features, mq_feature])
        targets.append(_LABEL_TO_ID[label])

    if not features:
        raise TrainingDataError("Training CSV contains no data rows")
    missing_classes = [label for label, count in counts.items() if count == 0]
    if missing_classes:
        raise TrainingDataError("Labeled data must include all five overall classes; missing: " + ", ".join(missing_classes))
    insufficient = [f"{label} ({count}/{MIN_ROWS_PER_CLASS})" for label, count in counts.items() if count < MIN_ROWS_PER_CLASS]
    if insufficient:
        raise TrainingDataError(
            f"At least {MIN_ROWS_PER_CLASS} real rows per overall class are needed for stratified five-fold evaluation: "
            + ", ".join(insufficient)
        )
    return features, targets, counts, feature_order


def train_random_forest(csv_bytes: bytes, sensor_config: dict) -> TrainedClassifier:
    """Evaluate with stratified out-of-fold predictions, then fit all rows."""
    features, targets, counts, feature_order = prepare_labeled_dataset(csv_bytes, sensor_config)
    try:
        import sklearn
        from sklearn.ensemble import RandomForestClassifier
        from sklearn.metrics import balanced_accuracy_score, classification_report, confusion_matrix, f1_score
        from sklearn.model_selection import StratifiedKFold, cross_val_predict
        import joblib
    except ImportError as exc:
        raise RuntimeError("Install backend/requirements-ml.txt to train the Random Forest classifier") from exc

    # Avoid spawning many worker processes for the small per-device training
    # files used in this dashboard. Parallelize only for larger admin uploads.
    training_jobs = -1 if len(features) > 5_000 else 1
    estimator = RandomForestClassifier(
        n_estimators=400,
        max_features="sqrt",
        min_samples_leaf=2,
        class_weight="balanced_subsample",
        random_state=42,
        n_jobs=training_jobs,
    )
    folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    out_of_fold = cross_val_predict(estimator, features, targets, cv=folds, method="predict", n_jobs=1)
    class_ids = list(range(1, len(FINAL_VERDICT_LABELS) + 1))
    report = classification_report(
        targets, out_of_fold, labels=class_ids, target_names=FINAL_VERDICT_LABELS,
        output_dict=True, zero_division=0,
    )
    matrix = confusion_matrix(targets, out_of_fold, labels=class_ids).tolist()
    metrics = {
        "evaluation": "5-fold stratified out-of-fold",
        "accuracy": float((out_of_fold == targets).mean()),
        "balancedAccuracy": float(balanced_accuracy_score(targets, out_of_fold)),
        "macroF1": float(f1_score(targets, out_of_fold, labels=class_ids, average="macro", zero_division=0)),
        "perClass": {label: report[label] for label in FINAL_VERDICT_LABELS},
        "confusionMatrix": matrix,
        "classOrder": FINAL_VERDICT_LABELS,
        "scikitLearnVersion": sklearn.__version__,
    }
    estimator.fit(features, targets)
    # A bounded in-memory serialization lets the caller write a staged artifact
    # and atomically activate its registry entry only after training succeeds.
    artifact = io.BytesIO()
    joblib.dump(estimator, artifact, compress=3)
    trained = TrainedClassifier(
        estimator=estimator,
        metrics=metrics,
        row_count=len(features),
        class_counts=counts,
        dataset_sha256=hashlib.sha256(csv_bytes).hexdigest(),
        feature_order=feature_order,
        labels=list(FINAL_VERDICT_LABELS),
        artifact_bytes=artifact.getvalue(),
    )
    return trained
