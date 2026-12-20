import { useMemo, useState } from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Activity, CalendarClock, Pencil, Save, Trash2, X, ChevronLeft, ChevronRight } from "lucide-react";
import { useApi } from "../hooks/useApi";
import { apiDelete, apiPatch } from "../api";
import { useAuth } from "../context/AuthContext";

const ADMIN_PAGE_SIZE = 50;

const sensors = [
  { key: "ph", name: "pH", unit: "pH", color: "#35c49b" },
  { key: "turbidity", name: "Turbidity", unit: "NTU", color: "#edbd55" },
  { key: "tds", name: "TDS", unit: "mg/L", color: "#5ea9ee" },
  { key: "temperature", name: "Temperature", unit: "°C", color: "#fb7d79" },
  { key: "mq136", name: "MQ-136 Gas", unit: "Response", color: "#b78ae2" },
];

const ranges = [
  { hours: 24, label: "24 hours" },
  { hours: 24 * 7, label: "7 days" },
  { hours: 24 * 30, label: "30 days" },
];

const formatTime = (timestamp) => {
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) return "Unknown time";
  return date.toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
};

const History = () => {
  const { isAdmin } = useAuth();
  const [hours, setHours] = useState(24 * 30);
  const [refreshKey, setRefreshKey] = useState(0);
  const [adminPage, setAdminPage] = useState(0);
  const [editing, setEditing] = useState(null);
  const [busyId, setBusyId] = useState(null);
  const [actionError, setActionError] = useState("");
  const [actionNotice, setActionNotice] = useState("");
  const { data, error, loading } = useApi(`/history?hours=${hours}&limit=5000&refresh=${refreshKey}`, 30000);
  const historyData = useMemo(() => (Array.isArray(data) ? data : []).map((point) => ({
    ...point,
    time: formatTime(point.timestamp || point.time),
    ph: Number(point.ph),
    turbidity: Number(point.turbidity),
    tds: Number(point.tds),
    temperature: Number(point.temperature),
    mq136: Number(point.mq136),
  })), [data]);
  const adminRows = useMemo(() => historyData.slice().reverse(), [historyData]);
  const adminPages = Math.max(1, Math.ceil(adminRows.length / ADMIN_PAGE_SIZE));
  const visibleAdminRows = adminRows.slice(adminPage * ADMIN_PAGE_SIZE, (adminPage + 1) * ADMIN_PAGE_SIZE);

  const beginEdit = (reading) => {
    setActionError(""); setActionNotice("");
    setEditing({ ...reading, timestamp: new Date(reading.timestamp).toISOString().slice(0, 16) });
  };

  const saveReading = async (event) => {
    event.preventDefault();
    if (!editing) return;
    setActionError(""); setActionNotice(""); setBusyId(editing.id);
    try {
      await apiPatch(`/readings/${editing.id}`, {
        ph: Number(editing.ph), turbidity: Number(editing.turbidity), tds: Number(editing.tds),
        temperature: Number(editing.temperature), mq136: Number(editing.mq136),
        latitude: editing.latitude === "" || editing.latitude == null ? null : Number(editing.latitude),
        longitude: editing.longitude === "" || editing.longitude == null ? null : Number(editing.longitude),
        timestamp: new Date(editing.timestamp).toISOString(),
      });
      setEditing(null); setRefreshKey((key) => key + 1); setActionNotice("Reading updated. Its recorded class values were refreshed.");
    } catch (cause) { setActionError(cause.message); }
    finally { setBusyId(null); }
  };

  const removeReading = async (reading) => {
    if (!window.confirm(`Delete reading #${reading.id} from ${formatTime(reading.timestamp)}? This cannot be undone.`)) return;
    setActionError(""); setActionNotice(""); setBusyId(reading.id);
    try {
      await apiDelete(`/readings/${reading.id}`);
      setEditing(null); setRefreshKey((key) => key + 1); setActionNotice("Reading deleted.");
    } catch (cause) { setActionError(cause.message); }
    finally { setBusyId(null); }
  };

  return (
    <div className="history-page">
      <div className="history-hero">
        <div>
          <span className="history-eyebrow"><Activity size={15} /> READING TRENDS</span>
          <h1>Water Quality History</h1>
          <p>Track each sensor over time and compare changes across readings.</p>
        </div>
        <label className="history-range">
          <CalendarClock size={17} />
          <span>Time range</span>
          <select value={hours} onChange={(event) => setHours(Number(event.target.value))}>
            {ranges.map((range) => <option key={range.hours} value={range.hours}>{range.label}</option>)}
          </select>
        </label>
      </div>

      {loading && <p className="page-message">Loading sensor history…</p>}
      {error && <p className="page-message error">{error}</p>}
      {actionError && <p className="page-message error" role="alert">{actionError}</p>}
      {actionNotice && <p className="admin-notice" role="status">{actionNotice}</p>}

      {!loading && !error && historyData.length === 0 && (
        <div className="history-empty" role="status">
          <Activity size={26} />
          <h2>No readings in this time range</h2>
          <p>Try a longer range or connect a device that has stored sensor readings.</p>
        </div>
      )}

      {isAdmin && !loading && !error && historyData.length > 0 && <section className="history-card admin-reading-panel" aria-labelledby="admin-readings-title">
        <div className="history-card-header"><div><span className="history-eyebrow">ADMIN CONTROLS</span><h2 id="admin-readings-title">Manage readings</h2><p>Only admins can edit or delete stored readings. Editing refreshes their sensor class mappings.</p></div></div>
        {editing && <form className="admin-reading-form" onSubmit={saveReading}>
          <div className="admin-reading-form-heading"><strong>Edit reading #{editing.id}</strong><button type="button" onClick={() => setEditing(null)} aria-label="Cancel edit"><X size={17} /></button></div>
          <div className="admin-reading-fields">
            <label>Recorded at<input type="datetime-local" required value={editing.timestamp} onChange={(event) => setEditing((prev) => ({ ...prev, timestamp: event.target.value }))} /></label>
            {sensors.map((sensor) => <label key={sensor.key}>{sensor.name} ({sensor.unit})<input type="number" step="any" required value={editing[sensor.key] ?? ""} onChange={(event) => setEditing((prev) => ({ ...prev, [sensor.key]: event.target.value }))} /></label>)}
            <label>Latitude<input type="number" step="any" value={editing.latitude ?? ""} onChange={(event) => setEditing((prev) => ({ ...prev, latitude: event.target.value }))} /></label>
            <label>Longitude<input type="number" step="any" value={editing.longitude ?? ""} onChange={(event) => setEditing((prev) => ({ ...prev, longitude: event.target.value }))} /></label>
          </div>
          <div className="admin-form-actions"><span>Reading ID and device are fixed.</span><button type="submit" className="admin-small-button" disabled={busyId === editing.id}><Save size={15} />{busyId === editing.id ? "Saving…" : "Save changes"}</button></div>
        </form>}
        <div className="settings-table-scroll admin-readings-scroll"><table className="settings-table admin-readings-table">
          <thead><tr><th>ID · Time</th><th>Device</th><th>pH</th><th>Turbidity</th><th>TDS</th><th>Temp</th><th>MQ-136</th><th>Actions</th></tr></thead>
          <tbody>{visibleAdminRows.map((reading) => <tr key={reading.id}>
            <td><strong>#{reading.id}</strong><small>{formatTime(reading.timestamp)}</small></td><td>{reading.device_id}</td>
            {sensors.map((sensor) => <td key={sensor.key}>{reading[sensor.key]}</td>)}
            <td><div className="admin-row-actions"><button type="button" onClick={() => beginEdit(reading)} aria-label={`Edit reading ${reading.id}`}><Pencil size={15} /></button><button type="button" className="snapshot-delete-button" disabled={busyId === reading.id} onClick={() => removeReading(reading)} aria-label={`Delete reading ${reading.id}`}><Trash2 size={15} /></button></div></td>
          </tr>)}</tbody>
        </table></div>
        <div className="history-pagination"><span>Showing {adminPage * ADMIN_PAGE_SIZE + 1}–{Math.min((adminPage + 1) * ADMIN_PAGE_SIZE, adminRows.length)} of {adminRows.length} readings in this time range</span><div>
          <button type="button" disabled={adminPage === 0} onClick={() => setAdminPage((page) => Math.max(0, page - 1))}><ChevronLeft size={16} />Previous</button><span>Page {adminPage + 1} of {adminPages}</span><button type="button" disabled={adminPage + 1 >= adminPages} onClick={() => setAdminPage((page) => Math.min(adminPages - 1, page + 1))}>Next<ChevronRight size={16} /></button>
        </div></div>
      </section>}

      {!loading && !error && historyData.length > 0 && (
        <>
          <section className="history-card combined-chart">
            <div className="history-card-header">
              <div>
                <span className="history-eyebrow">OVERVIEW</span>
                <h2>All Sensor Readings</h2>
                <p>{historyData.length} readings · {ranges.find((range) => range.hours === hours)?.label}</p>
              </div>
            </div>
            <div className="chart-wrapper history-chart-large">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={historyData} margin={{ top: 10, right: 16, bottom: 4, left: 0 }}>
                  <CartesianGrid stroke="#294139" strokeDasharray="4 5" vertical={false} />
                  <XAxis dataKey="time" minTickGap={36} tick={{ fill: "#8ca49b", fontSize: 11 }} axisLine={false} tickLine={false} />
                  <YAxis tick={{ fill: "#8ca49b", fontSize: 11 }} axisLine={false} tickLine={false} width={38} />
                  <Tooltip contentStyle={{ background: "#10221c", border: "1px solid #315447", borderRadius: 10, color: "#e9f4ef" }} />
                  <Legend />
                  {sensors.map((sensor) => (
                    <Line key={sensor.key} type="monotone" dataKey={sensor.key} name={sensor.name} stroke={sensor.color} strokeWidth={2} dot={false} activeDot={{ r: 4 }} connectNulls />
                  ))}
                </LineChart>
              </ResponsiveContainer>
            </div>
            <p className="history-chart-note">Sensor units and scales differ. Use the individual charts below to compare each parameter clearly.</p>
          </section>

          <div className="individual-charts">
            {sensors.map((sensor) => (
              <section className="history-card sensor-history-card" key={sensor.key}>
                <div className="history-card-header">
                  <div>
                    <h2>{sensor.name}</h2>
                    <p>{sensor.unit} · {historyData.length} readings</p>
                  </div>
                  <span className="history-current-value" style={{ color: sensor.color }}>
                    {historyData.at(-1)?.[sensor.key]} <small>{sensor.unit}</small>
                  </span>
                </div>
                <div className="chart-wrapper history-chart-small">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={historyData} margin={{ top: 8, right: 8, bottom: 4, left: -16 }}>
                      <CartesianGrid stroke="#294139" strokeDasharray="4 5" vertical={false} />
                      <XAxis dataKey="time" minTickGap={40} tick={{ fill: "#8ca49b", fontSize: 10 }} axisLine={false} tickLine={false} />
                      <YAxis tick={{ fill: "#8ca49b", fontSize: 10 }} axisLine={false} tickLine={false} width={42} domain={["auto", "auto"]} />
                      <Tooltip contentStyle={{ background: "#10221c", border: "1px solid #315447", borderRadius: 10, color: "#e9f4ef" }} />
                      <Line type="monotone" dataKey={sensor.key} name={sensor.name} unit={` ${sensor.unit}`} stroke={sensor.color} strokeWidth={2.5} dot={historyData.length < 20 ? { r: 3, fill: sensor.color } : false} activeDot={{ r: 5 }} connectNulls />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </section>
            ))}
          </div>
        </>
      )}
    </div>
  );
};

export default History;
