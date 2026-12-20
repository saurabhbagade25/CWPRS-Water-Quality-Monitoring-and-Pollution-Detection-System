import { useMemo, useState } from "react";
import {
  Activity, AlertTriangle, BrainCircuit, Camera, CheckCircle2, ChevronLeft,
  ChevronRight, Clock3, Database, Droplets, Gauge, History, Sparkles,
  Thermometer, Waves, Wind,
} from "lucide-react";
import {
  CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { useApi } from "../hooks/useApi";

const SENSOR_DEFINITIONS = [
  { key: "ph", label: "pH", shortLabel: "pH", unit: "", Icon: Droplets, labels: ["Strongly_Acidic", "Acidic", "Neutral", "Slightly_Alkaline", "Strongly_Alkaline"] },
  { key: "turbidity", label: "Turbidity", shortLabel: "Turbidity", unit: "NTU", Icon: Waves, labels: ["Very_Low_Turbidity", "Low_Turbidity", "Moderate_Turbidity", "High_Turbidity", "Very_High_Turbidity"] },
  { key: "tds", label: "TDS", shortLabel: "TDS", unit: "mg/L", Icon: Gauge, labels: ["Very_Low_TDS", "Low_TDS", "Moderate_TDS", "High_TDS", "Very_High_TDS"] },
  { key: "temperature", label: "Water temperature", shortLabel: "Temperature", unit: "°C", Icon: Thermometer, labels: ["Very_Low_Temperature", "Low_Temperature", "Moderate_Temperature", "High_Temperature", "Very_High_Temperature"] },
  { key: "mq136", label: "MQ-136 gas response", shortLabel: "MQ-136", unit: "", Icon: Wind, labels: ["Very_Low_Gas_Response", "Low_Gas_Response", "Moderate_Gas_Response", "High_Gas_Response", "Very_High_Gas_Response"] },
  { key: "dissolved_oxygen", label: "Dissolved oxygen", shortLabel: "Dissolved O₂", unit: "mg/L", Icon: Activity, labels: [] },
  { key: "battery_voltage", label: "Battery voltage", shortLabel: "Battery", unit: "V", Icon: Activity, labels: [] },
];

const MODEL_SENSOR_KEYS = ["ph", "turbidity", "tds", "temperature", "mq136"];
const CAMERA_CLASSES = [
  { label: "Normal_Water", description: "Natural-looking blue, clear, or greenish water with no obvious visible pollution." },
  { label: "Discolored_or_Muddy_Water", description: "Unusual brown, yellow, orange, or dark coloration, including visibly muddy water." },
  { label: "Algal_Growth", description: "Visible green algal patches, scum, or bloom-like accumulation." },
  { label: "Floating_Waste", description: "Plastic bottles, wrappers, leaves mixed with debris, and other visible floating waste." },
  { label: "Surface_Contamination", description: "Visible oil-like films, unusual foam, froth, or similar surface anomalies." },
];
const FINAL_CLASSES = [
  { label: "Good", description: "The five-sensor pattern was classified with this label based on verified training examples." },
  { label: "Moderate", description: "The five-sensor pattern was classified with this label based on verified training examples." },
  { label: "Warning", description: "The five-sensor pattern was classified with this label based on verified training examples." },
  { label: "Poor", description: "The five-sensor pattern was classified with this label based on verified training examples." },
  { label: "Critical_or_Verification_Required", description: "The five-sensor pattern was classified with this label based on verified training examples." },
];
const PAGE_SIZES = [50, 100, 250];

const formatDate = (value, options = { dateStyle: "medium", timeStyle: "short" }) => {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "—" : new Intl.DateTimeFormat(undefined, options).format(date);
};

const sensorClassLabel = (key, classNumber) => {
  const sensor = SENSOR_DEFINITIONS.find((item) => item.key === key);
  if (!Number.isInteger(classNumber)) return key === "mq136" ? "Needs calibration" : "Not classified";
  return sensor?.labels[classNumber] || "Class mapping unavailable";
};

const cameraClassLabel = (classNumber) =>
  Number.isInteger(classNumber) ? CAMERA_CLASSES[classNumber - 1]?.label || "Class mapping unavailable" : "No camera result";

const finalClassLabel = (classNumber) =>
  Number.isInteger(classNumber) ? FINAL_CLASSES[classNumber - 1]?.label || "Class mapping unavailable" : "Awaiting model output";

const confidenceText = (prediction) =>
  Number.isFinite(prediction?.confidence) ? `${Math.round(prediction.confidence * 100)}% confidence` : "Confidence not reported";

const readingSensorValue = (reading, key) => reading?.sensors?.[key]?.rawValue;

const predictionText = (prediction, type) => {
  if (!prediction) return "No result";
  if (type === "camera") return cameraClassLabel(prediction.predictedClass);
  if (type === "final") return prediction.predictedLabel || finalClassLabel(prediction.predictedClass);
  if (prediction.prediction && !/^class\s*\d+$/i.test(prediction.prediction)) return prediction.prediction;
  return Number.isInteger(prediction.predictedClass) ? "Model output recorded" : "No model output";
};

const MLAnalysis = () => {
  const [selectedDevice, setSelectedDevice] = useState("");
  const [selectedReadingId, setSelectedReadingId] = useState(null);
  const [pageSize, setPageSize] = useState(50);
  const [page, setPage] = useState(0);
  const [chartSensor, setChartSensor] = useState("ph");

  const { data: devices, error: devicesError, loading: devicesLoading } = useApi("/devices", 30000);
  const deviceList = Array.isArray(devices) ? devices : [];
  const deviceId = deviceList.some((device) => device.id === selectedDevice) ? selectedDevice : deviceList[0]?.id || "";
  const historyPath = deviceId ? `/devices/${encodeURIComponent(deviceId)}/prediction-history?limit=${pageSize}&offset=${page * pageSize}` : null;
  const latestPath = deviceId ? `/devices/${encodeURIComponent(deviceId)}/latest-reading` : null;
  const modelStatusPath = deviceId ? `/devices/${encodeURIComponent(deviceId)}/classification-model` : null;
  const { data: historyData, error: historyError, loading: historyLoading } = useApi(historyPath, 15000);
  const { data: currentReading, error: currentError, loading: currentLoading } = useApi(latestPath, 15000);
  const { data: modelStatus, error: modelStatusError, loading: modelStatusLoading } = useApi(modelStatusPath, 30000);

  const history = Array.isArray(historyData?.items) ? historyData.items : [];
  const total = Number(historyData?.total || 0);
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const activeReading = useMemo(
    () => history.find((reading) => reading.id === selectedReadingId) || history[0] || null,
    [history, selectedReadingId],
  );
  const sensorReading = activeReading || currentReading;
  const modelReading = activeReading;
  const isLatestReading = !activeReading || activeReading.id === currentReading?.id;
  const chartSensorDefinition = SENSOR_DEFINITIONS.find((sensor) => sensor.key === chartSensor) || SENSOR_DEFINITIONS[0];
  const chartData = useMemo(() => history.slice(0, 18).slice().reverse().map((reading) => {
    const rawValue = readingSensorValue(reading, chartSensor);
    const numericValue = Number(rawValue);
    return {
      id: reading.id,
      value: rawValue != null && Number.isFinite(numericValue) ? numericValue : null,
      time: formatDate(reading.timestamp, { hour: "2-digit", minute: "2-digit" }),
      timestamp: reading.timestamp,
    };
  }).filter((point) => point.value != null), [history, chartSensor]);

  const sensorCount = MODEL_SENSOR_KEYS.filter((key) => readingSensorValue(sensorReading, key) != null).length;
  const isDemo = Boolean(modelReading?.isDemo || modelReading?.sensorModel?.isDemo || modelReading?.cameraModel?.isDemo || modelReading?.finalModel?.isDemo);

  const changeDevice = (nextDevice) => {
    setSelectedDevice(nextDevice);
    setSelectedReadingId(null);
    setPage(0);
  };

  const changePageSize = (nextSize) => {
    setPageSize(Number(nextSize));
    setPage(0);
    setSelectedReadingId(null);
  };

  return (
    <main className="mla-page">
      <header className="mla-header">
        <div className="mla-header-copy">
          <span className="mla-eyebrow"><BrainCircuit size={15} /> WATER QUALITY INTELLIGENCE</span>
          <h1>ML Analysis</h1>
          <p>Explore sensor classifications, model results, and how each reading changes over time.</p>
        </div>
        <label className="mla-device-select">
          <span>Monitoring device</span>
          <select value={deviceId} onChange={(event) => changeDevice(event.target.value)} disabled={!deviceList.length}>
            {deviceList.map((device) => <option key={device.id} value={device.id}>{device.name} · {device.id}</option>)}
          </select>
        </label>
      </header>

      {devicesLoading && <div className="mla-message">Loading monitoring devices…</div>}
      {devicesError && <div className="mla-message mla-error">{devicesError}</div>}
      {!devicesLoading && !devicesError && !deviceList.length && (
        <section className="mla-empty"><div className="mla-empty-icon"><Database size={25} /></div><h2>No device connected</h2><p>Add a monitoring device and send a reading to begin viewing classifications and trends.</p></section>
      )}

      {deviceId && (
        <>
          <section className="mla-overview">
            <div className="mla-overview-main">
              <div className="mla-overview-heading">
                <div><span className="mla-section-kicker">{isLatestReading ? "LATEST STORED READING" : "SELECTED HISTORICAL READING"}</span><h2>{modelReading ? `Reading #${modelReading.id}` : currentReading ? `Reading #${currentReading.id}` : "Waiting for readings"}</h2></div>
                <span className={`mla-status ${isDemo ? "is-demo" : currentReading ? "is-live" : "is-waiting"}`}><i />{isDemo ? "Simulation data" : currentReading ? "Reading available" : "No current reading"}</span>
              </div>
              <p className="mla-overview-date"><Clock3 size={15} /> {formatDate(modelReading?.timestamp || currentReading?.timestamp)}</p>
              <div className="mla-metrics">
                <div className="mla-metric"><span className="mla-metric-icon"><Activity size={17} /></span><span>Sensor inputs</span><strong>{sensorCount}<small> / 5</small></strong></div>
                <div className="mla-metric"><span className="mla-metric-icon"><Camera size={17} /></span><span>Camera class</span><strong className="mla-metric-word">{cameraClassLabel(modelReading?.cameraModel?.predictedClass)}</strong></div>
                <div className="mla-metric"><span className="mla-metric-icon"><Sparkles size={17} /></span><span>Final classification</span><strong className="mla-metric-word">{modelReading?.finalModel?.predictedLabel || finalClassLabel(modelReading?.finalModel?.predictedClass)}</strong></div>
              </div>
            </div>
            <aside className="mla-verdict">
              <span className="mla-verdict-label">OVERALL CLASS</span>
              {Number.isInteger(modelReading?.finalModel?.predictedClass) ? <CheckCircle2 size={25} /> : <BrainCircuit size={25} />}
              <h3>{modelReading?.finalModel?.predictedLabel || finalClassLabel(modelReading?.finalModel?.predictedClass)}</h3>
              <p>{Number.isInteger(modelReading?.finalModel?.predictedClass) ? FINAL_CLASSES[modelReading.finalModel.predictedClass - 1]?.description : "An overall class appears after an Admin uploads real labeled training data."}</p>
              {modelReading?.finalModel?.confidence != null && <span className="mla-confidence">{confidenceText(modelReading.finalModel)}</span>}
              {modelReading?.finalModel?.isProvisional && <span className="mla-provisional-note">Provisional · MQ-136 class ranges need calibration.</span>}
            </aside>
          </section>

          {(currentError || historyError || modelStatusError) && <div className="mla-message mla-error">{currentError || historyError || modelStatusError}</div>}
          {isDemo && <div className="mla-demo-note"><AlertTriangle size={17} /><span>This reading includes simulation or mock data. It is useful for interface preview and is not a validated water-quality assessment.</span></div>}

          <section className="mla-model-readiness" aria-live="polite">
            <div className="mla-model-readiness-copy">
              <span className="mla-section-kicker">OVERALL CLASSIFIER</span>
              <h2>{modelStatusLoading ? "Checking model status…" : modelStatus?.modelAvailable ? "Random Forest model active" : "Waiting for labeled training data"}</h2>
              <p>{modelStatus?.modelAvailable
                ? `Version ${modelStatus.modelVersion} · trained on ${modelStatus.trainingSamples} labeled readings · ${modelStatus.metrics?.evaluation || "evaluation unavailable"}.`
                : "No overall prediction is fabricated. An Admin must upload real labeled readings before this device can produce Random Forest results."}</p>
            </div>
            <div className="mla-model-readiness-stats">
              {modelStatus?.modelAvailable && <><div><span>Balanced accuracy</span><strong>{Number.isFinite(modelStatus.metrics?.balancedAccuracy) ? `${Math.round(modelStatus.metrics.balancedAccuracy * 100)}%` : "—"}</strong></div><div><span>Macro F1</span><strong>{Number.isFinite(modelStatus.metrics?.macroF1) ? `${Math.round(modelStatus.metrics.macroF1 * 100)}%` : "—"}</strong></div></>}
              <span className={`mla-model-state ${modelStatus?.modelAvailable ? "is-ready" : "is-pending"}`}>{modelStatus?.modelAvailable ? "TRAINED" : "NOT TRAINED"}</span>
              {modelStatus?.provisional && <span className="mla-model-state is-provisional">MQ-136 UNCALIBRATED · PROVISIONAL</span>}
            </div>
          </section>

          <section className="mla-section">
            <div className="mla-section-heading"><div><span className="mla-section-kicker">READING BREAKDOWN</span><h2>Sensor status</h2><p>Current measured values with their configured sensor class labels.</p></div><span className="mla-reading-time">{sensorReading ? `Reading #${sensorReading.id}` : "Waiting for data"}</span></div>
            <div className="mla-sensor-grid">
              {SENSOR_DEFINITIONS.map(({ key, label, unit, Icon, labels }) => {
                const measurement = sensorReading?.sensors?.[key];
                const classLabel = sensorClassLabel(key, measurement?.class);
                return (
                  <article className="mla-sensor-card" key={key}>
                    <div className="mla-sensor-top"><span className="mla-sensor-icon"><Icon size={19} /></span><span className="mla-sensor-name">{label}</span></div>
                    <div className="mla-sensor-value">{measurement?.rawValue ?? "—"}<small>{unit}</small></div>
                    <div className="mla-class-result"><span>CLASSIFICATION</span><strong title={classLabel}>{classLabel}</strong></div>
                    {labels.length > 0 && <div className="mla-class-scale" aria-label={`${labels.length} classes`}><i className={Number.isInteger(measurement?.class) ? `step-${measurement.class + 1}` : ""} /></div>}
                    {key === "mq136" && <small className="mla-sensor-hint">Numeric boundaries require sensor calibration.</small>}
                  </article>
                );
              })}
            </div>
          </section>

          <section className="mla-analysis-grid">
            <article className="mla-panel mla-trend-panel">
              <div className="mla-panel-heading"><div><span className="mla-section-kicker">HISTORICAL SIGNAL</span><h2>Sensor trend</h2><p>Compare recent measurements for this device.</p></div>
                <label className="mla-chart-select"><span className="sr-only">Sensor to graph</span><select value={chartSensor} onChange={(event) => setChartSensor(event.target.value)}>{MODEL_SENSOR_KEYS.map((key) => <option key={key} value={key}>{SENSOR_DEFINITIONS.find((sensor) => sensor.key === key)?.shortLabel}</option>)}</select></label>
              </div>
              <div className="mla-chart-wrap">
                {historyLoading && !history.length ? <div className="mla-chart-empty">Loading trend…</div> : chartData.length < 2 ? <div className="mla-chart-empty"><Activity size={23} /><strong>Not enough history yet</strong><span>At least two numeric readings are needed to draw a trend.</span></div> : (
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={chartData} margin={{ top: 10, right: 12, bottom: 0, left: -12 }}>
                      <CartesianGrid stroke="#203832" strokeDasharray="4 5" vertical={false} />
                      <XAxis dataKey="time" tick={{ fill: "#819990", fontSize: 11 }} tickLine={false} axisLine={false} minTickGap={24} />
                      <YAxis tick={{ fill: "#819990", fontSize: 11 }} tickLine={false} axisLine={false} width={46} />
                      <Tooltip labelFormatter={(_, payload) => payload?.[0]?.payload?.timestamp ? formatDate(payload[0].payload.timestamp) : ""} formatter={(value) => [`${value}${chartSensorDefinition.unit ? ` ${chartSensorDefinition.unit}` : ""}`, chartSensorDefinition.shortLabel]} contentStyle={{ background: "#10211d", border: "1px solid #29443b", borderRadius: 10, color: "#eef8f4" }} />
                      <Line type="monotone" dataKey="value" stroke="#55d6a7" strokeWidth={2.5} dot={{ r: 3, fill: "#55d6a7", stroke: "#10211d", strokeWidth: 2 }} activeDot={{ r: 5, fill: "#c5f6e2", stroke: "#1da77b", strokeWidth: 2 }} connectNulls />
                    </LineChart>
                  </ResponsiveContainer>
                )}
              </div>
              <div className="mla-chart-foot"><span>{chartSensorDefinition.shortLabel}{chartSensorDefinition.unit ? ` · ${chartSensorDefinition.unit}` : ""}</span><span>{chartData.length} plotted readings</span></div>
            </article>

            <article className="mla-panel mla-model-panel">
              <div className="mla-panel-heading"><div><span className="mla-section-kicker">MODEL OUTPUTS</span><h2>Classification results</h2><p>Results stored for the selected reading.</p></div></div>
              <div className="mla-model-result"><span className="mla-model-symbol"><Camera size={18} /></span><div><small>CAMERA MODEL</small><strong>{predictionText(modelReading?.cameraModel, "camera")}</strong><span>{modelReading?.cameraModel ? confidenceText(modelReading.cameraModel) : "No camera analysis stored"}</span></div></div>
              <div className="mla-model-result is-final"><span className="mla-model-symbol"><BrainCircuit size={18} /></span><div><small>OVERALL RANDOM FOREST · FIVE SENSORS</small><strong>{predictionText(modelReading?.finalModel, "final")}</strong><span>{modelReading?.finalModel ? `${confidenceText(modelReading.finalModel)}${modelReading.finalModel.isProvisional ? " · provisional" : ""}` : "No trained-model output stored"}</span></div></div>
              {modelReading?.sensorModel && <div className="mla-model-result"><span className="mla-model-symbol"><Activity size={18} /></span><div><small>SENSOR MODEL</small><strong>{predictionText(modelReading.sensorModel, "sensor")}</strong><span>{confidenceText(modelReading.sensorModel)}</span></div></div>}
              <details className="mla-class-reference">
                <summary>View camera and overall class definitions</summary>
                <div className="mla-reference-group"><h3>Camera · five classes</h3>{CAMERA_CLASSES.map((item, index) => <div key={item.label}><b>{index + 1}. {item.label}</b><span>{item.description}</span></div>)}</div>
                <div className="mla-reference-group"><h3>Final classification · five classes</h3>{FINAL_CLASSES.map((item, index) => <div key={item.label}><b>{index + 1}. {item.label}</b><span>{item.description}</span></div>)}</div>
              </details>
            </article>
          </section>

          <section className="mla-panel mla-history-panel">
            <div className="mla-history-heading"><div><span className="mla-section-kicker">DEVICE RECORD</span><h2><History size={19} /> Reading history</h2><p>Select a row to inspect that reading’s classifications and model outputs.</p></div>
              <label className="mla-chart-select mla-page-size"><span>Rows</span><select value={pageSize} onChange={(event) => changePageSize(event.target.value)}>{PAGE_SIZES.map((size) => <option key={size} value={size}>{size}</option>)}</select></label>
            </div>
            {historyLoading && !history.length ? <div className="mla-chart-empty">Loading reading history…</div> : !history.length ? <div className="mla-chart-empty mla-history-empty"><History size={23} /><strong>No saved readings</strong><span>New sensor readings will appear here with their available analysis.</span></div> : (
              <>
                <div className="mla-table-wrap"><table className="mla-table">
                  <thead><tr><th>Reading</th><th>Timestamp</th>{SENSOR_DEFINITIONS.map((sensor) => <th key={sensor.key}>{sensor.shortLabel}</th>)}<th>Camera</th><th>Final class</th></tr></thead>
                  <tbody>{history.map((reading) => (
                    <tr key={reading.id} className={activeReading?.id === reading.id ? "is-selected" : ""} onClick={() => setSelectedReadingId(reading.id)} tabIndex={0} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); setSelectedReadingId(reading.id); } }}>
                      <td><span className="mla-reading-id">#{reading.id}</span>{reading.id === currentReading?.id && <span className="mla-current-pill">CURRENT</span>}{reading.isDemo && <span className="mla-demo-pill">DEMO</span>}</td>
                      <td>{formatDate(reading.timestamp)}</td>
                      {SENSOR_DEFINITIONS.map((sensor) => { const measurement = reading.sensors?.[sensor.key]; return <td key={sensor.key}><span>{measurement?.rawValue ?? "—"}</span>{measurement?.class != null && <small>{sensorClassLabel(sensor.key, measurement.class)}</small>}</td>; })}
                      <td>{predictionText(reading.cameraModel, "camera")}</td>
                      <td>{predictionText(reading.finalModel, "final")}</td>
                    </tr>
                  ))}</tbody>
                </table></div>
                <div className="mla-pagination"><span>Showing {page * pageSize + 1}–{Math.min((page + 1) * pageSize, total)} of {total} readings</span><div><button type="button" onClick={() => { setPage((value) => Math.max(0, value - 1)); setSelectedReadingId(null); }} disabled={page === 0 || historyLoading}><ChevronLeft size={16} /> Newer</button><span>Page {page + 1} of {totalPages}</span><button type="button" onClick={() => { setPage((value) => Math.min(totalPages - 1, value + 1)); setSelectedReadingId(null); }} disabled={page + 1 >= totalPages || historyLoading}>Older <ChevronRight size={16} /></button></div></div>
              </>
            )}
          </section>

          <p className="mla-footnote"><AlertTriangle size={14} /> Sensor classes use the configured ranges. Overall Random Forest results are supervised by the uploaded labeled dataset; MQ-136 raw response is used until calibrated class cutoffs are available. This is not a water-safety certification.</p>
        </>
      )}
    </main>
  );
};

export default MLAnalysis;
