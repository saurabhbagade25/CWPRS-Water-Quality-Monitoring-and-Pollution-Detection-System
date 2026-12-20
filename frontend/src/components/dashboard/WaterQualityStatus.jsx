const WaterQualityStatus = ({ status = "Acceptable", score = 0 }) => {
  const normalizedScore = Number.isFinite(Number(score))
    ? Math.min(100, Math.max(0, Number(score)))
    : 0;

  return (
    <div className="water-quality">
      <div className="water-quality-copy">
        <p>Sensor rule summary</p>
        <h2>{status}</h2>
        <span>Legacy sensor thresholds · this is not the final ML classification.</span>
      </div>

      <div className="quality-score" aria-label={`Rule score ${normalizedScore}%`}>
        <div className="quality-score-label"><strong>{normalizedScore}%</strong><span>rule score</span></div>
        <div className="quality-score-track" aria-hidden="true"><span style={{ width: `${normalizedScore}%` }} /></div>
      </div>
    </div>
  );
};

export default WaterQualityStatus;
