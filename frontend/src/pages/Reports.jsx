import { useMemo, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  FileText,
  Download,
  FileSpreadsheet,
  Droplets,
  Brain,
  MapPin,
  Calendar,
  TrendingUp,
} from "lucide-react";
import { apiBlob } from "../api";
import { useApi } from "../hooks/useApi";

const PERIODS = [
  { label: "Last 6 hours", hours: 6 },
  { label: "Last 24 hours", hours: 24 },
  { label: "Last 7 days", hours: 168 },
  { label: "Last 30 days", hours: 720 },
];

const SENSOR_COLORS = {
  ph: "#159b78",
  turbidity: "#d7a83e",
  tds: "#4c9bd8",
  temperature: "#d46b6b",
  mq136: "#a678c4",
};

const tooltipStyle = {
  contentStyle: {
    background: "#0b1814",
    border: "1px solid #263d36",
    borderRadius: 8,
    color: "#e5f0ec",
    fontSize: 12,
  },
  labelStyle: { color: "#9bb2aa" },
};

const fmtNum = (n) => Number(Number(n).toFixed(2));

const ReportChart = ({
  title,
  data,
  dataKey,
  color,
  low,
  high,
  domain,
  unit = "",
}) => (
  <div className="report-chart">
    <h4>
      {title}
      {unit && <span> ({unit})</span>}
    </h4>

    <ResponsiveContainer width="100%" height={190}>
      <LineChart data={data} margin={{ top: 6, right: 10, left: -12, bottom: 0 }}>
        <CartesianGrid stroke="#1d342c" strokeDasharray="3 3" />
        <XAxis
          dataKey="label"
          stroke="#819990"
          tick={{ fontSize: 11 }}
          minTickGap={28}
        />
        <YAxis stroke="#819990" tick={{ fontSize: 11 }} domain={domain} />
        <Tooltip {...tooltipStyle} />
        {high != null && (
          <ReferenceLine y={high} stroke="#d46b6b" strokeDasharray="5 4" />
        )}
        {low != null && low > 0 && (
          <ReferenceLine y={low} stroke="#d46b6b" strokeDasharray="5 4" />
        )}
        <Line
          type="monotone"
          dataKey={dataKey}
          name={title}
          stroke={color}
          strokeWidth={2}
          dot={data.length <= 30}
          isAnimationActive={false}
        />
      </LineChart>
    </ResponsiveContainer>
  </div>
);

