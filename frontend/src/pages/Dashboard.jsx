import SensorCard from "../components/dashboard/SensorCard";
import WaterQualityStatus from "../components/dashboard/WaterQualityStatus";
import { useApi } from "../hooks/useApi";

const Dashboard = () => {
  const { data, error, loading } = useApi("/sensors/latest", 10000);

  return (
    <div className="dashboard">
      <div className="page-header">
        <div>
          <h1>Water Quality Dashboard</h1>
          <p>Real-time monitoring of water quality parameters</p>
        </div>

        <div className="connection-status">
          {error ? "● Offline" : data?.is_demo ? "● Demo data" : "● Online"}
        </div>
      </div>

      {data?.is_demo && (
        <div className="demo-notice" role="status">
          Synthetic demo readings are shown. Connect and calibrate a real device before using measurements operationally.
        </div>
      )}

      {loading && <p className="page-message">Loading sensor data...</p>}
      {error && <p className="page-message error">{error}</p>}

      {data && (
        <>
          <WaterQualityStatus status={data.overall_status} score={data.score} />

          <div className="sensor-grid">
            {data.sensors.map((sensor) => (
              <SensorCard
                key={sensor.name}
                name={sensor.name}
                value={sensor.value}
                unit={sensor.unit}
                status={sensor.status}
              />
            ))}
          </div>
        </>
      )}
    </div>
  );
};

export default Dashboard;
