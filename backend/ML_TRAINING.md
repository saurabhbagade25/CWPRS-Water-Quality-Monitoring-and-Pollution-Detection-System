# CWPRS Random Forest training data

## What the model predicts

The trained Random Forest predicts one overall class from the five sensor readings. Each sensor's displayed class is calculated independently from that device's saved sensor ranges. The current model features are the pH, turbidity, TDS, and DS18B20 class IDs (0–4), plus either the calibrated MQ-136 class ID or the raw MQ-136 response. When MQ-136 has no calibrated ranges, the overall result is marked provisional.

Camera labels are not inputs to this model. Camera analysis remains a separate computer-vision feature.

## CSV format

Download the header-only `frontend/public/water-quality-training-template.csv` or create a UTF-8 CSV with these columns:

```csv
ph,turbidity,tds,temperature,mq136,overall_class,is_demo
```

`is_demo` is optional. If present, use `false` for real readings; rows marked `true`, `1`, `yes`, or `demo` are rejected. Sensor values must be finite numbers. pH must be 0–14; turbidity, TDS, and MQ-136 response must be non-negative. Use the units from the connected device configuration.

Use exactly one of these verified `overall_class` values for every row:

- `Good`
- `Moderate`
- `Warning`
- `Poor`
- `Critical_or_Verification_Required`

Provide at least 20 real readings for **each** overall class (100 rows minimum). More labeled readings, collected across the expected operating conditions and balanced across classes, are preferable. Evaluation uses stratified five-fold cross-validation; the reported metrics estimate performance on this dataset and do not certify water safety.

## Ground-truth labels

The pH, turbidity, TDS, temperature, and MQ-136 ranges define only each sensor's independent class. They do not define how combinations map to an overall result. Assign `overall_class` from an approved expert or lab-verified labeling process. Do not infer or generate those targets from the sensor ranges, demo fixtures, or uncalibrated camera images.

## Train, inspect, and update

An Admin selects a device at **Admin → Overall Random Forest**, uploads the CSV, and reviews the cross-validation metrics and version history. The API rejects incomplete class coverage, demo rows, malformed values, and undersized classes. It stores a hash-verified copy of the source CSV and serialized estimator with an immutable version record.

Changing sensor ranges retrains from the active version's saved CSV before committing new ranges. If validation or retraining fails, the current ranges and active model stay in place. New device readings use the active version; prior prediction history keeps the model version used at the time.

The current local database contains six demo readings and no active model version. Supply a real labeled CSV before the site can show live overall Random Forest predictions.
