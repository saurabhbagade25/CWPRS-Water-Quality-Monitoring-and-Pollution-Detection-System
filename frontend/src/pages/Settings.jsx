import { useEffect, useState } from "react";
import { Activity, CheckCircle2, Cpu, Database, RefreshCw, Save, ShieldCheck, Wifi, WifiOff } from "lucide-react";
import { apiGet, apiPut } from "../api";
import { useApi } from "../hooks/useApi";

const initialSettings = {
  alertThreshold: "Medium",
  samplingRate: "5",
  emailNotifications: true,
  cameraStreamQuality: "Medium (720p)",
  apiEndpoint: import.meta.env.VITE_API_URL || "http://localhost:8000/api",
};

const dateTimeLabel = (value) => {
  if (!value) return "No reading recorded";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "No reading recorded" : date.toLocaleString();
};

const valueLabel = (value, unit = "") => {
  if (value == null || !Number.isFinite(Number(value))) return "No reading";
  return `${Number(value).toLocaleString(undefined, { maximumFractionDigits: 3 })}${unit ? ` ${unit}` : ""}`;
};

const rangeLabel = (range, unit) => {
  if (!Array.isArray(range) || range.length !== 2) return "Not configured";
  const [low, high] = range;
  return `${low}–${high}${unit ? ` ${unit}` : ""}`;
};

const SENSOR_CLASS_NAMES = {
  ph: ["Strongly_Acidic", "Acidic", "Neutral", "Slightly_Alkaline", "Strongly_Alkaline"],
  turbidity: ["Very_Low_Turbidity", "Low_Turbidity", "Moderate_Turbidity", "High_Turbidity", "Very_High_Turbidity"],
  tds: ["Very_Low_TDS", "Low_TDS", "Moderate_TDS", "High_TDS", "Very_High_TDS"],
  temperature: ["Very_Low_Temperature", "Low_Temperature", "Moderate_Temperature", "High_Temperature", "Very_High_Temperature"],
  mq136: ["Very_Low_Gas_Response", "Low_Gas_Response", "Moderate_Gas_Response", "High_Gas_Response", "Very_High_Gas_Response"],
};

const namedClass = (sensorKey, classNumber) =>
  SENSOR_CLASS_NAMES[sensorKey]?.[classNumber] || "Label unavailable";

const rangeNumber = (value) => Number(value).toLocaleString(undefined, { maximumFractionDigits: 3 });

const classRangesLabel = (rules, sensorKey) => {
  if (!Array.isArray(rules) || !rules.length) return `Thresholds not configured · names: ${SENSOR_CLASS_NAMES[sensorKey]?.join(" · ") || "—"}`;
  return rules.map(([low, high, classNumber, includeLow = true, includeHigh = true]) => {
    const lowText = low == null ? "−∞" : rangeNumber(low);
    const highText = high == null ? "+∞" : rangeNumber(high);
    const range = `${includeLow ? "[" : "("}${lowText}, ${highText}${includeHigh ? "]" : ")"}`;
    return `${namedClass(sensorKey, classNumber)}: ${range}`;
  }).join(" · ");
};

const stateClass = (value) => `state-pill state-${String(value || "unknown").toLowerCase().replace(/[^a-z]+/g, "-")}`;

