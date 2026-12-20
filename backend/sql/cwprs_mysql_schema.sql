-- =====================================================================
-- Integrated Water Quality and Pollution Detection System (CWPRS)
-- MySQL 8.x Production Schema
-- =====================================================================

CREATE DATABASE IF NOT EXISTS water_quality_db
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE water_quality_db;

-- ---------------------------------------------------------------------
-- 1. USERS & OPERATORS
-- ---------------------------------------------------------------------
CREATE TABLE users (
  id            INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name          VARCHAR(100)  NOT NULL,
  email         VARCHAR(150)  NOT NULL UNIQUE,
  password_hash VARCHAR(255)  NOT NULL,
  role          ENUM('ADMIN', 'OPERATOR', 'VIEWER') NOT NULL DEFAULT 'OPERATOR',
  created_at    TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at    TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- 2. MONITORING STATIONS / IOT NODES
-- Stores telemetry station identity and geographic deployment coordinates
-- ---------------------------------------------------------------------
CREATE TABLE monitoring_nodes (
  id            INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  node_uid      VARCHAR(50)   NOT NULL UNIQUE, -- e.g., 'CWPRS-STATION-01'
  name          VARCHAR(100)  NOT NULL,        -- e.g., 'Khadakwasla Basin North'
  latitude      DECIMAL(9,6)  NOT NULL,
  longitude     DECIMAL(9,6)  NOT NULL,
  is_active     BOOLEAN       NOT NULL DEFAULT TRUE,
  created_at    TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_node_lat CHECK (latitude  BETWEEN -90  AND 90),
  CONSTRAINT chk_node_lon CHECK (longitude BETWEEN -180 AND 180)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- 3. SENSOR READINGS
-- Primary telemetry table capturing water probe measurements and edge status
-- ---------------------------------------------------------------------
CREATE TABLE sensor_readings (
  id                BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  node_id           INT UNSIGNED     NOT NULL,
  user_id           INT UNSIGNED     NULL,        -- Operator ID if manually logged; NULL for automated ESP32 packets
  timestamp         TIMESTAMP        NOT NULL DEFAULT CURRENT_TIMESTAMP,
  ph                DECIMAL(4,2)     NOT NULL,    -- 0.00 to 14.00
  turbidity         DECIMAL(7,2)     NOT NULL,    -- NTU
  tds               DECIMAL(8,2)     NOT NULL,    -- ppm
  temperature       DECIMAL(5,2)     NOT NULL,    -- °C
  dissolved_oxygen  DECIMAL(5,2)     NULL,        -- mg/L (Crucial CWPRS aquatic metric)
  mq136             DECIMAL(8,4)     NOT NULL,    -- Gas / H2S detection index
  battery_voltage   DECIMAL(4,2)     NULL,        -- Solar/LiPo monitoring (e.g., 3.70V - 4.20V)
  CONSTRAINT fk_sr_node FOREIGN KEY (node_id) REFERENCES monitoring_nodes(id) ON DELETE CASCADE,
  CONSTRAINT fk_sr_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL,
  CONSTRAINT chk_ph   CHECK (ph BETWEEN 0 AND 14),
  CONSTRAINT chk_turb CHECK (turbidity >= 0),
  CONSTRAINT chk_tds  CHECK (tds >= 0),
  CONSTRAINT chk_do   CHECK (dissolved_oxygen IS NULL OR dissolved_oxygen >= 0)
) ENGINE=InnoDB;

-- Composite indexes for time-series charts and range queries in FastAPI
CREATE INDEX idx_sr_node_timestamp ON sensor_readings (node_id, timestamp DESC);
CREATE INDEX idx_sr_timestamp      ON sensor_readings (timestamp);

-- ---------------------------------------------------------------------
-- 4. CAMERA IMAGES & EDGE VISION INFERENCE
-- Stores captured camera frames and YOLOv8 object detection outputs
-- ---------------------------------------------------------------------
CREATE TABLE camera_images (
  id                BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  node_id           INT UNSIGNED    NOT NULL,
  sensor_reading_id BIGINT UNSIGNED NULL,        -- Associates snapshot with exact sensor spike
  image_url         VARCHAR(500)    NOT NULL,    -- Cloud/Local storage URL
  detected_objects  JSON            NULL,        -- e.g., [{"label": "plastic_debris", "confidence": 0.91, "box": [x1,y1,x2,y2]}]
  timestamp         TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_ci_node    FOREIGN KEY (node_id) REFERENCES monitoring_nodes(id) ON DELETE CASCADE,
  CONSTRAINT fk_ci_reading FOREIGN KEY (sensor_reading_id) REFERENCES sensor_readings(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE INDEX idx_ci_node_timestamp ON camera_images (node_id, timestamp DESC);
CREATE INDEX idx_ci_reading        ON camera_images (sensor_reading_id);

-- ---------------------------------------------------------------------
-- 5. ML PREDICTIONS (Water Quality Index & Anomaly Detection)
-- ---------------------------------------------------------------------
CREATE TABLE ml_predictions (
  id                 BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  sensor_reading_id  BIGINT UNSIGNED NOT NULL,
  prediction         VARCHAR(100)    NOT NULL,   -- e.g., 'Potable', 'Unsafe', 'Industrial Runoff'
  confidence         DECIMAL(5,4)    NOT NULL,   -- 0.0000 to 1.0000
  pollution_detected BOOLEAN         NOT NULL DEFAULT FALSE,
  pollution_type     VARCHAR(100)    NULL,
  issue              TEXT            NULL,
  solution           TEXT            NULL,
  timestamp          TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_mlp_reading FOREIGN KEY (sensor_reading_id) 
    REFERENCES sensor_readings(id) ON DELETE CASCADE,
  CONSTRAINT chk_conf CHECK (confidence BETWEEN 0 AND 1)
) ENGINE=InnoDB;

CREATE INDEX idx_mlp_reading   ON ml_predictions (sensor_reading_id);
CREATE INDEX idx_mlp_pollution ON ml_predictions (pollution_detected, timestamp DESC);

-- ---------------------------------------------------------------------
-- 6. SYSTEM ALERTS
-- Real-time threshold breaches displayed on dashboard banners/notifications
-- ---------------------------------------------------------------------
CREATE TABLE alerts (
  id                BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  node_id           INT UNSIGNED    NOT NULL,
  sensor_reading_id BIGINT UNSIGNED NULL,
  severity          ENUM('LOW', 'MEDIUM', 'HIGH', 'CRITICAL') NOT NULL DEFAULT 'MEDIUM',
  parameter_name    VARCHAR(50)     NOT NULL,   -- e.g., 'ph', 'turbidity', 'mq136'
  trigger_value     DECIMAL(10,2)   NOT NULL,
  threshold_limit   DECIMAL(10,2)   NOT NULL,
  status            ENUM('ACTIVE', 'ACKNOWLEDGED', 'RESOLVED') NOT NULL DEFAULT 'ACTIVE',
  created_at        TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP,
  resolved_at       TIMESTAMP       NULL,
  CONSTRAINT fk_alert_node    FOREIGN KEY (node_id) REFERENCES monitoring_nodes(id) ON DELETE CASCADE,
  CONSTRAINT fk_alert_reading FOREIGN KEY (sensor_reading_id) REFERENCES sensor_readings(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE INDEX idx_alerts_active ON alerts (status, severity, created_at DESC);

-- ---------------------------------------------------------------------
-- 7. REPORT VIEW
-- Consolidates data for PDF generation, Leaflet map popups, and React tables
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_water_quality_reports AS
SELECT
  sr.id AS reading_id,
  n.node_uid,
  n.name AS station_name,
  n.latitude,
  n.longitude,
  sr.timestamp,
  sr.ph,
  sr.turbidity,
  sr.tds,
  sr.temperature,
  sr.dissolved_oxygen,
  sr.mq136,
  sr.battery_voltage,
  ci.image_url,
  ci.detected_objects,
  mp.prediction,
  mp.confidence,
  mp.pollution_detected,
  mp.pollution_type,
  mp.issue,
  mp.solution
FROM sensor_readings sr
JOIN monitoring_nodes n       ON n.id = sr.node_id
LEFT JOIN camera_images ci    ON ci.sensor_reading_id = sr.id
LEFT JOIN ml_predictions mp   ON mp.sensor_reading_id = sr.id;

-- ---------------------------------------------------------------------
-- SEED DATA FOR TESTING
-- ---------------------------------------------------------------------
INSERT INTO monitoring_nodes (node_uid, name, latitude, longitude) 
VALUES ('CWPRS-NODE-01', 'Khadakwasla Dam Basin', 18.441600, 73.762900);

INSERT INTO sensor_readings (node_id, timestamp, ph, turbidity, tds, temperature, dissolved_oxygen, mq136, battery_voltage)
VALUES (1, '2026-10-08 10:00:00', 7.20, 3.40, 260.00, 24.50, 6.80, 0.3500, 4.12);

INSERT INTO camera_images (node_id, sensor_reading_id, image_url, detected_objects)
VALUES (1, 1, 'https://storage.googleapis.com/cwprs-bucket/snapshots/sample_01.jpg', '{"status": "clear", "detections": []}');

INSERT INTO ml_predictions (sensor_reading_id, prediction, confidence, pollution_detected, pollution_type, issue, solution)
VALUES (1, 'Safe Drinking Water Baseline', 0.9650, FALSE, NULL, 'None detected', 'Normal automated monitoring cycle');