const Reports = () => {
  const [hours, setHours] = useState(24);
  const { data: report, error, loading } = useApi(
    `/reports/summary?hours=${hours}`
  );

  const [busy, setBusy] = useState("");
  const [downloadError, setDownloadError] = useState("");

  const chartData = useMemo(() => {
    if (!report) return [];
    return report.series.map((p) => {
      const d = new Date(p.timestamp);
      return {
        ...p,
        label:
          hours <= 24
            ? d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
            : d.toLocaleString([], {
                day: "2-digit",
                month: "short",
                hour: "2-digit",
                minute: "2-digit",
              }),
      };
    });
  }, [report, hours]);

  const download = async (kind, path, filename) => {
    setDownloadError("");
    setBusy(kind);
    try {
      const blob = await apiBlob(path);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setDownloadError(err.message);
    } finally {
      setBusy("");
    }
  };

  const fmtDate = (iso) =>
    new Date(iso).toLocaleString([], {
      day: "2-digit",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });

  const overall = report?.overall;
  const loc = report?.location;
  const locationText =
    loc && typeof loc.latitude === "number"
      ? `${loc.latitude.toFixed(4)}, ${loc.longitude.toFixed(4)}`
      : "Not available";

  return (
    <div className="reports-page">
      <div className="page-header">
        <div>
          <h1>Water Quality Reports</h1>
          <p>Generate and download water quality analysis reports</p>
        </div>
      </div>

      {!!report?.demo_readings && (
        <div className="demo-notice" role="status">
          This report includes {report.demo_readings} synthetic demo reading(s); treat the results as illustrative.
        </div>
      )}

      <div className="period-tabs">
        {PERIODS.map((p) => (
          <button
            key={p.hours}
            type="button"
            className={p.hours === hours ? "active" : ""}
            onClick={() => setHours(p.hours)}
          >
            {p.label}
          </button>
        ))}
      </div>

      {loading && !report && <p className="page-message">Loading report...</p>}
      {error && <p className="page-message error">{error}</p>}

      <div className="report-layout">
        {/* Report preview */}
        <div className="report-card report-preview">
          <div className="report-header">
            <div className="report-logo">
              <Droplets size={26} />
            </div>

            <div>
              <h2>CWPRS</h2>
              <p>Integrated Water Quality & Pollution Detection System</p>
            </div>
          </div>

          <div className="report-title">
            <FileText size={22} />
            <div>
              <h2>Water Quality Analysis Report</h2>
              <p>
                {report
                  ? `${report.period.count} readings analysed`
                  : "Selected period analysis"}
              </p>
            </div>
          </div>

          <div className="report-details">
            <div>
              <Calendar size={18} />
              <span>
                Period:{" "}
                <strong>
                  {report
                    ? `${fmtDate(report.period.start)} → ${fmtDate(
                        report.period.end
                      )}`
                    : "—"}
                </strong>
              </span>
            </div>

            <div>
              <MapPin size={18} />
              <span>
                Location: <strong>{locationText}</strong>
              </span>
            </div>
          </div>

          <div className="report-section">
            <h3>Water Quality Result</h3>

            <div className="report-result">
              <span>Overall Status</span>
              <strong>{overall?.status || "—"}</strong>
            </div>

            <div className="report-stats">
              <div>
                <span>Current score</span>
                <strong>{overall ? `${overall.score}%` : "—"}</strong>
              </div>
              <div>
                <span>Average score</span>
                <strong>{overall ? `${overall.avg_score}%` : "—"}</strong>
              </div>
              <div>
                <span>Lowest score</span>
                <strong>{overall ? `${overall.min_score}%` : "—"}</strong>
              </div>
              <div>
                <span>Trend</span>
                <strong>
                  <TrendingUp size={14} /> {overall?.trend || "—"}
                </strong>
              </div>
            </div>

            {overall && (
              <p className="report-description">
                {overall.polluted_readings} polluted and{" "}
                {overall.attention_readings} borderline readings out of{" "}
                {report.period.count} in this period.
              </p>
            )}
          </div>

          <div className="report-section">
            <h3>Sensor Statistics</h3>

            <div className="stats-table-wrap">
              <table className="stats-table">
                <thead>
                  <tr>
                    <th>Sensor</th>
                    <th>Latest</th>
                    <th>Min</th>
                    <th>Avg</th>
                    <th>Max</th>
                    <th>Safe range</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {(report?.sensors || []).map((s) => (
                    <tr key={s.key}>
                      <td>{s.name}</td>
                      <td>
                        {fmtNum(s.latest)}
                        {s.unit ? ` ${s.unit}` : ""}
                      </td>
                      <td>{fmtNum(s.min)}</td>
                      <td>{fmtNum(s.avg)}</td>
                      <td>{fmtNum(s.max)}</td>
                      <td>{s.normal_range}</td>
                      <td>
                        <span className={`status ${s.status.toLowerCase()}`}>
                          {s.status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {report && (
            <div className="report-section">
              <h3>Trend Charts</h3>

              <div className="report-chart report-chart-wide">
                <h4>Water Quality Score</h4>
                <ResponsiveContainer width="100%" height={210}>
                  <LineChart
                    data={chartData}
                    margin={{ top: 6, right: 10, left: -12, bottom: 0 }}
                  >
                    <CartesianGrid stroke="#1d342c" strokeDasharray="3 3" />
                    <XAxis
                      dataKey="label"
                      stroke="#819990"
                      tick={{ fontSize: 11 }}
                      minTickGap={28}
                    />
                    <YAxis
                      stroke="#819990"
                      tick={{ fontSize: 11 }}
                      domain={[0, 100]}
                    />
                    <Tooltip {...tooltipStyle} />
                    <Line
                      type="monotone"
                      dataKey="score"
                      name="Score"
                      stroke="#39c59c"
                      strokeWidth={2.5}
                      dot={chartData.length <= 30}
                      isAnimationActive={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>

              <p className="chart-legend">
                Dashed red lines mark the safe limits for each sensor.
              </p>

              <div className="report-chart-grid">
                {report.sensors.map((s) => (
                  <ReportChart
                    key={s.key}
                    title={s.name}
                    unit={s.unit}
                    data={chartData}
                    dataKey={s.key}
                    color={SENSOR_COLORS[s.key]}
                    low={s.normal_low}
                    high={s.normal_high}
                    domain={[
                      (min) => Math.min(min, s.normal_low),
                      (max) => Math.max(max, s.normal_high),
                    ]}
                  />
                ))}
              </div>
            </div>
          )}

          <div className="report-section">
            <h3>ML Analysis</h3>

            <div className="report-result">
              <span>Prediction</span>
              <strong>
                {overall ? `${overall.confidence}% Confidence` : "—"}
              </strong>
            </div>

            <p className="report-description">{overall?.issue || ""}</p>
          </div>

          <div className="report-section">
            <h3>Recommended Action</h3>
            <p className="report-description">{overall?.solution || ""}</p>
          </div>
        </div>

        {/* Generate report */}
        <div className="report-card report-actions">
          <div className="action-icon">
            <FileText size={28} />
          </div>

          <h2>Generate Report</h2>

          <p>
            Download a PDF with statistics, trend charts, ML analysis,
            recommended actions and the latest camera sample for the selected
            period.
          </p>

          <button
            className="generate-report-btn"
            type="button"
            onClick={() =>
              download(
                "pdf",
                `/reports/pdf?hours=${hours}`,
                "water-quality-report.pdf"
              )
            }
            disabled={!!busy || !report}
          >
            <Download size={18} />
            {busy === "pdf" ? "Generating..." : "Generate PDF Report"}
          </button>

          <button
            className="generate-report-btn secondary"
            type="button"
            onClick={() =>
              download(
                "csv",
                `/reports/export.csv?hours=${hours}`,
                "sensor-readings.csv"
              )
            }
            disabled={!!busy || !report}
          >
            <FileSpreadsheet size={18} />
            {busy === "csv" ? "Exporting..." : "Export Data (CSV)"}
          </button>

          {downloadError && (
            <p className="form-error" style={{ marginTop: 14 }}>
              {downloadError}
            </p>
          )}

          <div className="report-note">
            <Brain size={17} />
            <span>
              Report data is generated from the sensor readings in the period
              you selected above.
            </span>
          </div>
        </div>
      </div>
    </div>
  );
};

export default Reports;
