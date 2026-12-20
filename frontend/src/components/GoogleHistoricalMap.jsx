import { useEffect, useMemo, useRef, useState } from "react";
import { Clock3, ExternalLink, MapPin, Route } from "lucide-react";

let mapsApiPromise;

const loadGoogleMapsApi = (apiKey) => {
  if (window.google?.maps?.importLibrary) return Promise.resolve(window.google.maps);
  if (mapsApiPromise) return mapsApiPromise;

  mapsApiPromise = new Promise((resolve, reject) => {
    let script = document.getElementById("cwprs-google-maps-api");
    const onLoad = () => {
      if (window.google?.maps?.importLibrary) resolve(window.google.maps);
      else reject(new Error("Google Maps loaded without its JavaScript API."));
    };
    const onError = () => reject(new Error("Google Maps could not be loaded. Check the API key and network connection."));

    if (!script) {
      script = document.createElement("script");
      script.id = "cwprs-google-maps-api";
      script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(apiKey)}&v=weekly&loading=async`;
      script.async = true;
      script.dataset.cwprsMapsKey = apiKey;
      document.head.appendChild(script);
    } else if (script.dataset.cwprsMapsKey && script.dataset.cwprsMapsKey !== apiKey) {
      reject(new Error("The page already loaded Google Maps with a different API key. Reload after updating the key."));
      return;
    }

    if (window.google?.maps?.importLibrary) {
      resolve(window.google.maps);
      return;
    }
    script.addEventListener("load", onLoad, { once: true });
    script.addEventListener("error", onError, { once: true });
  }).catch((error) => {
    mapsApiPromise = null;
    throw error;
  });

  return mapsApiPromise;
};

const isValidPoint = (point) =>
  Number.isFinite(point?.latitude) &&
  point.latitude >= -90 && point.latitude <= 90 &&
  Number.isFinite(point?.longitude) &&
  point.longitude >= -180 && point.longitude <= 180;

const timeLabel = (value) => {
  if (!value) return "Time unavailable";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Time unavailable" : date.toLocaleString();
};

const createInfoContent = (title, timestamp) => {
  const wrapper = document.createElement("div");
  wrapper.className = "location-map-popup";
  const heading = document.createElement("strong");
  heading.textContent = title;
  const time = document.createElement("time");
  time.textContent = timeLabel(timestamp);
  wrapper.append(heading, time);
  return wrapper;
};

const distanceKm = (points) =>
  points.slice(1).reduce((total, point, index) => {
    const previous = points[index];
    const radians = (degrees) => (degrees * Math.PI) / 180;
    const latitudeDelta = radians(point.latitude - previous.latitude);
    const longitudeDelta = radians(point.longitude - previous.longitude);
    const a =
      Math.sin(latitudeDelta / 2) ** 2 +
      Math.cos(radians(previous.latitude)) *
        Math.cos(radians(point.latitude)) *
        Math.sin(longitudeDelta / 2) ** 2;
    return total + 6371 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  }, 0);

const durationLabel = (start, end) => {
  const milliseconds = new Date(end).getTime() - new Date(start).getTime();
  if (!Number.isFinite(milliseconds) || milliseconds <= 0) return "";
  const minutes = Math.round(milliseconds / 60000);
  const hours = Math.floor(minutes / 60);
  const remainingMinutes = minutes % 60;
  if (hours && remainingMinutes) return `${hours} hr ${remainingMinutes} min`;
  if (hours) return `${hours} hr`;
  return `${remainingMinutes} min`;
};

const GoogleHistoricalMap = ({ apiKey, mapId = "DEMO_MAP_ID", points = [], latestLocation = null, description, fallbackUrl = null }) => {
  const elementRef = useRef(null);
  const mapRef = useRef(null);
  const infoWindowRef = useRef(null);
  const markersRef = useRef([]);
  const polylineRef = useRef(null);
  const [mapReady, setMapReady] = useState(false);
  const [error, setError] = useState("");

  const validPoints = useMemo(
    () => (Array.isArray(points) ? points : [])
      .filter(isValidPoint)
      .sort((a, b) => new Date(a.timestamp) - new Date(b.timestamp)),
    [points],
  );
  const isDemoTrail = validPoints.length > 0 &&
    validPoints.every((point) => point.isDemo || point.is_demo);
  const hasLatest = isValidPoint(latestLocation);
  const latestPosition = hasLatest
    ? { lat: latestLocation.latitude, lng: latestLocation.longitude }
    : null;
  const routePoints = validPoints.length
    ? validPoints
    : hasLatest
      ? [{ ...latestLocation, latitude: latestLocation.latitude, longitude: latestLocation.longitude }]
      : [];
  const firstPoint = routePoints[0];
  const lastPoint = routePoints[routePoints.length - 1];
  const trailDistance = distanceKm(routePoints);
  const trailDuration = durationLabel(firstPoint?.timestamp, lastPoint?.timestamp);
  const directionsUrl = firstPoint && lastPoint && !isDemoTrail
    ? `https://www.google.com/maps/dir/?api=1&origin=${encodeURIComponent(`${firstPoint.latitude},${firstPoint.longitude}`)}&destination=${encodeURIComponent(`${lastPoint.latitude},${lastPoint.longitude}`)}&travelmode=walking`
    : null;
  const mapSignature = `${validPoints.map((point) => `${point.timestamp}:${point.latitude}:${point.longitude}`).join("|")};${latestPosition ? `${latestPosition.lat}:${latestPosition.lng}:${latestLocation.timestamp || ""}` : ""}`;

  useEffect(() => {
    let active = true;
    setMapReady(false);
    setError("");

    loadGoogleMapsApi(apiKey)
      .then(async (googleMaps) => {
        const [{ Map: GoogleMap, InfoWindow }, { AdvancedMarkerElement, PinElement }] = await Promise.all([
          googleMaps.importLibrary("maps"),
          googleMaps.importLibrary("marker"),
        ]);
        if (!active || !elementRef.current) return;

        mapRef.current = new GoogleMap(elementRef.current, {
          center: latestPosition || { lat: 20, lng: 0 },
          zoom: latestPosition ? 14 : 2,
          mapId,
          mapTypeControl: true,
          streetViewControl: false,
          fullscreenControl: true,
        });
        mapRef.current.__cwprsMarkerLibrary = { AdvancedMarkerElement, PinElement };
        infoWindowRef.current = new InfoWindow();
        setMapReady(true);
      })
      .catch((loadError) => {
        if (active) setError(loadError.message || "Google Maps failed to initialize.");
      });

    return () => {
      active = false;
      infoWindowRef.current?.close();
      markersRef.current.forEach((marker) => { marker.map = null; });
      markersRef.current = [];
      polylineRef.current?.setMap(null);
      polylineRef.current = null;
      mapRef.current = null;
    };
  }, [apiKey, mapId]);

  useEffect(() => {
    const map = mapRef.current;
    const googleMaps = window.google?.maps;
    const markerLibrary = map?.__cwprsMarkerLibrary;
    if (!mapReady || !map || !googleMaps || !markerLibrary) return;

    infoWindowRef.current?.close();
    markersRef.current.forEach((marker) => { marker.map = null; });
    markersRef.current = [];
    polylineRef.current?.setMap(null);
    polylineRef.current = null;

    const bounds = new googleMaps.LatLngBounds();
    const positions = validPoints.map((point) => ({ lat: point.latitude, lng: point.longitude }));
    if (positions.length > 1) {
      polylineRef.current = new googleMaps.Polyline({
        path: positions,
        geodesic: true,
        strokeColor: "#287be0",
        strokeOpacity: 0.95,
        strokeWeight: 5,
        map,
      });
    }

    const newestPoint = validPoints[validPoints.length - 1];
    const currentMatchesNewest = latestPosition && newestPoint &&
      newestPoint.latitude === latestPosition.lat && newestPoint.longitude === latestPosition.lng;
    const addMarker = (position, title, timestamp, isCurrent) => {
      const pin = new markerLibrary.PinElement({
        background: isCurrent ? "#e94235" : "#287be0",
        borderColor: isCurrent ? "#a5271e" : "#1556a5",
        glyphColor: "#ffffff",
        scale: isCurrent ? 1.1 : 0.85,
      });
      const marker = new markerLibrary.AdvancedMarkerElement({
        map,
        position,
        title: `${title} · ${timeLabel(timestamp)}`,
        content: pin.element,
      });
      marker.addListener("click", () => {
        infoWindowRef.current?.setContent(createInfoContent(
          isDemoTrail ? `Demo · ${title}` : title,
          timestamp,
        ));
        infoWindowRef.current?.open({ map, anchor: marker });
      });
      markersRef.current.push(marker);
      bounds.extend(position);
    };

    validPoints.forEach((point, index) => {
      const isLatestPoint = index === validPoints.length - 1;
      const isCurrent = Boolean(currentMatchesNewest && isLatestPoint);
      addMarker(
        { lat: point.latitude, lng: point.longitude },
        isCurrent ? "Latest reading" : isDemoTrail ? "Simulated tracking point" : "Recorded location",
        point.timestamp,
        isCurrent,
      );
    });

    if (latestPosition && !currentMatchesNewest) {
      addMarker(latestPosition, "Latest reading", latestLocation?.timestamp, true);
    }

    if (positions.length || latestPosition) {
      if (markersRef.current.length > 1) {
        map.fitBounds(bounds, 42);
        googleMaps.event.addListenerOnce(map, "idle", () => {
          if (map.getZoom() > 15) map.setZoom(15);
        });
      } else {
        map.setCenter(markersRef.current[0]?.position || latestPosition);
        map.setZoom(15);
      }
    }
  }, [mapReady, mapSignature]);

  return (
    <div className="google-history-map-card">
      <div className="google-history-map-heading">
        <div className="google-map-heading-title">
          <span className="google-map-heading-icon"><MapPin size={19} /></span>
          <div>
            <h2>Device Location History</h2>
            <p>{description || `${validPoints.length.toLocaleString()} GPS positions${isDemoTrail ? " · simulated demo trail — not actual device movement" : " · recorded device trail"}`}</p>
          </div>
        </div>
        <div className="google-history-map-legend">
          <span><i className="location-legend-current" /> Latest</span>
          <span><i className="location-legend-history" /> History</span>
          <span><i className="location-legend-route" /> Track</span>
        </div>
      </div>
      {error ? (
        fallbackUrl ? (
          <div className="google-history-map-stage">
            <iframe
              className="google-map"
              title="Google Map showing the latest water sample location"
              src={fallbackUrl}
              loading="lazy"
              allowFullScreen
              referrerPolicy="no-referrer-when-downgrade"
            />
            {firstPoint && (
              <aside className={`map-route-summary${isDemoTrail ? " is-demo" : ""}`} aria-label="GPS history summary">
                <div className="map-route-summary-title">
                  <Route size={17} />
                  <strong>{isDemoTrail ? "Simulated demo trail" : "Recorded GPS trail"}</strong>
                </div>
                <div className="map-route-endpoint">
                  <span className="map-route-dot start" />
                  <span>
                    <small>{isDemoTrail ? "DEMO START" : "START"}</small>
                    <strong>{firstPoint.latitude.toFixed(5)}, {firstPoint.longitude.toFixed(5)}</strong>
                  </span>
                </div>
                <div className="map-route-endpoint">
                  <span className="map-route-dot end" />
                  <span>
                    <small>{isDemoTrail ? "DEMO END" : "LAST RECORDED"}</small>
                    <strong>{lastPoint.latitude.toFixed(5)}, {lastPoint.longitude.toFixed(5)}</strong>
                  </span>
                </div>
                <div className="map-route-stats">
                  <span>{trailDistance.toFixed(2)} km GPS trail</span>
                  {trailDuration && <span><Clock3 size={13} /> {trailDuration}</span>}
                  <span>{routePoints.length.toLocaleString()} positions</span>
                </div>
                {directionsUrl && (
                  <a href={directionsUrl} target="_blank" rel="noreferrer">
                    <ExternalLink size={14} /> Directions
                  </a>
                )}
              </aside>
            )}
          </div>
        ) : (
          <div className="map-placeholder" role="status"><h2>Google Maps unavailable</h2><p>{error}</p></div>
        )
      ) : (
        <div className="google-history-map-stage">
          <div className="google-map google-history-map-canvas" ref={elementRef} role="application" aria-label="Google Map showing current and recorded GPS readings" />
          {firstPoint && (
            <aside className={`map-route-summary${isDemoTrail ? " is-demo" : ""}`} aria-label="Recorded GPS trail summary">
              <div className="map-route-summary-title">
                <Route size={17} />
                <strong>{isDemoTrail ? "Simulated demo trail" : "Recorded GPS trail"}</strong>
              </div>
              <div className="map-route-endpoint">
                <span className="map-route-dot start" />
                <span><small>{isDemoTrail ? "DEMO START" : "START"}</small><strong>{firstPoint.latitude.toFixed(5)}, {firstPoint.longitude.toFixed(5)}</strong></span>
              </div>
              <div className="map-route-endpoint">
                <span className="map-route-dot end" />
                <span><small>{isDemoTrail ? "DEMO END" : "LAST RECORDED"}</small><strong>{lastPoint.latitude.toFixed(5)}, {lastPoint.longitude.toFixed(5)}</strong></span>
              </div>
              <div className="map-route-stats">
                <span>{trailDistance.toFixed(2)} km GPS trail</span>
                {trailDuration && <span><Clock3 size={13} /> {trailDuration} between readings</span>}
              </div>
              {directionsUrl && (
                <a href={directionsUrl} target="_blank" rel="noreferrer">
                  <ExternalLink size={14} /> Directions
                </a>
              )}
            </aside>
          )}
        </div>
      )}
      {error ? (
        <p className="page-message error google-history-map-message" role="alert">{error} Google Maps is showing the latest location; recorded readings remain listed below.</p>
      ) : !mapReady ? (
        <p className="google-history-map-message" role="status"><MapPin size={15} /> Loading Google Maps…</p>
      ) : (
        <p className={`google-history-map-message${isDemoTrail ? " demo-trail-message" : ""}`} role={isDemoTrail ? "status" : undefined}>
          <Route size={15} />
          {isDemoTrail
            ? "Demo-only sample trail for visualizing tracking; no real travel or GPS path is implied."
            : "Blue trail connects recorded GPS points in time order; it is not a turn-by-turn road route."}
        </p>
      )}
    </div>
  );
};

export default GoogleHistoricalMap;
