# CWPRS Water Quality Backend

FastAPI backend for the included React/Vite dashboard. Existing dashboard endpoints and JWT authentication remain available. New hardware, GPS, image, inference, and waste-event APIs extend those contracts.

The dashboard opens directly without a login page. Local preview templates enable read-only guest access with `ALLOW_ANONYMOUS_READS=1`; write operations still require authentication, and production startup fails if guest reads are enabled. Login and registration routes remain available for the later authentication rollout.

## What the included frontend expects

The UI calls `GET /api/sensors/latest`, `/history`, `/analysis/latest`, `/location/latest`, `/camera/latest`, `/system/overview`, reports, settings, and auth routes. The latest-sensor response retains its `sensors[]`, `overall_status`, and `score` fields. History retains `timestamp`, `ph`, `turbidity`, `tds`, `temperature`, and `mq136`. Map and camera retain `latitude`/`longitude`/`label` and `online`/`image_url`/`captured_at`. Fresh development databases include six hourly synthetic readings, a generated illustrative snapshot, and clearly marked example analyses/events. Synthetic readings, images, events, and model outputs carry an `is_demo`/`isDemo` flag; demo confidence and probabilities are left empty.

Those legacy endpoints preserve the dashboard's current five configured keys and shape. The existing `app/quality_rules.py` status/score calculation remains a legacy heuristic for the original UI; it is not represented as either trained Random Forest model. Named classes are category labels only; thresholds and model validity still require calibration and validation. Set `SEED_DEMO_DATA=0` to avoid inserting synthetic examples.

## Architecture

- `app/routers/`: auth, dashboard-compatible endpoints, device ingestion, GPS, images, analysis, and history.
- Graphs: the dashboard renders interactive charts with Recharts. Matplotlib generates backend report plots, which are embedded into ReportLab PDFs.
- The Map page displays one Google map. To draw recorded GPS positions and the timestamp-ordered route on it, set `VITE_GOOGLE_MAPS_API_KEY` in `frontend/.env`, enable the Google Maps JavaScript API, and restrict the browser key to the frontend HTTP origins. `VITE_GOOGLE_MAP_ID` defaults to Google's demo map ID for development; use a project map ID for production. Without a Maps JavaScript API key, the original Google map shows the latest position and the GPS history table remains below it.
- `app/models.py`: SQLAlchemy entities for users, devices, legacy readings, configurable sensor definitions, normalized sensor measurements, GPS points, images, camera analysis, predictions, waste events, and settings.
- `app/ml/`: named sensor-range classification, labeled-dataset validation, five-fold Random Forest training/evaluation, versioned artifact registry, and replaceable camera/sensor provider interfaces. Mock camera/sensor providers are development-only and visibly versioned; seeded synthetic rows are never eligible for training.
- `app/storage.py`: local filesystem adapter with path traversal protection. The database stores keys and metadata, never image bytes. Replace this adapter for S3 or another object store.
- `app/realtime.py`: WebSocket event broadcast.
- `migrations/`: ordered Alembic schema, lineage, and query-index migrations.
- `tests/`: unit tests for mapping validation, inference boundaries, feature generation, and storage safety.

## Setup

From this directory (the development install includes the test runner):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

For production, install `requirements.txt`; it includes scikit-learn for Random Forest training and inference. `requirements-dev.txt` adds pytest and httpx. Edit `.env`. Set a strong `SECRET_KEY` and `DEVICE_API_KEY`; production startup rejects the development defaults. The supplied MySQL schema is the configured project database: `mysql+pymysql://user:password@host:3306/water_quality_db?charset=utf8mb4`. URL-encode reserved characters in the username/password. Set `CORS_ORIGINS` to the exact frontend origins. SQLite remains available for a local demo by explicitly changing `DATABASE_URL`.

### Sensor class configuration

`SENSOR_CONFIG_JSON` defines the supplied five-class sensor taxonomy with zero-based IDs 0–4. pH: Strongly_Acidic (<4.5), Acidic (4.5–<6.5), Neutral (6.5–<7.6), Slightly_Alkaline (7.6–8.5 inclusive), Strongly_Alkaline (>8.5). Turbidity (NTU): Very_Low_Turbidity (0–1), Low_Turbidity (>1–5), Moderate_Turbidity (>5–10), High_Turbidity (>10–50), Very_High_Turbidity (>50). TDS (mg/L): Very_Low_TDS (0–50), Low_TDS (>50–150), Moderate_TDS (>150–300), High_TDS (>300–500), Very_High_TDS (>500). DS18B20 temperature (°C): Very_Low_Temperature (<10), Low_Temperature (10–<20), Moderate_Temperature (20–<30), High_Temperature (30–<35), Very_High_Temperature (≥35). The interval endpoints make decimal values contiguous and resolve the stated one-decimal bands. MQ-136 has five named categories (Very_Low_Gas_Response, Low_Gas_Response, Moderate_Gas_Response, High_Gas_Response, Very_High_Gas_Response), but no numeric boundaries are invented: readings are retained with no class until calibrated rules are configured. Device mappings use five-item rules `[minimum, maximum, classId, includeMinimum, includeMaximum]`; either bound may be `null` for an open-ended interval. Empty rules are valid for uncalibrated MQ-136.

