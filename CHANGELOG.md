# Changelog

## Unreleased

- Normalize ACC telemetry into canonical units and report channel coverage and timeline warnings.
- Calculate suspension travel percentiles from the native-rate channel instead of the 20 Hz analysis grid.
- Report upper and lower bumpstop ride signals separately and calculate total contact as their union.
  This avoids treating `BUMPSTOP_FORCE` as the sole contact indicator and accommodates car-dependent
  differences in which ride signal is active.