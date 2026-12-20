import { useEffect, useState } from "react";
import { ExternalLink, MapPin, ChevronLeft, ChevronRight, Clock3 } from "lucide-react";
import { useApi } from "../hooks/useApi";

const PAGE_SIZE = 50;
const EMPTY_POINTS = [];
const ranges = [
  { label: "All history", hours: "all" },
  { label: "Last 24 hours", hours: 24 },
  { label: "Last 7 days", hours: 24 * 7 },
  { label: "Last 30 days", hours: 24 * 30 },
  { label: "Last year", hours: 24 * 365 },
];
const dateLabel = (value) => value ? new Date(value).toLocaleString() : "—";
const numberLabel = (value) => Number.isFinite(value) ? value.toFixed(5) : "—";

const LocationHistory = ({ embedded = false, onMapPointsChange }) => {
  const [selectedDevice, setSelectedDevice] = useState("");
  const [range, setRange] = useState("all");
  const [rangeStart, setRangeStart] = useState(() =>
    new Date(Date.now() - 24 * 7 * 60 * 60 * 1000).toISOString(),
  );
  const [page, setPage] = useState(0);
  const { data: devices, error: devicesError, loading: devicesLoading } = useApi("/devices", 30000);
  const deviceList = Array.isArray(devices) ? devices : [];
  const deviceId = deviceList.some((device) => device.id === selectedDevice)
    ? selectedDevice
    : deviceList[0]?.id || "";
  const path = deviceId
    ? `/devices/${encodeURIComponent(deviceId)}/location-history?${range === "all" ? "all=true" : `hours=${range}`}&limit=${PAGE_SIZE}&offset=${page * PAGE_SIZE}`
    : null;
  const { data, error, loading } = useApi(path, 30000);
  const routePath = deviceId
    ? `/devices/${encodeURIComponent(deviceId)}/route${range === "all" ? "" : `?start=${encodeURIComponent(rangeStart)}`}`
    : null;
  const { data: routeData, error: routeError } = useApi(routePath, 30000);
  const points = Array.isArray(data) ? data : EMPTY_POINTS;
  const routePoints = Array.isArray(routeData?.points) ? routeData.points : EMPTY_POINTS;
  const hasNextPage = points.length === PAGE_SIZE;

  useEffect(() => {
    onMapPointsChange?.({
      deviceId,
      points: routePoints,
      latestLocation: routePoints[routePoints.length - 1] || null,
    });
  }, [routeData, onMapPointsChange]);

  const selectDevice = (value) => {
    setSelectedDevice(value);
    setPage(0);
  };

  const selectRange = (value) => {
    setRange(value);
    if (value !== "all") {
      setRangeStart(new Date(Date.now() - Number(value) * 60 * 60 * 1000).toISOString());
    }
    setPage(0);
  };

  return (
    <section className={`history-detail-page${embedded ? " history-detail-embedded" : ""}`} aria-labelledby="location-history-title">
      <div className={`page-header history-detail-header${embedded ? " embedded-history-header" : ""}`}>
        <div>
          {embedded ? <h2 id="location-history-title">Location History</h2> : <h1 id="location-history-title">Location History</h1>}
          <p>Review recorded GPS positions and open any point in Google Maps.</p>
        </div>
        <div className="history-filters">
          <label className="history-filter-label">
            Device
            <select value={deviceId} onChange={(event) => selectDevice(event.target.value)} disabled={!deviceList.length}>
              {deviceList.map((device) => <option key={device.id} value={device.id}>{device.name} ({device.id})</option>)}
            </select>
          </label>
          <label className="history-filter-label">
            Range
            <select value={range} onChange={(event) => selectRange(event.target.value)}>
              {ranges.map((range) => <option key={range.hours} value={range.hours}>{range.label}</option>)}
            </select>
          </label>
        </div>
      </div>

      {devicesLoading && <p className="page-message">Loading devices...</p>}
      {devicesError && <p className="page-message error">{devicesError}</p>}
      {loading && deviceId && <p className="page-message">Loading location history...</p>}
      {error && <p className="page-message error">{error}</p>}
      {routeError && <p className="page-message error">Could not load map history: {routeError}</p>}
      {!devicesLoading && !devicesError && !deviceList.length && <p className="page-message">No devices are available yet.</p>}
      {deviceId && !loading && !error && !points.length && <p className="page-message">No location points were recorded in this range.</p>}

      {!!points.length && (
        <>
          <section className="location-history-summary">
            <div className="location-summary-icon"><MapPin size={21} /></div>
            <div>
              <strong>{points.length} location points on this page</strong>
              <span>{ranges.find((item) => String(item.hours) === range)?.label} · newest points first</span>
            </div>
            <span className="location-latest-time"><Clock3 size={15} /> Latest: {dateLabel(points[0]?.timestamp)}</span>
          </section>

          <div className="history-table-wrap">
            <table className="location-history-table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>Recorded at</th>
                  <th>Latitude</th>
                  <th>Longitude</th>
                  <th>Speed</th>
                  <th>Altitude</th>
                  <th>Source</th>
                  <th>Map</th>
                </tr>
              </thead>
              <tbody>
                {points.map((point, index) => {
                  const query = `${point.latitude},${point.longitude}`;
                  const mapUrl = Number.isFinite(point.latitude) && Number.isFinite(point.longitude)
                    ? `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(query)}`
                    : null;
                  return (
                    <tr key={`${point.timestamp}-${point.latitude}-${point.longitude}`}>
                      <td>{page * PAGE_SIZE + index + 1}</td>
                      <td>{dateLabel(point.timestamp)}</td>
                      <td>{numberLabel(point.latitude)}</td>
                      <td>{numberLabel(point.longitude)}</td>
                      <td>{Number.isFinite(point.speed) ? point.speed : "—"}</td>
                      <td>{Number.isFinite(point.altitude) ? point.altitude : "—"}</td>
                      <td>{point.isDemo ? <span className="demo-tag">Demo</span> : "Device"}</td>
                      <td>{mapUrl ? <a href={mapUrl} target="_blank" rel="noreferrer" aria-label={`Open ${query} in Google Maps`}><ExternalLink size={17} /><span>Open map</span></a> : "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="history-pagination">
            <span>Page {page + 1}{hasNextPage ? " · more points available" : " · end of history"}</span>
            <div>
              <button type="button" onClick={() => setPage((value) => Math.max(0, value - 1))} disabled={page === 0 || loading}>
                <ChevronLeft size={17} /> Previous
              </button>
              <button type="button" onClick={() => setPage((value) => value + 1)} disabled={!hasNextPage || loading}>
                Next <ChevronRight size={17} />
              </button>
            </div>
          </div>
        </>
      )}
    </section>
  );
};

export default LocationHistory;
