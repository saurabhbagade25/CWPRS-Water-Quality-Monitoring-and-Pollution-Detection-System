import { useState } from "react";
import { Clock3, ExternalLink, MapPin, Navigation, Droplets } from "lucide-react";
import { useApi } from "../hooks/useApi";
import GoogleHistoricalMap from "../components/GoogleHistoricalMap";
import LocationHistory from "./LocationHistory";

const googleMapsApiKey = import.meta.env.VITE_GOOGLE_MAPS_API_KEY?.trim() || "";
const googleMapId = import.meta.env.VITE_GOOGLE_MAP_ID?.trim() || "DEMO_MAP_ID";
const fmt = (value) => (typeof value === "number" ? value.toFixed(5) : "—");
const fmtTimestamp = (value) => {
  if (!value) return "Time unavailable";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Time unavailable" : date.toLocaleString();
};

const createDemoTrail = (location) => {
  const path = [
    [-0.0032, -0.0011],
    [-0.0028, -0.0005],
    [-0.0022, 0.0001],
    [-0.0015, 0.0003],
    [-0.0008, 0.0001],
    [-0.0005, 0.0008],
    [-0.0001, 0.0015],
    [0.0007, 0.0018],
    [0.0013, 0.0013],
    [0.0016, 0.0006],
    [0.0011, -0.0001],
    [0.0004, -0.0005],
    [0, 0],
  ];
  const endTime = Date.parse(location.timestamp);
  const timestamp = Number.isFinite(endTime) ? endTime : Date.now();

  return path.map(([latitudeOffset, longitudeOffset], index) => ({
    latitude: location.latitude + latitudeOffset,
    longitude: location.longitude + longitudeOffset,
    timestamp: new Date(timestamp - (path.length - index - 1) * 5 * 60 * 1000).toISOString(),
    isDemo: true,
  }));
};