`WATER_QUALITY_CLASSES_JSON` defines the final classes: 1 `Good`, 2 `Moderate`, 3 `Warning`, 4 `Poor`, and 5 `Critical_or_Verification_Required`. Camera classes are 1 `Normal_Water`, 2 `Discolored_or_Muddy_Water`, 3 `Algal_Growth`, 4 `Floating_Waste`, and 5 `Surface_Contamination`.

The ML Analysis page displays the supplied names, current sensor readings, per-sensor range classes, and saved prediction history. The overall Random Forest is trained on four configured sensor class IDs plus the MQ-136 class ID when calibrated, or its raw numeric response until then. It predicts the five named final classes and stores the model version, probabilities, confidence, and input classes with each reading. Predictions made before MQ-136 calibration are marked provisional. Sensor category IDs are derived independently from the configured ranges; they are not predicted by separate Random Forests. The image model remains a separate provider and is not included in this sensor-only overall model.

An overall training label is not inferred from the five sensor class definitions. Those definitions classify individual readings but do not specify which combinations mean `Good`, `Moderate`, `Warning`, `Poor`, or `Critical_or_Verification_Required`. The labeled CSV therefore needs a verified `overall_class` ground-truth value for every real row. The training endpoint rejects demo data and requires at least 20 rows per final class before five-fold stratified evaluation. It saves an immutable model/dataset version and updates the active model pointer only after training succeeds. Updating class boundaries retrains from the active version's source CSV using the new sensor mappings; a failure leaves the previous settings and model active.

See [`ML_TRAINING.md`](ML_TRAINING.md) for the CSV schema, current model inputs, minimum class counts, and labeling workflow.

### Database and run

```powershell
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

### Connect the supplied CWPRS MySQL schema

For a new MySQL database, import `sql/cwprs_mysql_schema.sql` into MySQL 8 first (it creates `water_quality_db`). If you've already imported your schema, skip that step. Install `requirements.txt`, and set `.env` using `.env.mysql.example` as a template. Run `alembic upgrade head` from this directory before starting the API. The migration keeps the original station IDs and links them to app devices by `node_uid`; it adds app metadata/history columns, imports each existing reading into normalized sensor/GPS history, and associates existing camera frames with their station and source reading. It retains and maps the original `ml_predictions` table so the ML History page shows its stored prediction text, confidence, issue, solution, and pollution flag. New readings can also store optional dissolved-oxygen and battery-voltage values.

Migrations `0004_project_named_sensor_classes` and `0005_camera_and_final_classification` update stored class rules and names, recalculate sensor history from raw values, remap camera history, and clear final predictions that used the incompatible prior verdict classes. Raw readings and prediction-history rows are retained. A trained model must be retrained and labeled for the supplied output classes before it can produce a valid final classification.

Keep `SEED_DEMO_DATA=0` for an existing MySQL database. The SQL sample row named `Safe Drinking Water Baseline` has a hard-coded confidence and no model version/provenance. The app displays legacy rows as stored database values, but cannot validate that confidence or classify its scientific validity. New provider predictions are stored separately in `model_predictions` with model/version and input features. The SQL report view and existing alerts table are preserved.

Swagger/OpenAPI: <http://localhost:8000/docs>. The API schema is generated from FastAPI route and Pydantic definitions. For a fresh database, the app creates tables and inserts six clearly marked demo readings unless `SEED_DEMO_DATA=0`. Existing databases should be upgraded with Alembic before running the app.

## Authentication

- Dashboard routes require `Authorization: Bearer <access_token>`. Register/login through `/api/auth/register` and `/api/auth/login`.
- The login page also supports Google Identity Services through `POST /api/auth/google`. Set the same Google OAuth Web client ID as `GOOGLE_CLIENT_ID` in `backend/.env` and `VITE_GOOGLE_CLIENT_ID` in `frontend/.env`; add the frontend origin (for example `http://localhost:5173`) to the OAuth client's authorized JavaScript origins. Install the updated backend requirements. The backend verifies Google's ID token and requires a verified email before issuing a CWPRS JWT. Until both client IDs are configured, email/password login continues to work and the app dashboard remains available without a forced login.

## Roles and admin access

