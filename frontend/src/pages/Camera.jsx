import { useEffect, useRef, useState } from "react";
import { Camera as CameraIcon, Circle, Image, Clock, Video, VideoOff, RefreshCw, Save } from "lucide-react";
import { apiUpload } from "../api";
import { useApi } from "../hooks/useApi";
import SnapshotHistory from "./SnapshotHistory";
import { useAuth } from "../context/AuthContext";

const Camera = () => {
  const { isAdmin } = useAuth();
  const { data: cam, error } = useApi("/camera/latest", 10000);
  const { data: devices } = useApi("/devices", 30000);
  const [deviceId, setDeviceId] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [previewUrl, setPreviewUrl] = useState("");
  const [snapshotBlob, setSnapshotBlob] = useState(null);
  const [cameraError, setCameraError] = useState("");
  const [saving, setSaving] = useState(false);
  const [savedMessage, setSavedMessage] = useState("");
  const [historyRevision, setHistoryRevision] = useState(0);
  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const streamRef = useRef(null);

  const deviceList = Array.isArray(devices) ? devices : [];
  const activeDevice = deviceList.find((device) => device.id === deviceId) || deviceList[0];
  const isDemo = !!cam?.is_demo;
  const online = !!cam?.online && !isDemo;
  const hasImage = !!cam?.image_url;
  const lastCaptured = cam?.captured_at ? new Date(cam.captured_at).toLocaleString() : "—";

  useEffect(() => {
    if (videoRef.current && streamRef.current) videoRef.current.srcObject = streamRef.current;
  }, [streaming]);

  useEffect(() => () => {
    streamRef.current?.getTracks().forEach((track) => track.stop());
  }, []);

  useEffect(() => () => {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
  }, [previewUrl]);

  const startCamera = async () => {
    setCameraError("");
    setSavedMessage("");
    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraError("This browser cannot access a camera. Open the site in a secure browser context or use a device with camera support.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" } }, audio: false });
      streamRef.current?.getTracks().forEach((track) => track.stop());
      streamRef.current = stream;
      setStreaming(true);
    } catch (cause) {
      setCameraError(cause.name === "NotAllowedError" ? "Camera access was blocked. Allow camera access in your browser settings and try again." : "No camera could be opened. Check that it is connected and not being used by another app.");
    }
  };

  const stopCamera = () => {
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    setStreaming(false);
  };

  const takeSnapshot = () => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (!video?.videoWidth || !canvas) {
      setCameraError("Wait for the camera preview to appear, then take the snapshot.");
      return;
    }
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
    canvas.toBlob((blob) => {
      if (!blob) {
        setCameraError("The snapshot could not be created. Try again.");
        return;
      }
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      setSnapshotBlob(blob);
      setPreviewUrl(URL.createObjectURL(blob));
      setCameraError("");
      setSavedMessage("");
    }, "image/jpeg", 0.9);
  };

  const saveSnapshot = async () => {
    const selectedId = activeDevice?.id;
    if (!snapshotBlob || !selectedId) {
      setCameraError("Select an available device before saving this snapshot.");
      return;
    }
    setSaving(true);
    setCameraError("");
    setSavedMessage("");
    const form = new FormData();
    form.append("device_id", selectedId);
    form.append("file", snapshotBlob, `cwprs-snapshot-${Date.now()}.jpg`);
    try {
      await apiUpload("/camera/snapshot", form);
      setSavedMessage("Snapshot saved to device history.");
      setSnapshotBlob(null);
      setPreviewUrl("");
      setHistoryRevision((value) => value + 1);
    } catch (cause) {
      setCameraError(cause.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="camera-page">
      <div className="page-header">
        <div>
          <h1>Camera Monitoring</h1>
          <p>Capture, save, and review water sample images</p>
        </div>
        <div className={`camera-status ${online ? "online" : ""}`}>
          <Circle size={10} fill="currentColor" />
          {isDemo ? "Demo snapshot" : online ? "Camera Online" : "Camera Offline"}
        </div>
      </div>

      {error && <p className="page-message error">{error}</p>}

      <section className="camera-capture-card" aria-labelledby="capture-title">
        <div className="capture-heading">
          <div className="capture-icon"><CameraIcon size={21} /></div>
          <div>
            <h2 id="capture-title">Take a snapshot</h2>
            <p>Use this device’s camera to capture a water sample.</p>
          </div>
          <label className="capture-device-label">Save with
            <select className="capture-device" value={activeDevice?.id || ""} onChange={(event) => setDeviceId(event.target.value)} disabled={!deviceList.length}>
              {deviceList.map((device) => <option key={device.id} value={device.id}>{device.name || device.id}</option>)}
              {!deviceList.length && <option value="">No devices</option>}
            </select>
          </label>
        </div>

        <div className={`capture-preview${previewUrl ? " has-snapshot" : ""}`}>
          {previewUrl ? (
            <img src={previewUrl} alt="Captured water sample snapshot preview" />
          ) : streaming ? (
            <video ref={videoRef} autoPlay muted playsInline aria-label="Camera preview" />
          ) : (
            <div className="capture-placeholder"><CameraIcon size={42} /><span>Camera preview will appear here</span></div>
          )}
        </div>
        <canvas ref={canvasRef} hidden />

        <div className="capture-controls">
          {!streaming && !previewUrl && <button type="button" className="capture-button primary" onClick={startCamera}><Video size={17} /> Start camera</button>}
          {streaming && <>
            <button type="button" className="capture-button primary" onClick={takeSnapshot}><CameraIcon size={17} /> Snap photo</button>
            <button type="button" className="capture-button secondary" onClick={stopCamera}><VideoOff size={17} /> Stop camera</button>
          </>}
          {previewUrl && <>
            <button type="button" className="capture-button primary" onClick={takeSnapshot} disabled={!streaming}><RefreshCw size={17} /> Retake</button>
            {isAdmin ? <button type="button" className="capture-button primary" onClick={saveSnapshot} disabled={saving || !activeDevice}><Save size={17} /> {saving ? "Saving…" : "Save to history"}</button> : <span className="capture-privacy-note">Viewer access can preview a photo; an administrator must save it to history.</span>}
            {streaming && <button type="button" className="capture-button secondary" onClick={stopCamera}><VideoOff size={17} /> Stop camera</button>}
          </>}
        </div>
        {cameraError && <p className="capture-feedback error" role="alert">{cameraError}</p>}
        {savedMessage && <p className="capture-feedback success" role="status">{savedMessage}</p>}
        <p className="capture-privacy-note">Camera access starts only when you press Start camera. A snapshot is saved to history only when you choose Save to history.</p>
      </section>

      <div className="camera-grid">
        <section className="camera-card live-camera">
          <div className="camera-card-header">
            <div><h2>{isDemo ? "Latest Device Snapshot" : "Device Camera"}</h2><p>{isDemo ? "Synthetic preview from the stored device image" : "Most recent image reported by the device"}</p></div>
            <CameraIcon size={22} />
          </div>
          {hasImage ? <img className="camera-image" src={cam.image_url} alt="Latest camera sample from the device" /> : (
            <div className="camera-preview"><CameraIcon size={52} /><h3>No Device Image</h3><p>Take a snapshot above or connect a camera-enabled device.</p></div>
          )}
        </section>

        <section className="camera-card">
          <div className="camera-card-header">
            <div><h2>Latest Sample</h2><p>Most recently captured device image</p></div><Image size={22} />
          </div>
          {hasImage ? <img className="camera-image sample-image" src={cam.image_url} alt="Latest saved water sample" /> : (
            <div className="sample-preview"><Image size={42} /><p>No sample image available</p></div>
          )}
          <div className="sample-info">
            <div><Clock size={16} /><span>Last captured: {lastCaptured}</span></div>
            {isDemo && <span className="demo-tag">Synthetic demo image</span>}
          </div>
        </section>
      </div>

      <SnapshotHistory key={historyRevision} embedded />
    </div>
  );
};

export default Camera;
