# Forecast Uncertainty

## Method

Forecast uncertainty is estimated using chronological rolling-origin absolute
residual calibration. The method uses a nominal 90% finite-sample conformal
quantile, calculated separately for each metric and forecast horizon.

## Temporal Leakage Prevention

For each historical forecast origin, the calibration process uses only records
available at or before that origin. It fits the trend using that historical
prefix and compares the resulting prediction with a later observation at the
requested horizon. Future observations are never used to fit that origin's
forecast.

## Calibration Requirements

A metric and horizon require at least five chronological calibration errors.
When sufficient errors exist, the finite-sample quantile of their absolute
residuals determines the interval radius.

When calibration history is insufficient, lower and upper bounds are omitted
and the response reports `insufficient_calibration_history`. Point forecasts
remain available.

Bounds are constrained to each metric's valid domain and must be finite and
ordered around the point prediction.

## Assumptions and Limitations

The nominal 90% coverage is an empirical calibration target, not a guarantee
of future coverage. The method assumes historical forecast errors are
reasonably representative of future errors. Serial correlation, changing
network conditions, and limited historical data can reduce calibration
reliability.

Calibration is metric-specific and horizon-specific. A metric may therefore
have an interval at one horizon and no interval at another.

## Evaluation

Deterministic tests cover:
- Sparse history with point forecasts but no uncertainty bounds.
- Chronological calibration with sufficient history.
- Insufficient calibration data at longer horizons.
- Finite, correctly ordered bounds within metric limits.
- Preservation of existing point forecasts.
