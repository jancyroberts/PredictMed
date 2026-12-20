import { useEffect, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Info,
  Loader2,
  ShieldAlert,
  TrendingUp,
} from 'lucide-react'

import {
  fetchEgfrForecast,
  fetchForecastHealth,
  fetchForecastModels,
} from '../services/forecastService'
import { ApiClientError } from '../services/api'
import type {
  ForecastCoverageMode,
  ForecastHealthResponse,
  ForecastHorizon,
  ForecastIntervalLevel,
  ForecastModelsResponse,
  ForecastResponse,
  V11PatientSummary,
} from '../types/api'
import {
  describeForecastWarning,
  formatSignedEgfrDelta,
  trendBadgeClass,
  trendLabel,
} from '../utils/forecastHelpers'
import { formatDateOnly, formatDateTime } from '../utils/formatters'
import {
  LongitudinalEgfrForecastChart,
  type HistoricalEgfrPoint,
} from './charts/LongitudinalEgfrForecastChart'

interface LongitudinalEgfrForecastSectionProps {
  selectedPatientId?: string
  onSelectedPatientChange?: (patientId: string) => void
  patients?: V11PatientSummary[]
  historicalPoints?: HistoricalEgfrPoint[]
}

export function LongitudinalEgfrForecastSection({
  selectedPatientId: controlledPatientId,
  onSelectedPatientChange,
  patients = [],
  historicalPoints,
}: LongitudinalEgfrForecastSectionProps) {
  const [internalPatientId, setInternalPatientId] = useState('')
  const [horizon, setHorizon] = useState<ForecastHorizon>('180d')
  const [intervalLevel, setIntervalLevel] = useState<ForecastIntervalLevel>(90)
  const [coverageMode, setCoverageMode] = useState<ForecastCoverageMode>(
    'patient_weighted_marginal',
  )

  const [healthInfo, setHealthInfo] = useState<ForecastHealthResponse | null>(null)
  const [modelsInfo, setModelsInfo] = useState<ForecastModelsResponse | null>(null)
  const [serviceUnavailableMsg, setServiceUnavailableMsg] = useState<string | null>(null)

  const [forecast, setForecast] = useState<ForecastResponse | null>(null)
  const [loadingForecast, setLoadingForecast] = useState(false)
  const [forecastError, setForecastError] = useState<{
    code: string
    message: string
    status: number | null
  } | null>(null)

  const effectivePatientId =
    controlledPatientId !== undefined && controlledPatientId !== ''
      ? controlledPatientId
      : internalPatientId || patients[0]?.patient_id || ''

  // Check packaged Module 13 model health & metadata once at mount
  useEffect(() => {
    const controller = new AbortController()
    let active = true

    async function loadMeta() {
      try {
        const [health, models] = await Promise.all([
          fetchForecastHealth(controller.signal),
          fetchForecastModels(controller.signal),
        ])
        if (!active) return
        setHealthInfo(health)
        setModelsInfo(models)
        if (!health.models_ready) {
          setServiceUnavailableMsg(
            health.detail || 'eGFR forecasting models are not ready.',
          )
        } else {
          setServiceUnavailableMsg(null)
        }
      } catch (err) {
        if (!active || controller.signal.aborted) return
        const apiErr = err instanceof ApiClientError ? err : null
        setServiceUnavailableMsg(
          apiErr?.message ?? 'Unable to verify eGFR forecasting service status.',
        )
      }
    }

    void loadMeta()
    return () => {
      active = false
      controller.abort()
    }
  }, [])

  // Fetch backend eGFR forecast automatically whenever service is ready and patient, horizon, interval, or mode changes
  useEffect(() => {
    if (!effectivePatientId || !healthInfo?.models_ready || serviceUnavailableMsg) {
      return
    }

    const controller = new AbortController()
    let active = true

    async function runForecast() {
      setLoadingForecast(true)
      setForecastError(null)
      try {
        const resp = await fetchEgfrForecast(
          {
            patient_ref: effectivePatientId,
            horizon,
            interval_level: intervalLevel,
            coverage_mode: coverageMode,
          },
          controller.signal,
        )
        if (!active) return
        setForecast(resp)
        setForecastError(null)
      } catch (err) {
        if (!active || controller.signal.aborted) return
        setForecast(null)
        if (err instanceof ApiClientError) {
          setForecastError({
            code: err.code,
            message: err.message,
            status: err.status,
          })
        } else {
          setForecastError({
            code: 'REQUEST_FAILED',
            message: err instanceof Error ? err.message : 'Unable to generate eGFR forecast.',
            status: null,
          })
        }
      } finally {
        if (active) {
          setLoadingForecast(false)
        }
      }
    }

    void runForecast()

    return () => {
      active = false
      controller.abort()
    }
  }, [effectivePatientId, horizon, intervalLevel, coverageMode, healthInfo, serviceUnavailableMsg])

  const displayedForecast = effectivePatientId ? forecast : null
  const displayedForecastError = effectivePatientId ? forecastError : null
  const selectedModelMeta = modelsInfo?.models[horizon] ?? null

  return (
    <section
      aria-labelledby="longitudinal-egfr-forecast-heading"
      className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs"
    >
      {/* Header & Status Badges */}
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-100 pb-4">
        <div className="max-w-3xl">
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-teal-50 text-teal-700 ring-1 ring-teal-200">
              <TrendingUp className="h-4 w-4" />
            </div>
            <h2
              id="longitudinal-egfr-forecast-heading"
              className="text-base font-bold text-slate-900"
            >
              Longitudinal eGFR Forecast
            </h2>
            <span className="rounded-full bg-teal-50 px-2.5 py-0.5 text-[11px] font-semibold text-teal-800 ring-1 ring-teal-200">
              Module 13 · Continuous eGFR ({horizon === '180d' ? '180d Primary' : '90d Secondary'})
            </span>
            <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 text-[11px] font-bold tracking-wide text-amber-900 uppercase">
              <AlertTriangle className="h-3 w-3" />
              SYNTHETIC_DATA_VALIDATION_ONLY
            </span>
          </div>
          <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
            Independent continuous future outpatient eGFR forecast (mL/min/1.73 m²) generated by the
            Module 13 residual-delta HistGradientBoosting service with conformal prediction
            intervals. Separate from Module 11 CKD deterioration risk probability.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-[11px]">
          {healthInfo?.models_ready ? (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1 font-semibold text-emerald-800 ring-1 ring-emerald-200">
              <CheckCircle2 className="h-3.5 w-3.5" />
              Forecast Models Verified ({healthInfo.model_version})
            </span>
          ) : serviceUnavailableMsg ? (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-rose-50 px-3 py-1 font-semibold text-rose-800 ring-1 ring-rose-200">
              <ShieldAlert className="h-3.5 w-3.5" />
              Forecast Models Unavailable
            </span>
          ) : null}
        </div>
      </div>

      {/* Controls Bar */}
      <div className="mt-5 grid grid-cols-1 gap-3 rounded-lg border border-slate-200 bg-slate-50/70 p-4 lg:grid-cols-12 lg:items-end">
        <div className="lg:col-span-4">
          <label
            htmlFor="forecast-patient-select"
            className="block text-[11px] font-bold tracking-wide text-slate-600 uppercase"
          >
            Selected Patient
          </label>
          {patients.length > 0 ? (
            <select
              id="forecast-patient-select"
              aria-label="Select patient for eGFR forecast"
              value={effectivePatientId}
              onChange={(e) => {
                const nextId = e.target.value
                setInternalPatientId(nextId)
                onSelectedPatientChange?.(nextId)
              }}
              className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-900 focus:border-teal-600 focus:outline-none"
            >
              {patients.map((p) => (
                <option key={p.patient_id} value={p.patient_id}>
                  {p.patient_id}
                  {p.patient_name ? ` — ${p.patient_name}` : ''} (
                  {p.confirmed_ckd_stage ?? 'Stage Unconfirmed'}
                  {p.latest_egfr !== null ? ` · eGFR ${p.latest_egfr}` : ''})
                </option>
              ))}
            </select>
          ) : (
            <input
              id="forecast-patient-select"
              type="text"
              aria-label="Patient reference for eGFR forecast"
              value={effectivePatientId}
              onChange={(e) => {
                setInternalPatientId(e.target.value)
                onSelectedPatientChange?.(e.target.value)
              }}
              placeholder="Enter patient ID (e.g. PAT000005)"
              className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-900 focus:border-teal-600 focus:outline-none"
            />
          )}
        </div>

        <div className="lg:col-span-3">
          <span className="block text-[11px] font-bold tracking-wide text-slate-600 uppercase">
            Forecast Horizon
          </span>
          <div className="mt-1.5 grid grid-cols-2 gap-1.5" role="group" aria-label="Forecast Horizon">
            {(['180d', '90d'] as const).map((h) => (
              <button
                key={h}
                type="button"
                onClick={() => setHorizon(h)}
                aria-pressed={horizon === h}
                className={`rounded-lg px-2.5 py-2 text-xs font-semibold transition ${
                  horizon === h
                    ? 'bg-teal-700 text-white shadow-xs'
                    : 'border border-slate-300 bg-white text-slate-700 hover:bg-slate-100'
                }`}
              >
                {h === '180d' ? '180 Days (Primary)' : '90 Days'}
              </button>
            ))}
          </div>
        </div>

        <div className="lg:col-span-2">
          <label
            htmlFor="forecast-interval-select"
            className="block text-[11px] font-bold tracking-wide text-slate-600 uppercase"
          >
            Prediction Interval
          </label>
          <select
            id="forecast-interval-select"
            aria-label="Select prediction interval level"
            value={intervalLevel}
            onChange={(e) =>
              setIntervalLevel(Number(e.target.value) as ForecastIntervalLevel)
            }
            className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-900 focus:border-teal-600 focus:outline-none"
          >
            <option value={80}>80% Interval</option>
            <option value={90}>90% Interval</option>
            <option value={95}>95% Interval</option>
          </select>
        </div>

        <div className="lg:col-span-3">
          <label
            htmlFor="forecast-coverage-mode"
            className="block text-[11px] font-bold tracking-wide text-slate-600 uppercase"
          >
            Coverage Interpretation
          </label>
          <select
            id="forecast-coverage-mode"
            aria-label="Select conformal coverage mode"
            value={coverageMode}
            onChange={(e) => setCoverageMode(e.target.value as ForecastCoverageMode)}
            className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-900 focus:border-teal-600 focus:outline-none"
          >
            <option value="patient_weighted_marginal">Patient-Weighted Marginal</option>
            <option value="patient_max_simultaneous">Simultaneous Trajectory</option>
          </select>
        </div>
      </div>

      {/* State Display: Model Unavailable / Loading / Blocked Error / Results */}
      {serviceUnavailableMsg && !displayedForecast ? (
        <div
          role="alert"
          className="mt-5 rounded-xl border border-rose-200 bg-rose-50 p-4 text-xs text-rose-900"
        >
          <p className="font-bold">Forecasting Service Unavailable</p>
          <p className="mt-1">{serviceUnavailableMsg}</p>
        </div>
      ) : !effectivePatientId ? (
        <div className="mt-5 rounded-xl border border-dashed border-slate-300 bg-slate-50/70 p-6 text-center text-xs text-slate-600">
          Select an eligible Dataset v1.1 patient to load their Module 13 longitudinal eGFR forecast.
        </div>
      ) : loadingForecast ? (
        <div
          role="status"
          className="mt-5 flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 p-5 text-xs text-slate-700"
        >
          <Loader2 className="h-4 w-4 animate-spin text-teal-700" />
          <span>
            Generating {horizon} eGFR forecast ({intervalLevel}% prediction interval) for{' '}
            {effectivePatientId}...
          </span>
        </div>
      ) : displayedForecastError ? (
        <div
          role="alert"
          className="mt-5 rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-950"
        >
          <div className="flex flex-wrap items-center gap-2">
            <ShieldAlert className="h-4 w-4 shrink-0 text-amber-800" />
            <span className="font-bold">
              Forecast Blocked / Ineligible ({displayedForecastError.code})
            </span>
            {displayedForecastError.status !== null ? (
              <span className="rounded bg-amber-200/70 px-1.5 py-0.5 font-mono text-[10px]">
                HTTP {displayedForecastError.status}
              </span>
            ) : null}
          </div>
          <p className="mt-1.5 leading-relaxed">{displayedForecastError.message}</p>
        </div>
      ) : displayedForecast ? (
        <div className="mt-5 space-y-5">
          {/* Observed vs. Predicted Distinction Summary */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <div className="rounded-xl border border-teal-200 bg-teal-50/40 p-4">
              <p className="text-[11px] font-bold tracking-wide text-teal-900 uppercase">
                Latest Observed eGFR
              </p>
              <p className="mt-1.5 text-2xl font-extrabold text-slate-900 tabular-nums">
                {displayedForecast.latest_observed_egfr.toFixed(1)}{' '}
                <span className="text-xs font-semibold text-slate-500">mL/min/1.73 m²</span>
              </p>
              <p className="mt-1 text-[11px] text-slate-600">
                Measured index date: {formatDateOnly(displayedForecast.index_date)}
              </p>
            </div>

            <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4">
              <p className="text-[11px] font-bold tracking-wide text-slate-600 uppercase">
                Confirmed Persistent CKD Stage
              </p>
              <p className="mt-1.5 text-2xl font-extrabold text-slate-900">
                {displayedForecast.confirmed_persistent_ckd_stage ?? 'None Recorded'}
              </p>
              <p className="mt-1 text-[11px] text-slate-500">
                Historical confirmed diagnostic stage on/before index date
              </p>
            </div>

            <div className="rounded-xl border border-sky-200 bg-sky-50/50 p-4">
              <div className="flex items-center justify-between gap-2">
                <p className="text-[11px] font-bold tracking-wide text-sky-900 uppercase">
                  Predicted Future eGFR ({displayedForecast.horizon})
                </p>
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${trendBadgeClass(displayedForecast.forecast_trend)}`}
                >
                  {trendLabel(displayedForecast.forecast_trend)}
                </span>
              </div>
              <p className="mt-1.5 text-2xl font-extrabold text-sky-950 tabular-nums">
                {displayedForecast.predicted_future_egfr.toFixed(2)}{' '}
                <span className="text-xs font-semibold text-slate-500">mL/min/1.73 m²</span>
              </p>
              <p className="mt-1 text-[11px] text-slate-700">
                Predicted change:{' '}
                <strong>{formatSignedEgfrDelta(displayedForecast.predicted_egfr_change)}</strong> ·
                Target: {formatDateOnly(displayedForecast.forecast_target_date)}
              </p>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <p className="text-[11px] font-bold tracking-wide text-slate-600 uppercase">
                Predicted Future G Category
              </p>
              <p className="mt-1.5 text-2xl font-extrabold text-slate-900">
                {displayedForecast.predicted_ckd_g_category}{' '}
                <span className="text-xs font-medium text-slate-500">(Forecasted)</span>
              </p>
              <p className="mt-1 text-[11px] leading-snug text-amber-800">
                {displayedForecast.predicted_ckd_g_category_note}
              </p>
            </div>
          </div>

          {/* Conformal Prediction Interval & Trend Metadata */}
          <div className="grid grid-cols-1 gap-4 rounded-xl border border-slate-200 bg-slate-50/70 p-4 lg:grid-cols-2">
            <div>
              <p className="text-xs font-bold text-slate-900">
                {displayedForecast.prediction_interval_nominal_level}% Conformal Prediction Interval
              </p>
              {displayedForecast.lower_prediction_bound !== null &&
              displayedForecast.upper_prediction_bound !== null ? (
                <p className="mt-1 text-base font-bold text-slate-900 tabular-nums">
                  [{displayedForecast.lower_prediction_bound.toFixed(2)},{' '}
                  {displayedForecast.upper_prediction_bound.toFixed(2)}] mL/min/1.73 m²{' '}
                  <span className="text-xs font-medium text-slate-500">
                    (width {displayedForecast.prediction_interval_width?.toFixed(2)})
                  </span>
                </p>
              ) : (
                <p className="mt-1 text-xs font-semibold text-amber-800">
                  Interval bounds omitted (unsupported calibration stratum).
                </p>
              )}
              <p className="mt-1.5 text-[11px] leading-relaxed text-slate-600">
                {displayedForecast.interval_calibration_metadata.coverage_interpretation}
              </p>
            </div>

            <div className="space-y-1 text-[11px] text-slate-600">
              <p>
                <span className="font-semibold text-slate-800">Patient Reference:</span>{' '}
                <span className="font-mono">{displayedForecast.patient_ref}</span> ·{' '}
                <span className="font-semibold text-slate-800">Status:</span>{' '}
                {displayedForecast.data_quality_and_eligibility_status}
              </p>
              <p>
                <span className="font-semibold text-slate-800">Model:</span>{' '}
                <span className="font-mono">{displayedForecast.model_name}</span> (
                {displayedForecast.model_version})
                {selectedModelMeta
                  ? ` · ${selectedModelMeta.feature_count} causal features`
                  : ''}
              </p>
              <p>
                <span className="font-semibold text-slate-800">Calibration Stratum:</span>{' '}
                {displayedForecast.interval_calibration_metadata.calibration_stratum} (
                {displayedForecast.interval_calibration_metadata.stratum_calibration_patients ??
                  'N/A'}{' '}
                calibration patients) ·{' '}
                <span className="font-semibold text-slate-800">Generated:</span>{' '}
                {formatDateTime(displayedForecast.forecast_generated_at)}
              </p>
              <p className="text-slate-500">{displayedForecast.trend_band_note}</p>
            </div>
          </div>

          {/* Chart */}
          <LongitudinalEgfrForecastChart
            forecast={displayedForecast}
            historicalPoints={historicalPoints}
          />

          {/* Warnings & Limitations */}
          {displayedForecast.warning_codes.length > 0 ||
          displayedForecast.limitation_notes.length > 0 ? (
            <div
              role="region"
              aria-label="Forecast warning codes and limitations"
              className="rounded-xl border border-amber-200 bg-amber-50/70 p-4 text-xs text-amber-950"
            >
              <div className="flex items-center gap-2 font-bold">
                <AlertTriangle className="h-4 w-4 text-amber-800" />
                <span>Forecast Warnings &amp; Uncertainty Notices</span>
              </div>
              {displayedForecast.warning_codes.length > 0 ? (
                <ul className="mt-2 space-y-1.5">
                  {displayedForecast.warning_codes.map((code) => (
                    <li key={code} className="leading-relaxed">
                      <span className="mr-1.5 rounded bg-amber-200/80 px-1.5 py-0.5 font-mono text-[10px] font-bold text-amber-950">
                        {code}
                      </span>
                      <span>{describeForecastWarning(code)}</span>
                    </li>
                  ))}
                </ul>
              ) : null}
              {displayedForecast.limitation_notes.length > 0 ? (
                <ul className="mt-2 list-disc space-y-0.5 pl-4 text-[11px] text-amber-900">
                  {displayedForecast.limitation_notes.map((note, idx) => (
                    <li key={idx}>{note}</li>
                  ))}
                </ul>
              ) : null}
            </div>
          ) : null}

          {/* Mandatory Clinical & Synthetic Data Safety Disclaimer */}
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs leading-relaxed text-slate-600">
            <div className="flex flex-wrap items-center gap-2 font-bold text-slate-800">
              <Info className="h-4 w-4 text-slate-600" />
              <span>
                {displayedForecast.status} — {displayedForecast.clinical_validation_status} —{' '}
                {displayedForecast.clinical_approval_status}
              </span>
            </div>
            <p className="mt-1.5">
              Forecasted future eGFR values and derived G categories are statistical estimates from
              synthetic longitudinal data, not guaranteed outcomes, observed laboratory measurements,
              or confirmed persistent CKD diagnoses. Prediction intervals quantify historical OOF
              uncertainty under synthetic assumptions and are not approved for clinical
              decision-making.
            </p>
          </div>
        </div>
      ) : null}
    </section>
  )
}
