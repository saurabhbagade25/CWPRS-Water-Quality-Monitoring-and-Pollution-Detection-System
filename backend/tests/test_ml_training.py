import csv
import importlib.util
import io

import pytest

from app.ml.pipeline import DEFAULT_SENSOR_CONFIG, FINAL_VERDICT_LABELS
from app.ml.training import TrainingDataError, prepare_labeled_dataset, train_random_forest


def labeled_csv_bytes(*, rows_per_class=20, demo=False):
    output = io.StringIO(newline="")
    columns = ["ph", "turbidity", "tds", "temperature", "mq136", "overall_class", "is_demo"]
    writer = csv.DictWriter(output, fieldnames=columns)
    writer.writeheader()
    readings = [
        (4.0, 0.5, 25, 5, 0.1),
        (5.5, 3, 100, 15, 0.2),
        (7.0, 7, 250, 25, 0.3),
        (8.0, 20, 400, 32, 0.4),
        (9.0, 60, 600, 36, 0.5),
    ]
    for class_index, label in enumerate(FINAL_VERDICT_LABELS):
        for repeat in range(rows_per_class):
            ph, turbidity, tds, temperature, mq136 = readings[class_index]
            writer.writerow({
                "ph": ph + repeat * 0.01,
                "turbidity": turbidity + repeat * 0.01,
                "tds": tds + repeat * 0.1,
                "temperature": temperature + repeat * 0.01,
                "mq136": mq136 + repeat * 0.001,
                "overall_class": label,
                "is_demo": str(demo).lower(),
            })
    return output.getvalue().encode("utf-8")


def test_labeled_dataset_derives_sensor_classes_and_preserves_named_targets():
    features, targets, counts, feature_order = prepare_labeled_dataset(
        labeled_csv_bytes(), DEFAULT_SENSOR_CONFIG
    )

    assert len(features) == 100
    assert targets == [class_id for class_id in range(1, 6) for _ in range(20)]
    assert counts == {label: 20 for label in FINAL_VERDICT_LABELS}
    assert feature_order == ["ph_class", "turbidity_class", "tds_class", "temperature_class", "mq136_raw"]
    assert features[0][:4] == [0, 0, 0, 0]
    assert features[20][:4] == [1, 1, 1, 1]


def test_labeled_dataset_requires_all_final_classes_and_rejects_demo_rows():
    with pytest.raises(TrainingDataError, match="At least 20 real rows"):
        prepare_labeled_dataset(labeled_csv_bytes(rows_per_class=19), DEFAULT_SENSOR_CONFIG)
    with pytest.raises(TrainingDataError, match="synthetic/demo rows"):
        prepare_labeled_dataset(labeled_csv_bytes(demo=True), DEFAULT_SENSOR_CONFIG)


@pytest.mark.skipif(importlib.util.find_spec("sklearn") is None, reason="scikit-learn is not installed")
def test_random_forest_training_returns_cross_validated_metrics_and_artifact():
    trained = train_random_forest(labeled_csv_bytes(), DEFAULT_SENSOR_CONFIG)

    assert trained.row_count == 100
    assert trained.labels == FINAL_VERDICT_LABELS
    assert trained.metrics["evaluation"] == "5-fold stratified out-of-fold"
    assert 0 <= trained.metrics["accuracy"] <= 1
    assert len(trained.metrics["confusionMatrix"]) == 5
    assert len(trained.artifact_bytes) > 0
    assert set(trained.class_counts.values()) == {20}
