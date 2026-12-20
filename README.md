# CWPRS Integrated Water Quality & Pollution Detection

This project is a full-stack water quality monitoring and pollution detection system that combines AI/ML models with backend services, REST APIs, database management, real-time data processing, predictions, and interactive dashboards.

Full-stack source package with the existing React/Vite dashboard and an expanded FastAPI backend. The backend preserves the current dashboard APIs and adds device ingestion, normalized sensor and GPS history, image storage/analysis, waste events, model-provider seams, and WebSocket updates.

## Project contents

- `frontend/`: React 18, Vite, React Router, Recharts. Its existing API client reads `VITE_API_URL`.
- `backend/`: FastAPI, SQLAlchemy, JWT auth, Alembic migrations, local development image storage, OpenAPI docs, and model provider interfaces.

## Run locally

Backend (PowerShell):

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
# Edit DATABASE_URL with the MySQL username/password/host for water_quality_db.
# Configure real sensor class mappings before using device-scoped ingestion.
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Frontend, in a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` to go straight to the dashboard; a login window is not forced at startup. The Vite development server proxies same-origin `/api` and `/media` requests to FastAPI on port 8000, avoiding browser CORS and `localhost` address mismatches. For a deployed frontend/API on different origins, set `VITE_API_URL` to the API base URL. The local `.env.example` enables read-only guest access so the dashboard and history pages can be previewed; protected writes require an account. Login and registration are available. API docs are at `http://localhost:8000/docs`. The default `.env.example` targets your MySQL database and disables demo seeding. To use SQLite for a local demo instead, change `DATABASE_URL` to `sqlite:///./cwprs.db` and set `SEED_DEMO_DATA=1`; seeded samples are labeled synthetic.

The Map page has one Google map with a device-history summary, start/latest coordinates, GPS distance, elapsed time, and a Google Maps route link. With a restricted `VITE_GOOGLE_MAPS_API_KEY` configured, recorded GPS positions appear as timestamped markers connected in time order on that same map. The history table below supports all history, 24-hour, 7-day, 30-day, and one-year ranges and links each point to Google Maps. Without the JavaScript API key, the embedded Google map shows the latest point and the complete history remains available below; the API key is required to overlay historical markers and the blue GPS track.

Profile shows the authenticated account ID, role, and creation date when the backend provides them. Settings includes live API/database and per-device health, current readings for the five core sensors plus dissolved oxygen and battery voltage, their normal/watch condition ranges, and the configured ML class boundaries. Empty class boundaries are shown as unconfigured; the normal/watch ranges are not treated as ML classes.

New registrations are Viewers. To create the first Admin, set that account's email in `ADMIN_EMAILS` in `backend/.env` and sign in with the matching verified Google account. After that, only an Admin can add another Google email in the Admin page; the invited account receives Admin access after signing in with that verified Google account. Revoking the invite demotes that account to Viewer. Admins can set per-device sensor class cutoffs and edit or delete sensor history and saved camera snapshots; viewers can browse those records. The API enforces these role checks on every administrative write. Numeric MQ-136 cutoffs remain unavailable until that sensor has been calibrated.

## Use the supplied MySQL 8 database

The project is configured to use your CWPRS MySQL schema. For a new MySQL database, import `backend/sql/cwprs_mysql_schema.sql` into MySQL 8. If you've already imported your schema, skip that step. Copy `backend/.env.example` or `backend/.env.mysql.example` to `backend/.env` and edit `DATABASE_URL` with your host and credentials. URL-encode reserved characters in passwords. Then run `alembic upgrade head` from `backend` before starting FastAPI. The migration adds the app's device/history tables and compatible columns, maps `monitoring_nodes.node_uid` to dashboard devices, backfills normalized history from existing readings, and preserves the original `ml_predictions`, `alerts`, and `v_water_quality_reports` objects.

The ML History page reads existing labels and confidence values from `ml_predictions` alongside new app predictions. The supplied SQL's sample `Safe Drinking Water Baseline` row has no model provenance; the UI marks such values as stored legacy data and does not treat their confidence as validated. Use `SEED_DEMO_DATA=0` for this existing database.

## Integration status and assumptions

The frontend already calls the backend for dashboard, history, map, camera, ML analysis, reports, settings, and authentication. Its sensor class names and the pH, turbidity, TDS, and temperature thresholds are set to the values supplied for this CWPRS project. MQ-136 class names are listed, while numeric limits remain unset until the gas response is calibrated. Camera classes 1–5 are `Normal_Water`, `Discolored_or_Muddy_Water`, `Algal_Growth`, `Floating_Waste`, and `Surface_Contamination`. Final classes 1–5 are `Good`, `Moderate`, `Warning`, `Poor`, and `Critical_or_Verification_Required`. The original UI's rule-based status/score remains as legacy behavior and is not presented as a trained model.

Sensor readings are assigned their individual named classes from the configured sensor ranges. The project now includes one supervised, versioned Random Forest for the overall class, trained from all five sensor inputs and integrated with device ingestion and the ML Analysis history. It is not active in the supplied database because its six saved readings are synthetic and there are no verified overall-class labels. The five final class names do not define a rule that can safely generate those labels; an administrator must upload real, labeled readings. Training requires at least 20 readings for each final class, evaluates with stratified five-fold cross-validation, and stores model and dataset versions. MQ-136 uses its raw response and marks predictions provisional until calibrated class ranges are configured. Camera classification remains a separate model/provider and is not an input to this five-sensor Random Forest.

See [`backend/README.md`](backend/README.md) for architecture, setup, all API routes, data examples, model replacement, realtime events, testing, storage, and deployment guidance. FastAPI publishes OpenAPI and Swagger at `/openapi.json` and `/docs`.
