import pytest

from app.ml import pipeline
from app.ml.providers import MockFinalModel, MockSensorModel, MockVisionModel


def test_sensor_class_mapping_is_required_instead_of_invented(monkeypatch):
    monkeypatch.setattr(pipeline, "SENSOR_CONFIG", {**pipeline.DEFAULT_SENSOR_CONFIG, "ph": {"rules": []}})
    with pytest.raises(ValueError, match="No sensor class mapping configured"):
        pipeline.sensor_class("ph", 7.2)


def test_sensor_mapping_and_feature_validation(monkeypatch):
    rules = [[None, 1, 0, False, False], [1, 2, 1, True, False], [2, 3, 2, True, False],
             [3, 4, 3, True, False], [4, None, 4, True, False]]
    monkeypatch.setattr(pipeline, "SENSOR_CONFIG", {key: {"rules": rules} for key in pipeline.SENSOR_CLASS_LABELS})
    classes = {key: pipeline.sensor_class(key, 2) for key in pipeline.SENSOR_CONFIG}
    assert pipeline.sensor_features(classes) == [2, 2, 2, 2, 2]
    with pytest.raises(ValueError):
        pipeline.sensor_features({"ph": -1})


def test_final_named_sensor_and_camera_classes():
    for key, labels in pipeline.SENSOR_CLASS_LABELS.items():
        rules = [[None, 10, 0, False, False], [10, 20, 1, True, False], [20, 30, 2, True, False],
                 [30, 40, 3, True, False], [40, None, 4, True, False]]
        assert pipeline.validate_sensor_mapping(key, {"rules": rules}) == rules
        assert [pipeline.sensor_label(key, number) for number in range(len(labels))] == labels
    assert pipeline.camera_label(1) == "Normal_Water"
    assert pipeline.camera_label(2) == "Discolored_or_Muddy_Water"
    assert pipeline.camera_label(3) == "Algal_Growth"
    assert pipeline.camera_label(4) == "Floating_Waste"
    assert pipeline.camera_label(5) == "Surface_Contamination"
    assert pipeline.camera_label(0) is None
    assert pipeline.final_label(1) == "Good"
    assert pipeline.final_label(5) == "Critical_or_Verification_Required"
    assert pipeline.final_label(6) is None
    with pytest.raises(ValueError, match="named class IDs"):
        pipeline.validate_sensor_mapping("tds", {"rules": [[0, 1, 0, True, False], [1, 2, 1, True, False], [2, None, 5, True, False]]})


def test_user_sensor_thresholds_classify_edges_and_keep_mq_unmapped():
    assert pipeline.sensor_class("ph", 4.499) == 0
    assert pipeline.sensor_class("ph", 4.5) == 1
    assert pipeline.sensor_class("ph", 6.5) == 2
    assert pipeline.sensor_class("ph", 8.5) == 3
    assert pipeline.sensor_class("ph", 8.5001) == 4
    assert pipeline.sensor_class("turbidity", 1) == 0
    assert pipeline.sensor_class("turbidity", 1.01) == 1
    assert pipeline.sensor_class("tds", 500) == 3
    assert pipeline.sensor_class("tds", 500.01) == 4
    assert pipeline.sensor_class("temperature", 35) == 4
    assert pipeline.validate_sensor_mapping("mq136", pipeline.SENSOR_CONFIG["mq136"]) == []
    assert pipeline.SENSOR_CLASS_LABELS["mq136"] == ["Very_Low_Gas_Response", "Low_Gas_Response", "Moderate_Gas_Response", "High_Gas_Response", "Very_High_Gas_Response"]


def test_sensor_mapping_preserves_named_class_order_and_full_range_coverage():
    rules = [rule[:] for rule in pipeline.SENSOR_CONFIG["turbidity"]["rules"]]
    assert pipeline.validate_sensor_mapping("turbidity", {"rules": rules}) == rules

    permuted = [rule[:] for rule in rules]
    permuted[0][2], permuted[1][2] = permuted[1][2], permuted[0][2]
    with pytest.raises(ValueError, match="order of their named classes"):
        pipeline.validate_sensor_mapping("turbidity", {"rules": permuted})

    uncovered_zero = [rule[:] for rule in rules]
    uncovered_zero[0][3] = False
    with pytest.raises(ValueError, match="minimum valid reading"):
        pipeline.validate_sensor_mapping("turbidity", {"rules": uncovered_zero})

    truncated = [rule[:] for rule in rules]
    truncated[-1][1] = 100
    with pytest.raises(ValueError, match="final class must cover"):
        pipeline.validate_sensor_mapping("turbidity", {"rules": truncated})


def test_sensor_class_rejects_invalid_physical_values():
    for value in (-0.01, 14.01, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            pipeline.sensor_class("ph", value)
    for key in ("turbidity", "tds", "mq136"):
        with pytest.raises(ValueError, match="cannot be negative"):
            pipeline.sensor_class(key, -0.01)


def test_mock_models_are_development_placeholders():
    sensor = MockSensorModel().predict([1, 2, 3, 4, 3])
    assert sensor.model_version == "mock-dev-v1"
    assert sensor.predicted_class is None
    camera = MockVisionModel().analyze("unused")
    assert camera['mock'] is True
    assert camera['waterClass'] is None
    features = {"phClass": 2, "turbidityClass": 2, "tdsClass": 2,
                "temperatureClass": 2, "mq136Class": 2, "cameraWaterClass": 5}
    assert MockFinalModel().predict(features).predicted_class is None


def test_final_feature_builder_uses_exactly_five_sensor_classes_and_camera_class():
    sensor_classes = {key: 1 for key in pipeline.SENSOR_CONFIG}
    result = pipeline.final_features(sensor_classes, {"waterClass": 5, "plasticDetected": True})
    assert len(result) == 6
    assert result["phClass"] == sensor_classes["ph"]
    assert result["cameraWaterClass"] == 5
    assert set(result) == set(pipeline.FINAL_CLASS_FEATURES)
    with pytest.raises(ValueError, match="camera surface class"):
        pipeline.final_features(sensor_classes, {"plasticDetected": True})
    with pytest.raises(ValueError, match="camera surface class"):
        pipeline.final_features(sensor_classes, {"waterClass": 0})
    with pytest.raises(ValueError, match="one class from each"):
        pipeline.final_features({"ph": 1}, {"waterClass": 3})