const Map = () => {
  const [history, setHistory] = useState({ deviceId: null, points: [], latestLocation: null });
  const { data: location, error, loading } = useApi("/location/latest", 15000);
  const selectedLocation = history.latestLocation || location;
  const hasCoordinates =
    Number.isFinite(selectedLocation?.latitude) &&
    selectedLocation.latitude >= -90 && selectedLocation.latitude <= 90 &&
    Number.isFinite(selectedLocation?.longitude) && selectedLocation.longitude >= -180 && selectedLocation.longitude <= 180;
  const coordinates = hasCoordinates ? `${selectedLocation.latitude},${selectedLocation.longitude}` : null;
  const mapUrl = coordinates
    ? `https://maps.google.com/maps?ll=${encodeURIComponent(coordinates)}&q=${encodeURIComponent(coordinates)}&z=16&output=embed`
    : null;
  const directionsUrl = coordinates ? `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(coordinates)}` : null;
  const hasMovingHistory = new Set(
    history.points.map((point) => `${point.latitude},${point.longitude}`),
  ).size > 1;
  const isDemoLocation = Boolean(selectedLocation?.isDemo || selectedLocation?.is_demo || location?.is_demo);
  const mapPoints = isDemoLocation && hasCoordinates && !hasMovingHistory
    ? createDemoTrail(selectedLocation)
    : history.points;
  const mapDescription = mapPoints.length && mapPoints.every((point) => point.isDemo || point.is_demo)
    ? "Simulated GPS trail for demonstration"
    : `${mapPoints.length.toLocaleString()} recorded GPS positions`;
  const firstMapPoint = mapPoints[0];
  const lastMapPoint = mapPoints[mapPoints.length - 1];
  const routeDirectionsUrl = firstMapPoint && lastMapPoint && !mapPoints.every((point) => point.isDemo || point.is_demo)
    ? `https://www.google.com/maps/dir/?api=1&origin=${encodeURIComponent(`${firstMapPoint.latitude},${firstMapPoint.longitude}`)}&destination=${encodeURIComponent(`${lastMapPoint.latitude},${lastMapPoint.longitude}`)}&travelmode=walking`
    : null;
  const routeDistanceKm = mapPoints.slice(1).reduce((total, point, index) => {
    const previous = mapPoints[index];
    const radians = (degrees) => (degrees * Math.PI) / 180;
    const latDelta = radians(point.latitude - previous.latitude);
    const lngDelta = radians(point.longitude - previous.longitude);
    const a = Math.sin(latDelta / 2) ** 2 +
      Math.cos(radians(previous.latitude)) * Math.cos(radians(point.latitude)) * Math.sin(lngDelta / 2) ** 2;
    return total + 6371 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  }, 0);
  const routeDurationMinutes = firstMapPoint && lastMapPoint
    ? Math.max(0, Math.round((new Date(lastMapPoint.timestamp) - new Date(firstMapPoint.timestamp)) / 60000))
    : 0;

  return (
    <div className="map-page">
      <div className="page-header">
        <div>
          <h1>Water Collection Map</h1>
          <p>Latest sample and recorded GPS positions on one Google map</p>
        </div>
      </div>

      {isDemoLocation && (
        <div className="demo-notice" role="status">
          This latest location is part of the synthetic dashboard preview, not a live device position.
        </div>
      )}
      {error && !history.latestLocation && <p className="page-message error" role="alert">{error}</p>}

      <section className="map-current-section" aria-label="Latest and historical sample locations">
        {loading && !selectedLocation && <p className="page-message">Loading latest sample location...</p>}
        {googleMapsApiKey ? (
          <GoogleHistoricalMap
            apiKey={googleMapsApiKey}
            mapId={googleMapId}
            points={mapPoints}
            latestLocation={hasCoordinates ? selectedLocation : null}
            description={mapDescription}
            fallbackUrl={mapUrl}
          />
        ) : mapUrl ? (
          <div className="google-history-map-card google-map-fallback-card">
            <div className="google-history-map-heading">
              <div className="google-map-heading-title">
                <span className="google-map-heading-icon"><MapPin size={19} /></span>
                <div><h2>Device Location History</h2><p>{mapDescription}</p></div>
              </div>
            </div>
            <div className="google-history-map-stage">
              <iframe className="google-map" title="Google Map showing the latest water sample location" src={mapUrl} loading="lazy" allowFullScreen referrerPolicy="no-referrer-when-downgrade" />
              {firstMapPoint && (
                <aside className={`map-route-summary${mapPoints.every((point) => point.isDemo || point.is_demo) ? " is-demo" : ""}`} aria-label="GPS history summary">
                  <div className="map-route-summary-title"><Navigation size={17} /><strong>{mapPoints.every((point) => point.isDemo || point.is_demo) ? "Simulated demo trail" : "Device location history"}</strong></div>
                  <div className="map-route-endpoint"><span className="map-route-dot start" /><span><small>START</small><strong>{fmt(firstMapPoint.latitude)}, {fmt(firstMapPoint.longitude)}</strong></span></div>
                  <div className="map-route-endpoint"><span className="map-route-dot end" /><span><small>LATEST POSITION</small><strong>{fmt(lastMapPoint.latitude)}, {fmt(lastMapPoint.longitude)}</strong></span></div>
                  <div className="map-route-stats"><span>{mapPoints.length.toLocaleString()} positions</span><span>{routeDistanceKm.toFixed(2)} km GPS track</span>{routeDurationMinutes > 0 && <span>{Math.floor(routeDurationMinutes / 60) ? `${Math.floor(routeDurationMinutes / 60)} hr ` : ""}{routeDurationMinutes % 60} min</span>}</div>
                  {routeDirectionsUrl && <a href={routeDirectionsUrl} target="_blank" rel="noreferrer"><ExternalLink size={14} /> Route from start to latest</a>}
                </aside>
              )}
            </div>
            <p className="google-history-map-message" role="status">
              {mapPoints.length > 1
                ? <>The map centers on the latest position. Add a restricted Google Maps JavaScript API key in <code>frontend/.env</code> to draw the recorded blue track and timestamped markers on this map.</>
                : "This Google map shows the latest recorded sample position."}
            </p>
          </div>
        ) : (
          <div className="map-placeholder" role="status">
            <h2>{loading ? "Loading sample location…" : "No sample coordinates available"}</h2>
            <p>{loading ? "Fetching GPS readings for the selected device." : "A Google map appears when GPS coordinates are available."}</p>
          </div>
        )}

        <div className="location-info map-current-info">
          <div>
            <MapPin size={18} />
            <span>Latitude: <strong>{fmt(selectedLocation?.latitude)}</strong></span>
          </div>
          <div>
            <Navigation size={18} />
            <span>Longitude: <strong>{fmt(selectedLocation?.longitude)}</strong></span>
          </div>
          <div>
            <Droplets size={18} />
            <span>Sample: <strong>{selectedLocation?.label || "Latest Reading"}</strong></span>
          </div>
          <div>
            <Clock3 size={18} />
            <span>Recorded: <strong>{fmtTimestamp(selectedLocation?.timestamp)}</strong></span>
          </div>
          {directionsUrl && (
            <a href={directionsUrl} target="_blank" rel="noreferrer">
              <ExternalLink size={18} />
              <span>Open latest in Google Maps</span>
            </a>
          )}
        </div>
      </section>

      <LocationHistory embedded onMapPointsChange={setHistory} />
    </div>
  );
};

export default Map;