const Settings = () => {
  const [settings, setSettings] = useState(initialSettings);
  const [settingsLoading, setSettingsLoading] = useState(true);
  const [settingsError, setSettingsError] = useState("");
  const [saved, setSaved] = useState(false);
  const [saving, setSaving] = useState(false);
  const [selectedDeviceId, setSelectedDeviceId] = useState("");
  const { data: overview, error: overviewError, loading: overviewLoading } = useApi("/system/overview", 15000);
  const devices = Array.isArray(overview?.devices) ? overview.devices : [];
  const selectedDevice = devices.find((device) => device.id === selectedDeviceId) || devices[0] || null;

  useEffect(() => {
    let active = true;
    apiGet("/settings")
      .then((data) => {
        if (!active) return;
        setSettings({
          alertThreshold: data.alertThreshold,
          samplingRate: String(data.samplingRate),
          emailNotifications: data.emailNotifications,
          cameraStreamQuality: data.cameraStreamQuality,
          apiEndpoint: data.apiEndpoint,
        });
      })
      .catch((err) => { if (active) setSettingsError(err.message); })
      .finally(() => { if (active) setSettingsLoading(false); });
    return () => { active = false; };
  }, []);

  const handleChange = (event) => {
    const { name, value, type, checked } = event.target;
    setSettings((previous) => ({ ...previous, [name]: type === "checkbox" ? checked : value }));
    setSaved(false);
  };

  const handleSave = async (event) => {
    event.preventDefault();
    setSettingsError("");
    setSaving(true);
    try {
      await apiPut("/settings", { ...settings, samplingRate: Number(settings.samplingRate) });
      setSaved(true);
      window.setTimeout(() => setSaved(false), 3000);
    } catch (err) {
      setSettingsError(err.message);
    } finally {
      setSaving(false);
    }
  };

  const counts = overview?.deviceCounts || { total: devices.length, online: 0, offline: devices.length };
  const sensors = Array.isArray(selectedDevice?.sensors) ? selectedDevice.sensors : [];
  const configuredSensors = selectedDevice?.configuredClassSensors || 0;
  const currentSensors = selectedDevice?.readingsAvailable || 0;

  return (
    <div className="settings-page">
      <div className="page-header">
        <div>
          <h1>System Settings</h1>
          <p>Live sensor conditions, classification defaults, and device health.</p>
        </div>
      </div>

      <section className="settings-health-section" aria-labelledby="system-health-title">
        <div className="settings-section-heading">
          <div>
            <h2 id="system-health-title">System health</h2>
            <p>API, database, and connected device status.</p>
          </div>
          <span className="settings-updated"><RefreshCw size={14} className={overviewLoading ? "is-spinning" : ""} />
            {overview?.checkedAt ? `Updated ${dateTimeLabel(overview.checkedAt)}` : overviewLoading ? "Checking status…" : "Status unavailable"}
          </span>
        </div>

        {overviewError && <div className="settings-alert" role="alert">Could not load system health: {overviewError}</div>}
        <div className="settings-health-grid">
          <div className="settings-health-card">
            <span className="settings-health-icon"><Activity size={18} /></span>
            <div><span>System</span><strong className={overview ? "health-value-good" : "health-value-muted"}>{overview?.system?.status || (overviewLoading ? "Checking" : "Unavailable")}</strong></div>
          </div>
          <div className="settings-health-card">
            <span className="settings-health-icon"><Cpu size={18} /></span>
            <div><span>API service</span><strong className={overview ? "health-value-good" : "health-value-muted"}>{overview?.system?.api || "Unavailable"}</strong></div>
          </div>
          <div className="settings-health-card">
            <span className="settings-health-icon"><Database size={18} /></span>
            <div><span>Database</span><strong className={overview ? "health-value-good" : "health-value-muted"}>{overview?.system?.database || "Unavailable"}</strong></div>
          </div>
          <div className="settings-health-card">
            <span className="settings-health-icon"><Wifi size={18} /></span>
            <div><span>Devices online</span><strong>{counts.online} <small>of {counts.total}</small></strong></div>
          </div>
        </div>
      </section>

      <section className="settings-panel" aria-labelledby="device-health-title">
        <div className="settings-section-heading">
          <div>
            <h2 id="device-health-title">Device health</h2>
            <p>Devices are considered online when a reading arrived within the last five minutes.</p>
          </div>
        </div>
        {devices.length ? (
          <div className="settings-table-scroll">
            <table className="settings-table">
              <thead><tr><th>Device</th><th>Status</th><th>Latest reading</th><th>Sensor coverage</th><th>Data source</th></tr></thead>
              <tbody>
                {devices.map((device) => (
                  <tr key={device.id}>
                    <td><strong>{device.name}</strong><small>{device.id}</small></td>
                    <td><span className={stateClass(device.status)}>{device.status === "Online" ? <Wifi size={13} /> : <WifiOff size={13} />}{device.status}</span></td>
                    <td>{dateTimeLabel(device.lastSeen)}</td>
                    <td>{device.readingsAvailable} / {device.sensorCount} sensors</td>
                    <td>{device.isDemo ? <span className="settings-demo-label">Synthetic demo</span> : device.lastSeen ? "Device reading" : "Waiting for data"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="settings-empty">{overviewLoading ? "Loading device status…" : "No devices have been registered yet."}</p>
        )}
      </section>

      <section className="settings-panel" aria-labelledby="sensor-health-title">
        <div className="settings-section-heading settings-sensor-heading">
          <div>
            <h2 id="sensor-health-title">Current sensor conditions</h2>
            <p>Latest readings and rule-based condition limits for each sensor.</p>
          </div>
          {devices.length > 1 && (
            <label className="settings-device-select">Device
              <select value={selectedDevice?.id || selectedDeviceId} onChange={(event) => setSelectedDeviceId(event.target.value)}>
                {devices.map((device) => <option key={device.id} value={device.id}>{device.name} ({device.id})</option>)}
              </select>
            </label>
          )}
        </div>
        {selectedDevice ? (
          <>
            <div className="settings-sensor-summary">
              <span><strong>{selectedDevice.name}</strong> · {selectedDevice.id}</span>
              <span>{currentSensors} of {sensors.length} sensors have current readings</span>
              {selectedDevice.isDemo && <span className="settings-demo-label">Synthetic demo data</span>}
            </div>
            <div className="settings-table-scroll">
              <table className="settings-table settings-sensor-table">
                <thead><tr><th>Sensor</th><th>Current reading</th><th>Condition</th><th>Normal range</th><th>Watch range</th><th>Current class</th></tr></thead>
                <tbody>
                  {sensors.map((sensor) => (
                    <tr key={sensor.key}>
                      <td><strong>{sensor.label}</strong><small>{sensor.key}</small></td>
                      <td>{valueLabel(sensor.value, sensor.unit)}</td>
                      <td><span className={stateClass(sensor.condition)}>{sensor.condition}</span></td>
                      <td>{rangeLabel(sensor.normalRange, sensor.unit)}</td>
                      <td>{rangeLabel(sensor.watchRange, sensor.unit)}</td>
                      <td>{sensor.classLabel || (Number.isInteger(sensor.classNumber) ? namedClass(sensor.key, sensor.classNumber) : "—")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : (
          <p className="settings-empty">Current sensor readings will appear after a device is registered and sends data.</p>
        )}
      </section>

      <section className="settings-panel" aria-labelledby="classification-title">
        <div className="settings-section-heading">
          <div>
            <h2 id="classification-title">Sensor classification defaults</h2>
            <p>Class ranges used by the sensor classifier are separate from the normal/watch condition limits above.</p>
          </div>
        </div>
        {selectedDevice ? (
          <div className="settings-table-scroll">
            <table className="settings-table settings-class-table">
              <thead><tr><th>Sensor</th><th>Configuration source</th><th>Class boundaries</th><th>Readiness</th></tr></thead>
              <tbody>
                {sensors.map((sensor) => (
                  <tr key={sensor.key}>
                    <td><strong>{sensor.label}</strong></td>
                    <td>{sensor.classificationSource}</td>
                    <td>{classRangesLabel(sensor.classRules, sensor.key)}</td>
                    <td><span className={stateClass(sensor.classificationConfigured ? "Configured" : "Unconfigured")}>
                      {sensor.classificationConfigured ? <CheckCircle2 size={13} /> : <ShieldCheck size={13} />}
                      {sensor.classificationConfigured ? "Configured" : "Not configured"}
                    </span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="settings-empty">No sensor class mappings are available until a device is registered.</p>
        )}
        {selectedDevice && configuredSensors === 0 && (
          <p className="settings-config-note">The pH, turbidity, TDS, and temperature boundaries use the ranges provided for this project. MQ-136 class names are shown, but its numeric response boundaries remain unconfigured until the sensor is calibrated. Normal/watch limits above are separate from these named ML classes.</p>
        )}
      </section>

      <section className="settings-panel settings-preferences" aria-labelledby="preferences-title">
        <div className="settings-section-heading">
          <div>
            <h2 id="preferences-title">Dashboard preferences</h2>
            <p>These saved preferences do not change sensor calibration or classification limits.</p>
          </div>
        </div>
        {settingsError && <div className="settings-alert" role="alert">{settingsError}</div>}
        {settingsLoading ? <p className="settings-empty">Loading saved preferences…</p> : (
          <form className="settings-form" onSubmit={handleSave}>
            <label>Sampling frequency (seconds)
              <input type="number" name="samplingRate" value={settings.samplingRate} onChange={handleChange} min="1" max="60" />
            </label>
            <label>Camera stream quality
              <select name="cameraStreamQuality" value={settings.cameraStreamQuality} onChange={handleChange}>
                <option value="Low (480p)">Low (480p)</option>
                <option value="Medium (720p)">Medium (720p)</option>
                <option value="High (1080p)">High (1080p)</option>
              </select>
            </label>
            <label>Backend endpoint
              <input type="url" name="apiEndpoint" value={settings.apiEndpoint} onChange={handleChange} />
            </label>
            <label>Anomaly sensitivity
              <select name="alertThreshold" value={settings.alertThreshold} onChange={handleChange}>
                <option value="Low">Low</option><option value="Medium">Medium</option><option value="High">High</option>
              </select>
            </label>
            <label className="settings-checkbox-label">
              <input type="checkbox" name="emailNotifications" checked={settings.emailNotifications} onChange={handleChange} />
              <span><strong>Email notifications</strong><small>Enable email alerts for water parameter breaches.</small></span>
            </label>
            <div className="settings-form-actions">
              <button type="submit" className="auth-button settings-save-button" disabled={saving}>
                <Save size={17} /> {saving ? "Saving…" : saved ? "Saved" : "Save preferences"}
              </button>
              {saved && <span className="settings-saved"><CheckCircle2 size={15} /> Preferences saved</span>}
            </div>
          </form>
        )}
      </section>
    </div>
  );
};

export default Settings;