- Sign-ups receive the `VIEWER` role. Viewers can read dashboard data, histories, and snapshots.
- Administrators can manage account roles, change/delete saved sensor readings, edit/delete snapshots, and save device sensor-class boundaries. The API checks the role on each write; hiding controls in the frontend is not the security boundary.
- To bootstrap the first administrator, add the administrator's Google account email to `ADMIN_EMAILS` in `backend/.env` (comma-separated). That account must sign in with Google so the backend can confirm its email. Do not add an email to `ADMIN_EMAILS` before authorized access to that mailbox is established.
- After the first admin signs in, use **Admin** in the sidebar to authorize another Google email. That account receives Admin access after Google verifies the same email at sign-in. Admins can revoke an authorization, which demotes that account to Viewer. Password-only accounts cannot be promoted to Admin.
- Apply Alembic migrations with `alembic upgrade head` from `backend` before using an existing database.
- Legacy `/api/sensors/readings` and `/api/camera/upload` retain `X-API-Key: <DEVICE_API_KEY>` for compatibility.
- Device-scoped ingestion accepts the same key, or a per-device override from `DEVICE_API_KEYS_JSON`, keyed by device ID.
- WebSocket clients connect to `/api/realtime?token=<access_token>`.

## API overview

All paths below are under `/api`.

| Area | Routes | Access |
|---|---|---|
| Existing dashboard | `GET /sensors/latest`, `/history?hours=24`, `/analysis/latest`, `/location/latest`, `/camera/latest` | JWT |
| Auth/profile | `POST /auth/register`, `/auth/login`, `/auth/google`, `GET /auth/me` | Public for register/login/Google; JWT for profile |
| Admin email grants | `GET/POST /auth/admin/admin-emails`, `DELETE /auth/admin/admin-emails/{email}` | Admin |
| Device records | `GET /devices`, `GET /devices/{deviceId}`, `POST /devices`, `PATCH /devices/{deviceId}` | JWT |
| Sensor configuration | `GET/PUT /devices/{deviceId}/sensor-config` | JWT |
| Sensor data | `POST /devices/{deviceId}/sensor-readings`, `GET /devices/{deviceId}/sensor-readings`, `GET /devices/{deviceId}/latest-reading` | Device key for POST; JWT for reads |
| ML prediction history | `GET /devices/{deviceId}/prediction-history?limit=100&offset=0` | JWT |
| GPS | `POST /devices/{deviceId}/location`, `GET /devices/{deviceId}/location`, `/location-history?hours=168&limit=50&offset=0` or `/location-history?all=true`, `/route` | Device key for POST; JWT or local read-only guest for reads |
| Images | `POST /devices/{deviceId}/images`, `GET /devices/{deviceId}/images`, `/image-history?limit=24&offset=0`, `GET /images/{imageId}` | Device key for POST; JWT or local read-only guest for reads |
| Vision analysis | `POST /images/{imageId}/analyze`, `GET /images/{imageId}/analysis` | JWT |
| Waste | `GET /devices/{deviceId}/waste-events`, `GET /waste-events/{eventId}` | JWT |
| Water quality | `GET /devices/{deviceId}/water-quality/current`, `/history`, `/{analysisId}`, `GET /water-quality/classes` | JWT |
| Correlated analysis cycle | `GET /devices/{deviceId}/analysis-cycles/latest`, `/analysis-cycles/history?limit=100` | JWT |
| System overview and settings | `GET /system/overview`, `GET/PUT /settings` | JWT or local read-only guest for GET; JWT for PUT |
| Reports | `/reports/summary`, `/reports/pdf`, `/reports/export.csv` | JWT |
| Health/realtime | `GET /health`, `WS /realtime?token=...` | health public; WebSocket JWT |

Query options include `hours`, `limit`, and `start`/`end` on route history. Open `/docs` for complete response schemas.

The analysis-cycle endpoints return the correlated reading, normalized sensor values/classes, sensor model result, image/vision result, location, and final model result when a complete final prediction exists. Each prediction and location/image result includes a demo-provenance flag.

The ML Prediction page uses the per-reading prediction history endpoint. The response contains `items`, `total`, `limit`, and `offset`; the UI pages through the entire device history instead of stopping at the latest 500 readings. Each row contains every stored sensor measurement (including optional dissolved oxygen and battery voltage) and available sensor, camera, final, and legacy MySQL model outputs. A separate current-data panel fetches the latest reading independently of the selected history page.

### Sensor ingestion example

Use the five keys configured in `SENSOR_CONFIG_JSON`; values here are shape examples only and are not calibration recommendations:

```json
{
  "timestamp": "2026-10-07T10:00:00Z",
  "sensors": {"ph": 7.2, "turbidity": 3.5, "tds": 278, "temperature": 25.1, "mq136": 0.44},
  "latitude": 18.5204,
  "longitude": 73.8567
}
```

