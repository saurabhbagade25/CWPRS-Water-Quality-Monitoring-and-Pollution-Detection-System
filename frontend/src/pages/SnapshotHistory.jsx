import { useState } from "react";
import { Camera, ChevronLeft, ChevronRight, Clock3, ExternalLink, MapPin, Pencil, Save, Trash2, X } from "lucide-react";
import { apiDelete, apiPatch } from "../api";
import { useAuth } from "../context/AuthContext";
import { useApi } from "../hooks/useApi";

const PAGE_SIZE = 24;
const dateLabel = (value) => value ? new Date(value).toLocaleString() : "—";
const coordsLabel = (latitude, longitude) =>
  Number.isFinite(latitude) && Number.isFinite(longitude)
    ? `${latitude.toFixed(5)}, ${longitude.toFixed(5)}`
    : "Location not recorded";

const SnapshotHistory = ({ embedded = false }) => {
  const { isAdmin } = useAuth();
  const [selectedDevice, setSelectedDevice] = useState("");
  const [page, setPage] = useState(0);
  const [refreshKey, setRefreshKey] = useState(0);
  const [editing, setEditing] = useState(null);
  const [busyId, setBusyId] = useState(null);
  const [actionError, setActionError] = useState("");
  const [actionNotice, setActionNotice] = useState("");
  const { data: devices, error: devicesError, loading: devicesLoading } = useApi("/devices", 30000);
  const deviceList = Array.isArray(devices) ? devices : [];
  const deviceId = deviceList.some((device) => device.id === selectedDevice)
    ? selectedDevice
    : deviceList[0]?.id || "";
  const path = deviceId
    ? `/devices/${encodeURIComponent(deviceId)}/image-history?limit=${PAGE_SIZE}&offset=${page * PAGE_SIZE}&refresh=${refreshKey}`
    : null;
  const { data, error, loading } = useApi(path, 30000);
  const snapshots = Array.isArray(data?.items) ? data.items : [];
  const total = Number(data?.total || 0);
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  const selectDevice = (value) => {
    setSelectedDevice(value);
    setPage(0);
  };

  const startEdit = (snapshot) => {
    setActionError(""); setActionNotice("");
    setEditing({ id: snapshot.id, capturedAt: snapshot.capturedAt ? new Date(snapshot.capturedAt).toISOString().slice(0, 16) : "", waterClass: snapshot.waterClass ?? "" });
  };

  const saveEdit = async (event) => {
    event.preventDefault();
    if (!editing) return;
    setActionError(""); setActionNotice(""); setBusyId(editing.id);
    try {
      await apiPatch(`/images/${editing.id}`, {
        capturedAt: editing.capturedAt ? new Date(editing.capturedAt).toISOString() : undefined,
        waterClass: editing.waterClass === "" ? null : Number(editing.waterClass),
      });
      setEditing(null); setRefreshKey((key) => key + 1); setActionNotice("Snapshot details saved.");
    } catch (cause) { setActionError(cause.message); }
    finally { setBusyId(null); }
  };

  const deleteSnapshot = async (snapshot) => {
    if (!window.confirm("Delete this snapshot and its saved analysis? This cannot be undone.")) return;
    setActionError(""); setActionNotice(""); setBusyId(snapshot.id);
    try {
      await apiDelete(`/images/${snapshot.id}`);
      setEditing(null); setRefreshKey((key) => key + 1); setActionNotice("Snapshot deleted.");
    } catch (cause) { setActionError(cause.message); }
    finally { setBusyId(null); }
  };

  return (
    <section className={`history-detail-page${embedded ? " history-detail-embedded" : ""}`} aria-labelledby="snapshot-history-title">
      <div className={`page-header history-detail-header${embedded ? " embedded-history-header" : ""}`}>
        <div>
          {embedded ? <h2 id="snapshot-history-title">Snapshot History</h2> : <h1 id="snapshot-history-title">Snapshot History</h1>}
          <p>Browse saved camera images for each water-quality device.</p>
        </div>
        <label className="history-filter-label">
          Device
          <select value={deviceId} onChange={(event) => selectDevice(event.target.value)} disabled={!deviceList.length}>
            {deviceList.map((device) => <option key={device.id} value={device.id}>{device.name} ({device.id})</option>)}
          </select>
        </label>
      </div>

      {devicesLoading && <p className="page-message">Loading devices...</p>}
      {devicesError && <p className="page-message error">{devicesError}</p>}
      {loading && deviceId && <p className="page-message">Loading snapshots...</p>}
      {error && <p className="page-message error">{error}</p>}
      {actionError && <p className="page-message error" role="alert">{actionError}</p>}
      {actionNotice && <p className="admin-notice" role="status">{actionNotice}</p>}
      {!devicesLoading && !devicesError && !deviceList.length && <p className="page-message">No devices are available yet.</p>}
      {deviceId && !loading && !error && total === 0 && <p className="page-message">No snapshots have been saved for this device yet.</p>}

      {!!snapshots.length && (
        <>
          <div className="snapshot-grid">
            {snapshots.map((snapshot) => (
              <article className="snapshot-card" key={snapshot.id}>
                <a className="snapshot-image-link" href={snapshot.imageUrl} target="_blank" rel="noreferrer">
                  {snapshot.imageUrl
                    ? <img className="snapshot-image" src={snapshot.imageUrl} alt={`Water sample snapshot from ${dateLabel(snapshot.capturedAt)}`} loading="lazy" />
                    : <div className="snapshot-placeholder"><Camera size={34} /><span>Image unavailable</span></div>}
                </a>
                <div className="snapshot-card-body">
                  <div className="snapshot-meta-line">
                    <Clock3 size={15} />
                    <time dateTime={snapshot.capturedAt}>{dateLabel(snapshot.capturedAt)}</time>
                  </div>
                  <div className="snapshot-meta-line">
                    <MapPin size={15} />
                    <span>{coordsLabel(snapshot.latitude, snapshot.longitude)}</span>
                  </div>
                  <div className="snapshot-card-footer">
                    <span className="snapshot-status">{snapshot.processingStatus || "Saved"}</span>
                    {snapshot.isDemo && <span className="demo-tag">Demo</span>}
                    {snapshot.waterClassLabel && <span className="snapshot-status">{snapshot.waterClassLabel}</span>}
                    {snapshot.imageUrl && <a href={snapshot.imageUrl} target="_blank" rel="noreferrer" aria-label="Open snapshot image"><ExternalLink size={16} /></a>}
                  </div>
                  {isAdmin && <div className="snapshot-admin-actions">
                    {editing?.id === snapshot.id ? <form className="snapshot-edit-form" onSubmit={saveEdit}>
                      <label>Captured at<input type="datetime-local" value={editing.capturedAt} onChange={(event) => setEditing((prev) => ({ ...prev, capturedAt: event.target.value }))} required /></label>
                      <label>Camera class<select value={editing.waterClass} onChange={(event) => setEditing((prev) => ({ ...prev, waterClass: event.target.value }))}><option value="">Unclassified</option><option value="1">1 · Normal_Water</option><option value="2">2 · Discolored_or_Muddy_Water</option><option value="3">3 · Algal_Growth</option><option value="4">4 · Floating_Waste</option><option value="5">5 · Surface_Contamination</option></select></label>
                      <div><button type="submit" disabled={busyId === snapshot.id}><Save size={15} />Save</button><button type="button" onClick={() => setEditing(null)}><X size={15} />Cancel</button></div>
                    </form> : <>
                      <button type="button" onClick={() => startEdit(snapshot)}><Pencil size={15} /> Edit details / class</button>
                      <button type="button" className="snapshot-delete-button" disabled={busyId === snapshot.id} onClick={() => deleteSnapshot(snapshot)}><Trash2 size={15} /> Delete</button>
                    </>}
                  </div>}
                </div>
              </article>
            ))}
          </div>

          <div className="history-pagination">
            <span>Showing {page * PAGE_SIZE + 1}–{Math.min((page + 1) * PAGE_SIZE, total)} of {total} snapshots</span>
            <div>
              <button type="button" onClick={() => setPage((value) => Math.max(0, value - 1))} disabled={page === 0 || loading}>
                <ChevronLeft size={17} /> Previous
              </button>
              <span>Page {page + 1} of {pages}</span>
              <button type="button" onClick={() => setPage((value) => Math.min(pages - 1, value + 1))} disabled={page + 1 >= pages || loading}>
                Next <ChevronRight size={17} />
              </button>
            </div>
          </div>
        </>
      )}
    </section>
  );
};

export default SnapshotHistory;
