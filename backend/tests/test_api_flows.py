from datetime import datetime, timedelta, timezone
from io import BytesIO
import csv
import importlib.util
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app import config
from app.main import app
from app.models import User
from app.security import create_access_token, hash_password
from app.storage import storage
from app.ml import pipeline
from app.ml import registry
from app.routers import advanced


@pytest.fixture
def api(tmp_path, monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with TestingSession() as db:
        user = User(name="Test", email="test@example.com", password_hash=hash_password("test-pass"), role="ADMIN")
        db.add(user)
        db.commit()
        token = create_access_token(user.id)

    def override_db():
        with TestingSession() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    monkeypatch.setattr(storage, "root", tmp_path / "media")
    sensor_config = {
        key: {"label": value["label"], "unit": value["unit"], "rules": value["rules"]}
        for key, value in pipeline.DEFAULT_SENSOR_CONFIG.items()
    }
    monkeypatch.setattr(advanced, "SENSOR_CONFIG", sensor_config)
    monkeypatch.setattr(pipeline, "SENSOR_CONFIG", advanced.SENSOR_CONFIG)
    monkeypatch.setattr(registry, "model_root", lambda: tmp_path / "trained-models")
    monkeypatch.setattr(registry, "dataset_root", lambda: tmp_path / "training-data")
    client = TestClient(app)
    client.headers.update({"Authorization": f"Bearer {token}"})
    try:
        yield client
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_device_ingestion_validation_and_gps_history(api):
    response = api.post("/api/devices/demo-node/sensor-readings", headers={"X-API-Key": "dev-device-key"}, json={
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "sensors": {"ph": 7.2, "turbidity": 3.5, "tds": 278, "temperature": 25.1, "mq136": 0.44},
        "latitude": 18.5, "longitude": 73.8,
    })
    assert response.status_code == 201
    assert len(response.json()["sensorClasses"]) == 5
    route = api.get("/api/devices/demo-node/route")
    assert route.status_code == 200
    assert len(route.json()["points"]) == 1
    locations = api.get("/api/devices/demo-node/location-history?hours=24&limit=10&offset=0")
    assert locations.status_code == 200
    assert len(locations.json()) == 1
    assert locations.json()[0]["latitude"] == 18.5
    assert api.get("/api/devices/demo-node/location-history?hours=24&limit=10&offset=1").json() == []

    bad = api.post("/api/devices/demo-node/sensor-readings", headers={"X-API-Key": "dev-device-key"}, json={"sensors": {"ph": 7}})
    assert bad.status_code == 422
    partial_location = api.post("/api/devices/demo-node/sensor-readings", headers={"X-API-Key": "dev-device-key"}, json={
        "sensors": {"ph": 7.2, "turbidity": 3.5, "tds": 278, "temperature": 25.1, "mq136": 0.44},
        "latitude": 18.5,
    })
    assert partial_location.status_code == 422


def test_ml_history_includes_all_sensor_columns_and_paginates(api):
    timestamps = [datetime.now(timezone.utc) + timedelta(seconds=index) for index in range(3)]
    reading_ids = []
    for index, timestamp in enumerate(timestamps):
        response = api.post("/api/devices/history-node/sensor-readings", headers={"X-API-Key": "dev-device-key"}, json={
            "timestamp": timestamp.isoformat(),
            "sensors": {"ph": 7.0 + index / 10, "turbidity": 3.2 + index, "tds": 250 + index,
                        "temperature": 24.0 + index / 10, "mq136": 0.3 + index / 100},
            "dissolved_oxygen": 6.8 + index / 10,
            "battery_voltage": 4.1,
            "latitude": 18.44,
            "longitude": 73.76,
        })
        assert response.status_code == 201
        reading_ids.append(response.json()["id"])

    first_page = api.get("/api/devices/history-node/prediction-history?limit=2&offset=0").json()
    assert first_page["total"] == 3
    assert len(first_page["items"]) == 2
    assert first_page["items"][0]["id"] == reading_ids[-1]
    assert first_page["items"][0]["sensors"]["ph"]["rawValue"] == 7.2
    assert first_page["items"][0]["sensors"]["dissolved_oxygen"]["rawValue"] == 7.0
    assert first_page["items"][0]["sensors"]["battery_voltage"]["rawValue"] == 4.1

    last_page = api.get("/api/devices/history-node/prediction-history?limit=2&offset=2").json()
    assert [row["id"] for row in last_page["items"]] == [reading_ids[0]]
    assert api.get("/api/devices/history-node/prediction-history?limit=2&offset=20").json()["items"] == []
    current = api.get("/api/devices/history-node/latest-reading").json()
    assert current["id"] == reading_ids[-1]
    assert current["sensors"]["battery_voltage"]["rawValue"] == 4.1


def test_ingestion_keeps_reading_when_random_forest_artifact_fails(api, monkeypatch):
    def broken_model(*args, **kwargs):
        raise OSError("simulated unreadable model artifact")

    monkeypatch.setattr(advanced, "predict_overall", broken_model)
    response = api.post("/api/devices/model-failure-node/sensor-readings", headers={"X-API-Key": "dev-device-key"}, json={
        "sensors": {"ph": 7.2, "turbidity": 3.5, "tds": 278, "temperature": 25.1, "mq136": 0.44},
    })

    assert response.status_code == 201
    assert response.json()["modelStatus"] == "unavailable"
    assert response.json()["finalModel"] is None
    history = api.get("/api/devices/model-failure-node/prediction-history?limit=5&offset=0")
    assert history.status_code == 200
    assert history.json()["total"] == 1


def test_device_sensor_class_configuration_is_persisted(api):
    created = api.post("/api/devices", json={"id": "configured-node", "name": "Configured node"})
    assert created.status_code == 201
    rules = {key: value["rules"] for key, value in pipeline.DEFAULT_SENSOR_CONFIG.items()}
    definitions = [{"key": key, "label": f"Display {key}", "unit": "unit", "rules": rules[key]}
                   for key in rules]
    missing_sensor_classes = [dict(sensor) for sensor in definitions]
    missing_sensor_classes[0] = {**missing_sensor_classes[0], "rules": []}
    assert api.put("/api/devices/configured-node/sensor-config", json={"sensors": missing_sensor_classes}).status_code == 422
    saved = api.put("/api/devices/configured-node/sensor-config", json={"sensors": definitions})
    assert saved.status_code == 200
    assert len(saved.json()["sensors"]) == 5
    reading = api.post("/api/devices/configured-node/sensor-readings", headers={"X-API-Key": "dev-device-key"}, json={
        "sensors": {"ph": 7.2, "turbidity": 3.5, "tds": 28, "temperature": 25.1, "mq136": 0.44},
    })
    assert reading.status_code == 201
    assert reading.json()["sensorClasses"]["ph"] == 2
    assert reading.json()["sensorClasses"]["tds"] == 0
    assert reading.json()["sensorClasses"]["mq136"] is None


def test_legacy_sensor_ingestion_uses_saved_device_class_boundaries(api):
    created = api.post("/api/devices", json={"id": "demo-device", "name": "Demo device"})
    assert created.status_code == 201

    rules = {key: value["rules"] for key, value in pipeline.DEFAULT_SENSOR_CONFIG.items()}
    rules["tds"][0][1] = 25
    rules["tds"][1][0] = 25
    definitions = [{"key": key, "label": key, "unit": "unit", "rules": rules[key]} for key in rules]
    configured = api.put("/api/devices/demo-device/sensor-config", json={"sensors": definitions})
    assert configured.status_code == 200

    ingested = api.post("/api/sensors/readings", headers={"X-API-Key": "dev-device-key"}, json={
        "ph": 7.2, "turbidity": 3.5, "tds": 28, "temperature": 25.1, "mq136": 0.44,
    })
    assert ingested.status_code == 201

    history = api.get("/api/devices/demo-device/prediction-history?limit=10&offset=0")
    reading = next(row for row in history.json()["items"] if row["id"] == ingested.json()["id"])
    assert reading["sensors"]["tds"]["class"] == 1


def test_device_auth_and_dashboard_auth(api, monkeypatch):
    monkeypatch.setattr(config, "ALLOW_ANONYMOUS_READS", False)
    unauthenticated = TestClient(app).get("/api/devices/demo-node/latest-reading")
    assert unauthenticated.status_code == 401
    unauthorized_device = api.post("/api/devices/demo-node/location?latitude=1&longitude=2", headers={"X-API-Key": "wrong"})
    assert unauthorized_device.status_code == 401


def test_anonymous_preview_is_read_only(api, monkeypatch):
    monkeypatch.setattr(config, "ALLOW_ANONYMOUS_READS", True)
    api.headers.pop("Authorization", None)
    assert api.get("/api/devices").status_code == 200
    assert api.get("/api/settings").status_code == 200
    assert api.put("/api/settings", json={"samplingRate": 10}).status_code == 401


def test_viewer_role_and_admin_write_boundaries(api):
    admin_profile = api.get("/api/auth/me")
    assert admin_profile.status_code == 200
    assert admin_profile.json()["role"] == "ADMIN"

    viewer_client = TestClient(app)
    registered = viewer_client.post("/api/auth/register", json={
        "name": "Read-only viewer",
        "email": "viewer@example.com",
        "password": "viewer-pass",
    })
    assert registered.status_code == 201
    assert registered.json()["user"]["role"] == "VIEWER"
    viewer_client.headers.update({"Authorization": f"Bearer {registered.json()['access_token']}"})

    created_for_training = api.post("/api/devices", json={"id": "training-node", "name": "Training node"})
    assert created_for_training.status_code == 201

    assert viewer_client.get("/api/devices").status_code == 200
    assert viewer_client.get("/api/auth/admin/users").status_code == 403
    assert viewer_client.post("/api/auth/admin/admin-emails", json={"email": "new-admin@example.com"}).status_code == 403
    assert viewer_client.post("/api/devices", json={"id": "viewer-node", "name": "Viewer node"}).status_code == 403
    assert viewer_client.patch("/api/devices/viewer-node", json={"name": "Changed"}).status_code == 403
    assert viewer_client.put("/api/devices/viewer-node/sensor-config", json={"sensors": []}).status_code == 403
    assert viewer_client.post(
        "/api/devices/training-node/training-data",
        files={"file": ("training.csv", b"invalid", "text/csv")},
    ).status_code == 403
    assert viewer_client.patch("/api/readings/999", json={"ph": 7.3}).status_code == 403
    assert viewer_client.delete("/api/readings/999").status_code == 403
    assert viewer_client.patch("/api/images/999", json={"waterClass": 1}).status_code == 403
    assert viewer_client.delete("/api/images/999").status_code == 403
    assert viewer_client.post("/api/images/999/analyze").status_code == 403

    users = api.get("/api/auth/admin/users")
    assert users.status_code == 200
    viewer = next(row for row in users.json() if row["email"] == "viewer@example.com")
    promoted = api.patch(f"/api/auth/admin/users/{viewer['id']}/role", json={"role": "ADMIN"})
    assert promoted.status_code == 409
    assert promoted.json()["detail"] == "The user must sign in with their verified Google account before becoming an Admin"
    grant = api.post("/api/auth/admin/admin-emails", json={"email": "viewer@example.com"})
    assert grant.status_code == 201
    assert grant.json()["email"] == "viewer@example.com"
    viewer_after = next(row for row in api.get("/api/auth/admin/users").json() if row["email"] == "viewer@example.com")
    assert viewer_after["role"] == "VIEWER"


def _training_csv_for_api():
    labels = pipeline.FINAL_VERDICT_LABELS
    values = [
        (4.0, 0.5, 25, 5, 0.1),
        (5.5, 3, 100, 15, 0.2),
        (7.0, 7, 250, 25, 0.3),
        (8.0, 20, 400, 32, 0.4),
        (9.0, 60, 600, 36, 0.5),
    ]
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["ph", "turbidity", "tds", "temperature", "mq136", "overall_class", "is_demo"])
    for index, label in enumerate(labels):
        for repeat in range(20):
            row = list(values[index])
            row[0] += repeat * 0.01
            row[1] += repeat * 0.01
            row[2] += repeat * 0.1
            row[3] += repeat * 0.01
            row[4] += repeat * 0.001
            writer.writerow([*row, label, "false"])
    return output.getvalue().encode("utf-8")


