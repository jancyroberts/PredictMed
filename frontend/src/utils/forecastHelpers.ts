import type { ForecastTrendDirection } from '../types/api'

export const WARNING_CODE_DESCRIPTIONS: Record<string, string> = {
  EARLY_CKD_90D_LIMITED_SUPPORT_WIDE_INTERVAL:
    'Early-CKD (G1–G2) observations are sparse at the 90-day horizon; conformal intervals are intentionally wider and showed mild under-coverage in synthetic testing.',
  ACTIVE_AKI_WINDOW_INPUT:
    'Index observation falls inside an acute kidney injury (AKI) window; routine outpatient models cannot reliably predict acute renal recovery trajectories.',
  PRIOR_AKI_OR_FLUCTUATING_TRAJECTORY:
    'Patient has prior AKI history or an earlier >=10% eGFR drop-and-recovery trajectory; uncertainty may be elevated relative to steady chronic decline.',
  EXTREME_EGFR_TRAJECTORY_OR_CHANGE:
    'Large historical or predicted eGFR shift detected (>25–30 mL/min/1.73 m²); point error can be high on abrupt kidney-function jumps.',
  PREDICTION_INTERVAL_PHYSIOLOGICAL_CLIPPED:
    'Interval bound intersected the physiological eGFR domain [1.0, 150.0] mL/min/1.73 m² and was constrained cleanly to stay within valid range.',
  UNSUPPORTED_CALIBRATION_STRATUM:
    'No calibrated conformal stratum matched this patient range; prediction bounds were omitted rather than invented.',
  POINT_FORECAST_CLIPPED_TO_BOUNDS:
    'Raw extrapolated eGFR change was constrained to physiological limits [1.0, 150.0] mL/min/1.73 m².',
}

export function describeForecastWarning(code: string): string {
  return (
    WARNING_CODE_DESCRIPTIONS[code] ??
    'Review data-quality and calibration limitations returned by the forecasting service.'
  )
}

export function formatSignedEgfrDelta(delta: number): string {
  const sign = delta > 0 ? '+' : ''
  return `${sign}${delta.toFixed(2)} mL/min/1.73 m²`
}

export function trendLabel(trend: ForecastTrendDirection): string {
  switch (trend) {
    case 'worsening':
      return 'WORSENING'
    case 'improving':
      return 'IMPROVING'
    case 'stable':
      return 'STABLE'
  }
}

export function trendBadgeClass(trend: ForecastTrendDirection): string {
  switch (trend) {
    case 'worsening':
      return 'bg-rose-100 text-rose-800 ring-1 ring-rose-300'
    case 'improving':
      return 'bg-emerald-100 text-emerald-800 ring-1 ring-emerald-300'
    case 'stable':
      return 'bg-sky-100 text-sky-800 ring-1 ring-sky-300'
  }
}