Send this to `POST /api/devices/{deviceId}/sensor-readings` with `X-API-Key`. The server validates the configured sensor key set, stores raw values and mapped classes in separate measurement rows, persists GPS, and records a sensor-model prediction only when the provider is configured and the five classes are available.

### Image upload example

Multipart form field `file`, optional `timestamp`, `latitude`, `longitude`, and `reading_id` query parameters. Accepted content is decoded and validated as JPEG, PNG, or WebP up to 5 MB and 50 megapixels. The original image is retained under a generated device-scoped key. The API stores image metadata and serves it through `/media/{storageKey}`. If `reading_id` is supplied, it must belong to the same device; coordinates are inherited from that reading when omitted.

After upload, an authenticated `POST /api/images/{imageId}/analyze` runs the configured vision provider, stores structured results, and creates waste-event records for positive garbage/plastic detections. It links final fusion predictions to the sensor reading when an associated reading has all five mapped classes.

Retrieve a correlated completed cycle at `GET /api/devices/{deviceId}/analysis-cycles/latest`; read multiple completed cycles from `/api/devices/{deviceId}/analysis-cycles/history?limit=100`. The response combines location, raw values and mapped sensor classes, sensor model output, camera analysis/image reference, final model output, and `isDemo` provenance. A cycle is returned only after a final prediction exists.

## Random Forest training and inference

The project trains one device-scoped Random Forest for the overall five-class result. It uses pH, turbidity, TDS, and temperature class IDs derived from the current per-device boundaries, plus the MQ-136 class ID when calibrated or the raw MQ-136 response until then. The sensor classes themselves remain independent range classifications. The camera model is separate and is not an input to this five-sensor classifier.

An Admin uploads a UTF-8 CSV through **Admin → Overall Random Forest**. Required columns are `ph,turbidity,tds,temperature,mq136,overall_class`; optional `is_demo` may mark provenance. Use the exact target labels `Good`, `Moderate`, `Warning`, `Poor`, and `Critical_or_Verification_Required`. Rows must contain real measurements and a verified overall label. The backend derives the individual sensor classes from the configured ranges, rejects demo rows, and requires at least 20 labeled examples per overall class. It evaluates with stratified five-fold out-of-fold predictions and records accuracy, balanced accuracy, macro F1, per-class metrics, confusion matrix, class counts, feature order, dataset SHA-256, and scikit-learn version.

The five overall class descriptions do not specify a rule for turning sensor combinations into an overall label. Do not fabricate `overall_class` values from sensor thresholds. Obtain labels from an approved expert/ground-truth process. The included CSV template contains headers only. The current local database has six synthetic/demo readings and no real labeled dataset, so it intentionally has no active trained model.

The API stores immutable dataset and model files and model-version metadata, including SHA-256 hashes. It switches the device's active version only after training, artifact writing, and the database transaction succeed. Admin class-boundary edits retrain from the active model's source dataset using the proposed ranges before committing the settings; a failed retrain preserves the current settings and model. The authenticated `GET /api/devices/{deviceId}/classification-model` endpoint exposes readiness, the active version, evaluation metrics, feature order, provisional status, and recent version metadata. Device ingestion runs the active model and persists its predicted label, probabilities, confidence, version, and sensor features with each reading. If inference fails, it stores the reading and returns `modelStatus: unavailable` without inventing a result.

Install `requirements.txt` to enable training and inference. `MOCK_MODELS_ENABLED=1` is intended for local demo camera/sensor provider behavior only and is not model validation. MQ-136 remains provisional until its actual sensor response is calibrated and numeric class ranges are configured. Keep `MODEL_DIR` and `ML_DATA_DIR` on durable, access-controlled storage in deployments; joblib artifacts must only be loaded from trusted files.

## WebSocket events

Connect using a valid dashboard JWT as a query token. JSON envelopes use `{ "event": "...", "data": {...} }`. Event names include `sensor.reading.created`, `gps.position.created`, `camera.image.created`, `camera.analysis.completed`, `waste.detected`, and `water-quality.classified`. Waste and final-class events are sent only when the configured provider actually returns them. This in-process broadcast is suitable for one API worker; use Redis/pub-sub for multi-worker deployment.

## Tests

```powershell
pytest
```

Tests cover device authentication, sensor config and ingestion, GPS route retrieval, image validation and analysis, waste/final prediction creation, model interfaces, fusion feature generation, and local storage path safety. The suite uses an in-memory SQLite database; run database migration checks separately for the deployment's target database.

## Deployment notes

Run Alembic migrations before serving traffic. Set production secrets, disable mock providers, configure exact CORS origins, use PostgreSQL, put `MEDIA_DIR` on durable storage or replace the adapter with object storage, terminate TLS at a trusted proxy, and restrict device credentials per device. The local upload adapter and in-memory WebSocket manager are single-instance development implementations. Google Maps rendering remains in the frontend; route/location APIs return timestamped coordinates for the UI.