def test_admin_training_versioned_prediction_and_settings_retraining(api):
    if importlib.util.find_spec("sklearn") is None:
        pytest.skip("scikit-learn is required for full Random Forest integration")

    created = api.post("/api/devices", json={"id": "rf-node", "name": "RF node"})
    assert created.status_code == 201
    before = api.get("/api/devices/rf-node/classification-model").json()
    assert before["modelAvailable"] is False
    assert before["modelName"] is None

    upload = api.post(
        "/api/devices/rf-node/training-data",
        files={"file": ("labeled-readings.csv", _training_csv_for_api(), "text/csv")},
    )
    assert upload.status_code == 201, upload.text
    first_version = upload.json()["modelVersion"]
    assert upload.json()["model"]["modelName"] == "Random Forest"
    assert upload.json()["metrics"]["evaluation"] == "5-fold stratified out-of-fold"

    prediction = api.post("/api/devices/rf-node/sensor-readings", headers={"X-API-Key": "dev-device-key"}, json={
        "sensors": {"ph": 7.2, "turbidity": 3.5, "tds": 278, "temperature": 25.1, "mq136": 0.44},
    })
    assert prediction.status_code == 201, prediction.text
    assert prediction.json()["finalModel"]["modelVersion"] == first_version
    assert prediction.json()["finalModel"]["predictedLabel"] in pipeline.FINAL_VERDICT_LABELS
    assert prediction.json()["finalModel"]["isProvisional"] is True

    configuration = api.get("/api/devices/rf-node/sensor-config").json()["sensors"]
    for sensor in configuration:
        if sensor["key"] == "tds":
            sensor["rules"][0][1] = 55
            sensor["rules"][1][0] = 55
        if sensor["key"] == "mq136":
            sensor["rules"] = [
                [0, 0.15, 0, True, True],
                [0.15, 0.25, 1, False, True],
                [0.25, 0.35, 2, False, True],
                [0.35, 0.45, 3, False, True],
                [0.45, None, 4, False, False],
            ]
    saved = api.put("/api/devices/rf-node/sensor-config", json={"sensors": configuration})
    assert saved.status_code == 200, saved.text
    assert saved.json()["modelRetrained"] is True
    assert saved.json()["model"]["provisional"] is False
    versions = saved.json()["model"]["versions"]
    assert len(versions) == 2
    assert sum(1 for version in versions if version["active"]) == 1
    assert next(version for version in versions if version["active"])["modelVersion"] != first_version


