import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, MailPlus, Save, ShieldCheck, Trash2, Users, Waves } from "lucide-react";
import { apiDelete, apiGet, apiPatch, apiPost, apiPut, apiUpload } from "../api";
import { useAuth } from "../context/AuthContext";

const CLASS_NAMES = {
  ph: ["Strongly_Acidic", "Acidic", "Neutral", "Slightly_Alkaline", "Strongly_Alkaline"],
  turbidity: ["Very_Low_Turbidity", "Low_Turbidity", "Moderate_Turbidity", "High_Turbidity", "Very_High_Turbidity"],
  tds: ["Very_Low_TDS", "Low_TDS", "Moderate_TDS", "High_TDS", "Very_High_TDS"],
  temperature: ["Very_Low_Temperature", "Low_Temperature", "Moderate_Temperature", "High_Temperature", "Very_High_Temperature"],
  mq136: ["Very_Low_Gas_Response", "Low_Gas_Response", "Moderate_Gas_Response", "High_Gas_Response", "Very_High_Gas_Response"],
};

const CAMERA_CLASSES = ["Normal_Water", "Discolored_or_Muddy_Water", "Algal_Growth", "Floating_Waste", "Surface_Contamination"];
const UNIT_SUFFIX = { ph: "pH", turbidity: "NTU", tds: "mg/L", temperature: "°C", mq136: "calibrated response" };