def test_image_upload_analysis_and_persistent_metadata(api, monkeypatch):
    reading = api.post("/api/devices/demo-node/sensor-readings", headers={"X-API-Key": "dev-device-key"}, json={
        "sensors": {"ph": 7.2, "turbidity": 3.5, "tds": 278, "temperature": 25.1, "mq136": 0.44},
        "latitude": 1, "longitude": 2,
    }).json()

    class WasteVisionMock:
        def analyze(self, image_path):
            return {"waterClass": 1, "waterConfidence": 0.8, "algaeDetected": False,
                    "plantDetected": False, "microorganismDetected": False,
                    "garbageDetected": True, "garbageConfidence": 0.9,
                    "plasticDetected": True, "plasticConfidence": 0.95,
                    "modelVersion": "test-vision-v1", "mock": True}

    monkeypatch.setattr(pipeline, "vision_model", WasteVisionMock())
    image_buffer = BytesIO()
    Image.new("RGB", (1, 1), color="blue").save(image_buffer, format="PNG")
    png = image_buffer.getvalue()
    response = api.post(f"/api/devices/demo-node/images?latitude=1&longitude=2&reading_id={reading['id']}", headers={"X-API-Key": "dev-device-key"}, files={"file": ("sample.png", png, "image/png")})
    assert response.status_code == 201
    image_id = response.json()["id"]
    history = api.get("/api/devices/demo-node/image-history?limit=10&offset=0")
    assert history.status_code == 200
    assert history.json()["total"] == 1
    assert history.json()["items"][0]["id"] == image_id
    assert api.get("/api/devices/demo-node/image-history?limit=10&offset=1").json()["items"] == []
    analysis = api.post(f"/api/images/{image_id}/analyze")
    assert analysis.status_code == 200
    assert analysis.json()["modelVersion"] == "test-vision-v1"
    assert api.get(f"/api/images/{image_id}/analysis").status_code == 200
    events = api.get("/api/devices/demo-node/waste-events").json()
    assert {event["detectionType"] for event in events} == {"garbage", "plastic"}
    quality = api.get("/api/devices/demo-node/water-quality/current").json()
    assert quality == []  # MQ-136 has names but no calibrated numeric class yet.
    prediction_history = api.get(f"/api/devices/demo-node/prediction-history?limit=10&offset=0").json()
    final = next(row for row in prediction_history["items"] if row["id"] == reading["id"])
    assert final["finalInputs"] is None  # No fusion inputs are recorded until MQ-136 is calibrated.
    assert final["finalModel"] is None


def test_image_upload_rejects_spoofed_and_corrupt_files(api):
    fake_png = b"\x89PNG\r\n\x1a\nnot-a-real-image"
    response = api.post("/api/devices/demo-node/images", headers={"X-API-Key": "dev-device-key"}, files={"file": ("bad.png", fake_png, "image/png")})
    assert response.status_code == 415