const Admin = () => {
  const { user, isAdmin } = useAuth();
  const [users, setUsers] = useState([]);
  const [adminEmails, setAdminEmails] = useState([]);
  const [newAdminEmail, setNewAdminEmail] = useState("");
  const [devices, setDevices] = useState([]);
  const [deviceId, setDeviceId] = useState("");
  const [sensorConfigs, setSensorConfigs] = useState([]);
  const [mqCutoffs, setMqCutoffs] = useState(["", "", "", ""]);
  const [modelStatus, setModelStatus] = useState(null);
  const [trainingFile, setTrainingFile] = useState(null);
  const [roleDrafts, setRoleDrafts] = useState({});
  const [loading, setLoading] = useState(true);
  const [configLoading, setConfigLoading] = useState(false);
  const [savingUser, setSavingUser] = useState(null);
  const [savingAdminEmail, setSavingAdminEmail] = useState(false);
  const [removingAdminEmail, setRemovingAdminEmail] = useState(null);
  const [savingConfig, setSavingConfig] = useState(false);
  const [trainingModel, setTrainingModel] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!isAdmin) return undefined;
    let active = true;
    Promise.all([apiGet("/auth/admin/users"), apiGet("/devices"), apiGet("/auth/admin/admin-emails")])
      .then(([userRows, deviceRows, emailRows]) => {
        if (!active) return;
        setUsers(userRows);
        setAdminEmails(emailRows);
        setRoleDrafts(Object.fromEntries(userRows.map((row) => [row.id, row.role === "ADMIN" ? "ADMIN" : "VIEWER"])));
        setDevices(deviceRows);
        if (deviceRows.length) setDeviceId(deviceRows[0].id);
      })
      .catch((cause) => { if (active) setError(cause.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [isAdmin]);

  useEffect(() => {
    if (!isAdmin || !deviceId) { setSensorConfigs([]); return undefined; }
    let active = true;
    setConfigLoading(true);
    Promise.all([
      apiGet(`/devices/${encodeURIComponent(deviceId)}/sensor-config`),
      apiGet(`/devices/${encodeURIComponent(deviceId)}/classification-model`),
    ])
      .then(([config, model]) => {
        if (!active) return;
        setSensorConfigs(config.sensors || []);
        const mqRules = config.sensors?.find((sensor) => sensor.key === "mq136")?.rules || [];
        setMqCutoffs(mqRules.length === 5 ? mqRules.slice(0, 4).map((rule) => String(rule[1] ?? "")) : ["", "", "", ""]);
        setModelStatus(model);
      })
      .catch((cause) => { if (active) setError(cause.message); })
      .finally(() => { if (active) setConfigLoading(false); });
    return () => { active = false; };
  }, [deviceId, isAdmin]);

  const saveRole = async (target) => {
    setError(""); setNotice(""); setSavingUser(target.id);
    try {
      const updated = await apiPatch(`/auth/admin/users/${target.id}/role`, { role: roleDrafts[target.id] });
      setUsers((previous) => previous.map((row) => row.id === updated.id ? updated : row));
      setNotice(`Role updated for ${updated.email}.`);
    } catch (cause) { setError(cause.message); }
    finally { setSavingUser(null); }
  };

  const addAdminEmail = async (event) => {
    event.preventDefault();
    setError(""); setNotice(""); setSavingAdminEmail(true);
    try {
      const added = await apiPost("/auth/admin/admin-emails", { email: newAdminEmail.trim() });
      setAdminEmails((previous) => [...previous, { ...added, google_email_verified: false, role: null }].sort((a, b) => a.email.localeCompare(b.email)));
      setNewAdminEmail("");
      setNotice(`${added.email} can become an Admin after verified Google sign-in.`);
    } catch (cause) { setError(cause.message); }
    finally { setSavingAdminEmail(false); }
  };

  const removeAdminEmail = async (entry) => {
    setError(""); setNotice(""); setRemovingAdminEmail(entry.email);
    try {
      await apiDelete(`/auth/admin/admin-emails/${encodeURIComponent(entry.email)}`);
      setAdminEmails((previous) => previous.filter((item) => item.email !== entry.email));
      setUsers((previous) => previous.map((item) => item.email === entry.email ? { ...item, role: "VIEWER" } : item));
      const target = users.find((item) => item.email === entry.email);
      if (target) setRoleDrafts((previous) => ({ ...previous, [target.id]: "VIEWER" }));
      setNotice(`Admin authorization removed for ${entry.email}.`);
    } catch (cause) { setError(cause.message); }
    finally { setRemovingAdminEmail(null); }
  };

  const setBoundary = (sensorIndex, boundaryIndex, rawValue) => {
    const next = sensorConfigs.map((sensor) => ({ ...sensor, rules: (sensor.rules || []).map((rule) => [...rule]) }));
    const rules = next[sensorIndex].rules;
    const value = rawValue === "" ? null : Number(rawValue);
    rules[boundaryIndex][1] = value;
    rules[boundaryIndex + 1][0] = value;
    setSensorConfigs(next);
    if (next[sensorIndex].key === "mq136") {
      setMqCutoffs(rules.slice(0, 4).map((rule) => String(rule[1] ?? "")));
    }
    setNotice(""); setError("");
  };

  const setMqCutoff = (index, value) => {
    setMqCutoffs((previous) => previous.map((cutoff, cutoffIndex) => cutoffIndex === index ? value : cutoff));
    setNotice(""); setError("");
  };

  const mqCutoffsValid = mqCutoffs.every((value) => value.trim() !== "" && Number.isFinite(Number(value)) && Number(value) >= 0)
    && mqCutoffs.every((value, index) => index === 0 || Number(value) > Number(mqCutoffs[index - 1]));

  const setBoundaryOwner = (sensorIndex, boundaryIndex, owner) => {
    const next = sensorConfigs.map((sensor) => ({ ...sensor, rules: (sensor.rules || []).map((rule) => [...rule]) }));
    const lowerOwnsBoundary = owner === "lower";
    next[sensorIndex].rules[boundaryIndex][4] = lowerOwnsBoundary;
    next[sensorIndex].rules[boundaryIndex + 1][3] = !lowerOwnsBoundary;
    setSensorConfigs(next);
    setNotice("");
  };

  const saveConfig = async () => {
    setError(""); setNotice(""); setSavingConfig(true);
    try {
      const sensorsToSave = sensorConfigs.map((sensor) => {
        if (sensor.key !== "mq136" || sensor.rules?.length === 5) return sensor;
        const cutoffs = mqCutoffs.map(Number);
        return {
          ...sensor,
          rules: [
            [0, cutoffs[0], 0, true, true],
            [cutoffs[0], cutoffs[1], 1, false, true],
            [cutoffs[1], cutoffs[2], 2, false, true],
            [cutoffs[2], cutoffs[3], 3, false, true],
            [cutoffs[3], null, 4, false, false],
          ],
        };
      });
      const result = await apiPut(`/devices/${encodeURIComponent(deviceId)}/sensor-config`, { sensors: sensorsToSave });
      setSensorConfigs(result.sensors || []);
      const savedMqRules = result.sensors?.find((sensor) => sensor.key === "mq136")?.rules || [];
      setMqCutoffs(savedMqRules.length === 5 ? savedMqRules.slice(0, 4).map((rule) => String(rule[1] ?? "")) : ["", "", "", ""]);
      setModelStatus(result.model || null);
      setNotice(result.modelRetrained
        ? `Class boundaries saved and the Random Forest was retrained as ${result.model?.modelVersion}.`
        : "Class boundaries saved. No trained model existed yet, so there was nothing to retrain.");
    } catch (cause) { setError(cause.message); }
    finally { setSavingConfig(false); }
  };

  const trainFromLabeledData = async (event) => {
    event.preventDefault();
    if (!trainingFile || !deviceId) return;
    setError(""); setNotice(""); setTrainingModel(true);
    const form = event.currentTarget;
    try {
      const upload = new FormData();
      upload.append("file", trainingFile);
      const result = await apiUpload(`/devices/${encodeURIComponent(deviceId)}/training-data`, upload);
      setModelStatus(result.model || null);
      setTrainingFile(null);
      form.reset();
      const score = result.metrics?.macroF1;
      setNotice(`Random Forest ${result.modelVersion} trained and activated using ${result.trainingSamples} labeled readings${Number.isFinite(score) ? ` · 5-fold macro F1 ${Math.round(score * 100)}%` : ""}.`);
    } catch (cause) { setError(cause.message); }
    finally { setTrainingModel(false); }
  };

  if (!isAdmin) {
    return <div className="admin-page"><div className="settings-alert" role="alert"><ShieldCheck size={18} /> Administrator access is required to manage users and classification settings.</div></div>;
  }

  return (
    <div className="admin-page">
      <div className="page-header admin-page-header">
        <div><span className="admin-eyebrow"><ShieldCheck size={15} /> ADMINISTRATOR CONSOLE</span><h1>Access & data controls</h1><p>Manage viewer and administrator access, and configure sensor class boundaries.</p></div>
        <span className="admin-role-chip">Signed in as {user?.name} · Admin</span>
      </div>

      {error && <div className="settings-alert" role="alert"><AlertTriangle size={17} />{error}</div>}
      {notice && <div className="admin-notice" role="status"><CheckCircle2 size={17} />{notice}</div>}

      <section className="settings-panel admin-panel" aria-labelledby="admin-emails-title">
        <div className="settings-section-heading"><div><h2 id="admin-emails-title"><ShieldCheck size={19} /> Authorized Admin Google emails</h2><p>Only an Admin can add or revoke access. The invited person must sign in with that verified Google account.</p></div></div>
        <form className="admin-email-form" onSubmit={addAdminEmail}>
          <label htmlFor="admin-google-email">Google account email</label>
          <div><input id="admin-google-email" type="email" autoComplete="email" required value={newAdminEmail} onChange={(event) => setNewAdminEmail(event.target.value)} placeholder="name@gmail.com" /><button type="submit" className="admin-small-button" disabled={savingAdminEmail || !newAdminEmail.trim()}><MailPlus size={15} />{savingAdminEmail ? "Adding…" : "Add Admin email"}</button></div>
        </form>
        {loading ? <p className="settings-empty">Loading authorized emails…</p> : adminEmails.length ? <div className="admin-email-list">
          {adminEmails.map((entry) => <div className="admin-email-row" key={entry.email}>
            <div><strong>{entry.email}</strong><span>{entry.source === "bootstrap" ? "Bootstrap Admin · managed in backend/.env" : entry.google_email_verified ? "Google email verified" : entry.account_registered ? "Waiting for verified Google sign-in" : "Invitation pending Google sign-in"}</span></div>
            {entry.source === "bootstrap" ? <span className="admin-role-pill is-admin">Protected</span> : <button type="button" className="admin-revoke-button" disabled={removingAdminEmail === entry.email} onClick={() => removeAdminEmail(entry)} aria-label={`Revoke Admin access for ${entry.email}`}><Trash2 size={15} />{removingAdminEmail === entry.email ? "Removing…" : "Revoke"}</button>}
          </div>)}
        </div> : <p className="settings-empty">No extra Admin emails have been authorized.</p>}
      </section>

      <section className="settings-panel admin-panel" aria-labelledby="users-title">
        <div className="settings-section-heading"><div><h2 id="users-title"><Users size={19} /> User access</h2><p>New registrations are Viewers. Promote only accounts with verified Google email after authorizing the address above.</p></div></div>
        {loading ? <p className="settings-empty">Loading accounts…</p> : users.length ? (
          <div className="settings-table-scroll"><table className="settings-table admin-users-table">
            <thead><tr><th>Name</th><th>Email</th><th>Current role</th><th>Change access</th></tr></thead>
            <tbody>{users.map((target) => (
              <tr key={target.id}>
                <td><strong>{target.name}</strong>{target.id === user?.id && <small>Your account</small>}</td>
                <td>{target.email}</td>
                <td><span className={`admin-role-pill ${target.role === "ADMIN" ? "is-admin" : ""}`}>{target.role === "ADMIN" ? "Admin" : "Viewer"}</span></td>
                <td><div className="admin-role-actions">
                  <select aria-label={`Role for ${target.email}`} value={roleDrafts[target.id] || "VIEWER"} onChange={(event) => setRoleDrafts((prev) => ({ ...prev, [target.id]: event.target.value }))}>
                    <option value="VIEWER">Viewer</option><option value="ADMIN" disabled={!target.google_email_verified}>Admin</option>
                  </select>
                  <button type="button" className="admin-small-button" disabled={savingUser === target.id || roleDrafts[target.id] === target.role} onClick={() => saveRole(target)}>{savingUser === target.id ? "Saving…" : "Save"}</button>
                </div></td>
              </tr>
            ))}</tbody>
          </table></div>
        ) : <p className="settings-empty">No accounts are registered yet.</p>}
      </section>

      <section className="settings-panel admin-panel" aria-labelledby="classes-title">
        <div className="settings-section-heading"><div><h2 id="classes-title"><Waves size={19} /> Sensor class boundaries</h2><p>Set the four numeric cutoffs that divide each sensor into its five named classes. Updates apply to new readings.</p></div>
          {devices.length > 0 && <label className="settings-device-select">Device<select value={deviceId} onChange={(event) => setDeviceId(event.target.value)}>{devices.map((device) => <option key={device.id} value={device.id}>{device.name} ({device.id})</option>)}</select></label>}
        </div>
        {!devices.length && !loading && <p className="settings-empty">Create or connect a device before editing its class boundaries.</p>}
        {configLoading ? <p className="settings-empty">Loading class rules…</p> : sensorConfigs.map((sensor, sensorIndex) => {
          const names = CLASS_NAMES[sensor.key] || [];
          const canEditRanges = sensor.rules?.length === 5;
          const needsMqCalibration = sensor.key === "mq136" && !canEditRanges;
          return <article className="admin-sensor-editor" key={sensor.key}>
            <div className="admin-sensor-editor-heading"><div><h3>{sensor.label}</h3><p>Five classes · {sensor.unit || "unitless"}</p></div><span className={`admin-calibration-pill ${canEditRanges ? "ready" : "pending"}`}>{canEditRanges ? "Ranges configured" : "Calibration required"}</span></div>
            {canEditRanges ? <div className="admin-boundaries-grid">
              {sensor.rules.map((rule, classIndex) => <div className="admin-class-row" key={`${sensor.key}-${classIndex}`}>
                <div className="admin-class-name"><span>Class {classIndex}</span><strong>{names[classIndex]}</strong></div>
                {classIndex < 4 ? <label>Upper cutoff <span className="admin-number-input"><input type="number" step="any" value={rule[1] ?? ""} onChange={(event) => setBoundary(sensorIndex, classIndex, event.target.value)} /><small>{UNIT_SUFFIX[sensor.key]}</small></span></label> : <div className="admin-open-ended">Above previous cutoff</div>}
                {classIndex < 4 ? <label>Boundary belongs to <select value={rule[4] ? "lower" : "upper"} onChange={(event) => setBoundaryOwner(sensorIndex, classIndex, event.target.value)}><option value="lower">This class</option><option value="upper">Next class</option></select></label> : null}
              </div>)}
              </div> : needsMqCalibration ? <>
              <p className="admin-calibration-note">Enter four measured cutoffs after calibrating the MQ-136 module and ADC. These values have no defaults; class boundaries must increase from low to high.</p>
              <div className="admin-boundaries-grid">
                {names.map((name, classIndex) => <div className="admin-class-row" key={`${sensor.key}-${classIndex}`}>
                  <div className="admin-class-name"><span>Class {classIndex}</span><strong>{name}</strong></div>
                  {classIndex < 4 ? <label>Upper cutoff <span className="admin-number-input"><input type="number" min="0" step="any" value={mqCutoffs[classIndex]} onChange={(event) => setMqCutoff(classIndex, event.target.value)} /><small>{UNIT_SUFFIX[sensor.key]}</small></span></label> : <div className="admin-open-ended">Above previous cutoff</div>}
                </div>)}
              </div>
              </> : <p className="admin-calibration-note">This sensor must keep all five named class ranges configured.</p>}
          </article>;
        })}
        {!!sensorConfigs.length && <div className="admin-form-actions"><p>Class names remain the CWPRS labels. Boundary edits affect future classifications; saved historical readings are preserved.</p><button type="button" className="auth-button settings-save-button" disabled={savingConfig || configLoading || !deviceId || (sensorConfigs.some((sensor) => sensor.key === "mq136" && sensor.rules?.length !== 5) && !mqCutoffsValid)} onClick={saveConfig}><Save size={17} />{savingConfig ? "Saving…" : "Save class values"}</button></div>}
      </section>

      <section className="settings-panel admin-panel" aria-labelledby="rf-model-title">
        <div className="settings-section-heading"><div><h2 id="rf-model-title"><Waves size={19} /> Overall Random Forest</h2><p>Train one five-sensor classifier from real labeled readings. Individual sensor classes continue to use the configured class ranges above.</p></div>
          {modelStatus && <span className={`admin-calibration-pill ${modelStatus.modelAvailable ? "ready" : "pending"}`}>{modelStatus.modelAvailable ? `Active · ${modelStatus.modelVersion}` : "Waiting for labeled data"}</span>}
        </div>
        {modelStatus?.modelAvailable ? <div className="admin-ml-summary">
          <div><span>Training readings</span><strong>{modelStatus.trainingSamples}</strong></div>
          <div><span>5-fold balanced accuracy</span><strong>{Number.isFinite(modelStatus.metrics?.balancedAccuracy) ? `${Math.round(modelStatus.metrics.balancedAccuracy * 100)}%` : "—"}</strong></div>
          <div><span>5-fold macro F1</span><strong>{Number.isFinite(modelStatus.metrics?.macroF1) ? `${Math.round(modelStatus.metrics.macroF1 * 100)}%` : "—"}</strong></div>
          <div><span>Version history</span><strong>{modelStatus.versions?.length || 1}</strong></div>
        </div> : <p className="admin-calibration-note">No model is active yet. Upload real readings with verified overall labels; the six synthetic dashboard examples are never used for training.</p>}
        <form className="admin-training-form" onSubmit={trainFromLabeledData}>
          <label htmlFor="ml-training-csv">Labeled training CSV</label>
          <p>Required columns: <code>ph,turbidity,tds,temperature,mq136,overall_class</code>. Label each real reading with its verified overall class: Good, Moderate, Warning, Poor, or Critical_or_Verification_Required. At least 20 real readings per class are required for five-fold evaluation; demo rows are rejected.</p>
          <div className="admin-training-controls">
            <input id="ml-training-csv" type="file" accept=".csv,text/csv" onChange={(event) => setTrainingFile(event.target.files?.[0] || null)} disabled={!deviceId || trainingModel} />
            <button type="submit" className="admin-small-button" disabled={!trainingFile || !deviceId || trainingModel}>{trainingModel ? "Evaluating and training…" : "Train and activate"}</button>
            <a href="/water-quality-training-template.csv" download>Download CSV template</a>
          </div>
        </form>
        {modelStatus?.provisional && <p className="admin-calibration-note">MQ-136 is still uncalibrated. Its raw response is used as a numeric model feature, while its individual class stays “Needs calibration”; overall predictions will be marked provisional.</p>}
        {modelStatus?.versions?.length > 0 && <details className="admin-model-versions"><summary>Recent model versions</summary><div>{modelStatus.versions.map((version) => <article key={version.modelVersion}><strong>{version.modelVersion}{version.active ? " · Active" : ""}</strong><span>{version.trainingSamples} rows · {new Date(version.trainedAt).toLocaleString()}</span><small>Dataset SHA-256: {version.datasetSha256}</small></article>)}</div></details>}
      </section>

      <section className="settings-panel admin-panel" aria-labelledby="camera-classes-title">
        <div className="settings-section-heading"><div><h2 id="camera-classes-title"><Waves size={19} /> Camera classes</h2><p>Admins can reclassify a saved image or remove it from snapshot history on the Camera page.</p></div></div>
        <div className="admin-camera-classes">{CAMERA_CLASSES.map((name, index) => <span key={name}><b>{index + 1}</b>{name}</span>)}</div>
      </section>
    </div>
  );
};

export default Admin;
