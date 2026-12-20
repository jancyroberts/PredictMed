import { useEffect, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  Info,
  Loader2,
  Play,
  Search,
  ShieldAlert,
} from 'lucide-react'

import { useAsyncData } from '../hooks/useAsyncData'
import {
  fetchMlModels,
  fetchV11PatientFeatures,
  fetchV11Patients,
  runSyntheticPrediction,
} from '../services/mlService'
import type {
  MlModelsResponse,
  PatientMlFeaturesResponse,
  PredictionResponse,
  V11PatientListResponse,
  V11PatientSummary,
} from '../types/api'
import { formatDateTime } from '../utils/formatters'
import {
  describeHorizonRisk,
  describeThresholdComparison,
  formatProbabilityPercent,
  mapTierToUserRiskCategory,
  riskCategoryBadgeClass,
} from '../utils/riskMapping'
import { FutureRiskHorizonChart } from './charts/FutureRiskHorizonChart'
import { ExplainableAiPanel } from './ExplainableAiPanel'

export interface CkdModelPredictionsSectionProps {
  selectedPatientId?: string
  onSelectedPatientChange?: (patientId: string) => void
  onV11PatientsLoaded?: (patients: V11PatientSummary[]) => void
}

export function CkdModelPredictionsSection({
  selectedPatientId: controlledPatientId,
  onSelectedPatientChange,
  onV11PatientsLoaded,
}: CkdModelPredictionsSectionProps = {}) {
  const [searchTerm, setSearchTerm] = useState('')
  const [internalSelectedPatientId, setInternalSelectedPatientId] = useState('')
  const [loading, setLoading] = useState(false)
  const [modelsInfo, setModelsInfo] = useState<MlModelsResponse | null>(null)
  const [assessment, setAssessment] = useState<{
    patientId: string
    error: string | null
    featuresInfo: PatientMlFeaturesResponse | null
    prediction: PredictionResponse | null
  }>({
    patientId: '',
    error: null,
    featuresInfo: null,
    prediction: null,
  })

  const v11ListState = useAsyncData<V11PatientListResponse>(
    (signal) =>
      fetchV11Patients(
        { limit: 500, search: searchTerm.trim() || undefined },
        signal,
      ),
    [searchTerm],
  )

  const v11Patients = v11ListState.data?.patients ?? []
  const activeSelection = controlledPatientId !== undefined ? controlledPatientId : internalSelectedPatientId
  const effectivePatientId =
    activeSelection && v11Patients.some((p) => p.patient_id === activeSelection)
      ? activeSelection
      : (v11Patients[0]?.patient_id ?? '')

  useEffect(() => {
    if (v11ListState.data?.patients) {
      onV11PatientsLoaded?.(v11ListState.data.patients)
    }
  }, [v11ListState.data?.patients, onV11PatientsLoaded])

  useEffect(() => {
    if (effectivePatientId && effectivePatientId !== controlledPatientId) {
      onSelectedPatientChange?.(effectivePatientId)
    }
  }, [effectivePatientId, controlledPatientId, onSelectedPatientChange])

  const error = assessment.patientId === effectivePatientId ? assessment.error : null
  const featuresInfo = assessment.patientId === effectivePatientId ? assessment.featuresInfo : null
  const prediction = assessment.patientId === effectivePatientId ? assessment.prediction : null

  const selectedSummary =
    v11Patients.find((p) => p.patient_id === effectivePatientId) ?? null

  async function handleRunAssessment() {
    if (!effectivePatientId) {
      return
    }
    const targetPatientId = effectivePatientId
    setLoading(true)
    setAssessment({
      patientId: targetPatientId,
      error: null,
      featuresInfo: null,
      prediction: null,
    })

    try {
      const [models, featuresResp] = await Promise.all([
        fetchMlModels(),
        fetchV11PatientFeatures(targetPatientId),
      ])
      setModelsInfo(models)
      setAssessment({
        patientId: targetPatientId,
        error: null,
        featuresInfo: featuresResp,
        prediction: null,
      })

      if (!featuresResp.eligible || !featuresResp.features) {
        return
      }

      const predResp = await runSyntheticPrediction({
        patient_ref: featuresResp.patient_ref,
        operating_mode: 'screening',
        features: featuresResp.features,
      })
      setAssessment({
        patientId: targetPatientId,
        error: null,
        featuresInfo: featuresResp,
        prediction: predResp,
      })
    } catch (err) {
      setAssessment({
        patientId: targetPatientId,
        error: err instanceof Error ? err.message : 'Unable to execute CKD risk assessment.',
        featuresInfo: null,
        prediction: null,
      })
    } finally {
      setLoading(false)
    }
  }

  const category90d = prediction
    ? mapTierToUserRiskCategory(prediction.horizon_90d.operational_risk_tier)
    : null
  const category180d = prediction
    ? mapTierToUserRiskCategory(prediction.horizon_180d.operational_risk_tier)
    : null

  return (
    <section
      aria-labelledby="ckd-risk-assessment-heading"
      className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-100 pb-4">
        <div className="max-w-3xl">
          <div className="flex flex-wrap items-center gap-2">
            <h2 id="ckd-risk-assessment-heading" className="text-base font-bold text-slate-900">
              CKD Deterioration Risk Assessment
            </h2>
            <span className="rounded-full bg-sky-50 px-2.5 py-0.5 text-[11px] font-semibold text-sky-800 ring-1 ring-sky-200">
              Dataset v1.1 Non-Test Cohort
            </span>
            <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 text-[11px] font-bold tracking-wide text-amber-900 uppercase">
              <AlertTriangle className="h-3 w-3" />
              SYNTHETIC_DATA_VALIDATION_ONLY
            </span>
          </div>
          <p className="mt-1 text-xs leading-relaxed text-slate-600">
            Select a patient from the expanded Dataset v1.1 cohort to retrieve their
            point-in-time 55-feature vector and generate calibrated 90-day and 180-day
            deterioration risk probabilities. The 20-patient development set and locked test
            split are strictly excluded.
          </p>
        </div>
      </div>

      {v11ListState.loading ? (
        <div className="mt-4 flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs text-slate-600">
          <Loader2 className="h-4 w-4 animate-spin text-sky-600" />
          <span>Loading Dataset v1.1 non-test patient cohort...</span>
        </div>
      ) : v11ListState.error ? (
        <div
          role="alert"
          className="mt-4 rounded-lg border border-rose-200 bg-rose-50 p-4 text-xs text-rose-800"
        >
          Unable to load Dataset v1.1 patient list: {v11ListState.error.message}
        </div>
      ) : (
        <div className="mt-5 space-y-5">
          <div className="grid grid-cols-1 gap-3 rounded-lg border border-slate-200 bg-slate-50/70 p-4 lg:grid-cols-12 lg:items-end">
            <div className="lg:col-span-4">
              <label
                htmlFor="v11-patient-search"
                className="block text-[11px] font-bold tracking-wide text-slate-600 uppercase"
              >
                Filter v1.1 Cohort
              </label>
              <div className="relative mt-1.5">
                <Search className="pointer-events-none absolute top-2.5 left-3 h-3.5 w-3.5 text-slate-400" />
                <input
                  id="v11-patient-search"
                  type="text"
                  value={searchTerm}
                  onChange={(e) => setSearchTerm(e.target.value)}
                  placeholder="Search ID (e.g. PAT000406) or name..."
                  className="w-full rounded-lg border border-slate-300 bg-white py-2 pr-3 pl-8 text-xs text-slate-900 placeholder:text-slate-400 focus:border-sky-600 focus:outline-none"
                />
              </div>
            </div>

            <div className="lg:col-span-6">
              <label
                htmlFor="ckd-prediction-patient-select"
                className="block text-[11px] font-bold tracking-wide text-slate-600 uppercase"
              >
                Select Patient ({v11ListState.data?.total ?? 0} Available)
              </label>
              <select
                id="ckd-prediction-patient-select"
                aria-label="Select Dataset v1.1 patient"
                value={effectivePatientId}
                onChange={(e) => {
                  const nextId = e.target.value
                  setInternalSelectedPatientId(nextId)
                  onSelectedPatientChange?.(nextId)
                  setAssessment({
                    patientId: nextId,
                    error: null,
                    featuresInfo: null,
                    prediction: null,
                  })
                }}
                disabled={loading || v11Patients.length === 0}
                className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-900 focus:border-sky-600 focus:outline-none disabled:opacity-60"
              >
                {v11Patients.length === 0 ? (
                  <option value="">No matching Dataset v1.1 patients</option>
                ) : (
                  v11Patients.map((patient) => (
                    <option key={patient.patient_id} value={patient.patient_id}>
                      {patient.patient_id}
                      {patient.patient_name ? ` — ${patient.patient_name}` : ''} (Confirmed:{' '}
                      {patient.confirmed_ckd_stage ?? 'None'}
                      {patient.latest_egfr_category &&
                      patient.latest_egfr_category !== patient.confirmed_ckd_stage
                        ? ` / eGFR Band: ${patient.latest_egfr_category}`
                        : ''}
                      {patient.latest_egfr !== null ? ` • eGFR ${patient.latest_egfr}` : ''}
                      {patient.eligible_both ? '' : ' • Ineligible'})
                    </option>
                  ))
                )}
              </select>
            </div>

            <div className="lg:col-span-2">
              <button
                type="button"
                onClick={() => void handleRunAssessment()}
                disabled={loading || !effectivePatientId}
                className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-sky-700 px-4 py-2 text-xs font-semibold text-white transition hover:bg-sky-800 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {loading ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    Running...
                  </>
                ) : (
                  <>
                    <Play className="h-3.5 w-3.5" />
                    Run Prediction
                  </>
                )}
              </button>
            </div>
          </div>

          {loading && (
            <div
              role="status"
              className="flex items-center gap-3 rounded-lg border border-sky-200 bg-sky-50/70 p-4 text-xs font-medium text-sky-900"
            >
              <Loader2 className="h-4 w-4 shrink-0 animate-spin text-sky-700" />
              <span>
                Retrieving Dataset v1.1 55-feature vector for {effectivePatientId} and executing
                90-day and 180-day XGBoost models...
              </span>
            </div>
          )}

          {error && (
            <div
              role="alert"
              className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-xs text-rose-800"
            >
              <p className="font-semibold">CKD Risk Assessment Request Failed</p>
              <p className="mt-1">{error}</p>
            </div>
          )}

          {!loading && !error && !featuresInfo && !prediction && (
            <div className="flex items-start gap-2.5 rounded-lg border border-dashed border-slate-300 bg-slate-50/60 p-4 text-xs text-slate-600">
              <Info className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
              <span>
                Choose a patient (for example <strong>PAT000014</strong>,{' '}
                <strong>PAT000406</strong>, <strong>PAT000010</strong>, or ineligible{' '}
                <strong>PAT000017</strong>) and click <strong>Run Prediction</strong> to view
                calibrated 90-day and 180-day probabilities and the horizon risk visualization.
              </span>
            </div>
          )}

          {featuresInfo && !featuresInfo.eligible && (
            <div className="rounded-xl border border-amber-300 bg-amber-50/80 p-5 text-xs text-amber-950">
              <div className="flex items-start gap-3">
                <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-700" />
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-sm font-bold text-amber-950">
                      Patient Not Eligible for CKD Deterioration Prediction
                    </h3>
                    <span className="rounded-full bg-white px-2.5 py-0.5 font-mono text-[11px] font-semibold text-amber-900 ring-1 ring-amber-300">
                      {featuresInfo.patient_id ?? effectivePatientId} ({featuresInfo.patient_ref})
                    </span>
                  </div>
                  <p className="text-xs text-amber-900">
                    CKD Diagnosis Status: <strong>{featuresInfo.ckd_diagnosis_status}</strong> •
                    Latest eGFR:{' '}
                    <strong className="tabular-nums">
                      {featuresInfo.latest_egfr !== null && featuresInfo.latest_egfr !== undefined
                        ? `${featuresInfo.latest_egfr} mL/min/1.73 m²`
                        : 'Not available'}
                    </strong>{' '}
                    • 365d eGFR Observations:{' '}
                    <strong className="tabular-nums">
                      {featuresInfo.data_summary.egfr_count_365d}
                    </strong>
                  </p>
                  <ul className="list-disc space-y-1 pl-5 text-xs text-amber-900">
                    {featuresInfo.ineligibility_reasons.map((reason) => (
                      <li key={reason}>{reason}</li>
                    ))}
                  </ul>
                  <p className="pt-1 text-[11px] text-amber-800">
                    Missing clinical data or eligibility prerequisites are never fabricated.
                    Prediction is withheld when cohort criteria are unmet.
                  </p>
                </div>
              </div>
            </div>
          )}

          {featuresInfo?.eligible && prediction && category90d && category180d && (
            <div className="space-y-5">
              {/* Patient Information Strip */}
              <div className="grid grid-cols-1 gap-3 rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-xs sm:grid-cols-2 lg:grid-cols-6">
                <div>
                  <span className="block text-[11px] font-semibold text-slate-500 uppercase">
                    Patient ID &amp; Ref
                  </span>
                  <span className="font-mono font-semibold text-slate-900">
                    {featuresInfo.patient_id ?? selectedSummary?.patient_id} ·{' '}
                    {prediction.patient_ref}
                  </span>
                </div>
                <div>
                  <span className="block text-[11px] font-semibold text-slate-500 uppercase">
                    Patient Name
                  </span>
                  <span className="font-semibold text-slate-900">
                    {featuresInfo.patient_name ??
                      selectedSummary?.patient_name ??
                      'Not available'}
                  </span>
                </div>
                <div>
                  <span className="block text-[11px] font-semibold text-slate-500 uppercase">
                    Confirmed CKD Stage
                  </span>
                  <span className="font-semibold text-slate-900">
                    {featuresInfo.confirmed_ckd_stage ?? 'Not available'}
                  </span>
                  <span className="block text-[10px] text-slate-500">
                    ≥90d persistent diagnosis
                  </span>
                </div>
                <div>
                  <span className="block text-[11px] font-semibold text-slate-500 uppercase">
                    Latest eGFR
                  </span>
                  <span className="tabular-nums font-semibold text-slate-900">
                    {featuresInfo.latest_egfr !== null && featuresInfo.latest_egfr !== undefined
                      ? `${featuresInfo.latest_egfr} mL/min/1.73 m²`
                      : 'Not available'}
                  </span>
                </div>
                <div>
                  <span className="block text-[11px] font-semibold text-slate-500 uppercase">
                    Latest eGFR Category
                  </span>
                  <span className="font-semibold text-slate-900">
                    {featuresInfo.latest_egfr_category ?? 'Not available'}
                  </span>
                  <span className="block text-[10px] text-slate-500">
                    Single-reading KDIGO band
                  </span>
                </div>
                <div>
                  <span className="block text-[11px] font-semibold text-slate-500 uppercase">
                    Prediction Timestamp
                  </span>
                  <span className="tabular-nums font-medium text-slate-700">
                    {formatDateTime(prediction.prediction_timestamp)}
                  </span>
                </div>
              </div>

              {featuresInfo.confirmed_ckd_stage &&
                featuresInfo.latest_egfr_category &&
                featuresInfo.confirmed_ckd_stage !== featuresInfo.latest_egfr_category && (
                  <div className="flex items-start gap-2.5 rounded-lg border border-sky-200 bg-sky-50/70 px-4 py-3 text-xs text-sky-950">
                    <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-700" />
                    <span>
                      <strong>Why Confirmed CKD Stage ({featuresInfo.confirmed_ckd_stage}) differs
                      from Latest eGFR Category ({featuresInfo.latest_egfr_category}):</strong>{' '}
                      Under Dataset v1.1 KDIGO persistence rules, upgrading a formal confirmed CKD
                      diagnosis requires at least 90 days of outpatient eGFR readings in the new
                      stage band. While the latest single reading ({featuresInfo.latest_egfr}{' '}
                      mL/min/1.73 m²) maps to KDIGO category{' '}
                      <strong>{featuresInfo.latest_egfr_category}</strong>, the formal persistent
                      diagnosis stage at index time remains{' '}
                      <strong>{featuresInfo.confirmed_ckd_stage}</strong>.
                    </span>
                  </div>
                )}

              {/* Dual-Horizon Prediction Cards */}
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <article className="rounded-xl border border-slate-200 bg-white p-5 shadow-2xs">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <span className="text-[11px] font-bold tracking-wide text-sky-700 uppercase">
                        90-Day Horizon
                      </span>
                      <h3 className="text-sm font-bold text-slate-900">
                        90-Day Risk Prediction
                      </h3>
                    </div>
                    <span
                      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-bold ${riskCategoryBadgeClass(
                        category90d,
                      )}`}
                    >
                      {category90d}
                    </span>
                  </div>

                  <p className="mt-3 text-3xl font-bold tracking-tight text-slate-900 tabular-nums">
                    {formatProbabilityPercent(prediction.horizon_90d_probability)}
                  </p>

                  <p className="mt-2 text-xs leading-relaxed text-slate-600">
                    {describeHorizonRisk(90, prediction.horizon_90d_probability, category90d)}
                  </p>

                  <div className="mt-3 rounded-lg bg-slate-50 px-3 py-2 text-xs font-medium text-slate-700">
                    {describeThresholdComparison(
                      prediction.horizon_90d_probability,
                      prediction.horizon_90d.screening_threshold,
                      90,
                    )}
                  </div>
                </article>

                <article className="rounded-xl border border-slate-200 bg-white p-5 shadow-2xs">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <span className="text-[11px] font-bold tracking-wide text-teal-700 uppercase">
                        180-Day Horizon
                      </span>
                      <h3 className="text-sm font-bold text-slate-900">
                        180-Day Risk Prediction
                      </h3>
                    </div>
                    <span
                      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-bold ${riskCategoryBadgeClass(
                        category180d,
                      )}`}
                    >
                      {category180d}
                    </span>
                  </div>

                  <p className="mt-3 text-3xl font-bold tracking-tight text-slate-900 tabular-nums">
                    {formatProbabilityPercent(prediction.horizon_180d_probability)}
                  </p>

                  <p className="mt-2 text-xs leading-relaxed text-slate-600">
                    {describeHorizonRisk(180, prediction.horizon_180d_probability, category180d)}
                  </p>

                  <div className="mt-3 rounded-lg bg-slate-50 px-3 py-2 text-xs font-medium text-slate-700">
                    {describeThresholdComparison(
                      prediction.horizon_180d_probability,
                      prediction.horizon_180d.screening_threshold,
                      180,
                    )}
                  </div>
                </article>
              </div>

              {/* Two-Point Future Risk Chart */}
              <FutureRiskHorizonChart
                prob90d={prediction.horizon_90d_probability}
                prob180d={prediction.horizon_180d_probability}
                screeningThreshold90d={prediction.horizon_90d.screening_threshold}
                screeningThreshold180d={prediction.horizon_180d.screening_threshold}
              />

              {/* Interpretation Panel */}
              <section
                aria-labelledby="prediction-interpretation-heading"
                className="rounded-xl border border-slate-200 bg-slate-50/80 p-5"
              >
                <div className="flex items-center gap-2">
                  <Activity className="h-4 w-4 text-sky-700" />
                  <h3
                    id="prediction-interpretation-heading"
                    className="text-sm font-bold text-slate-900"
                  >
                    What does this prediction mean?
                  </h3>
                </div>

                <p className="mt-2 text-xs leading-relaxed text-slate-700">
                  For <strong>{featuresInfo.patient_id ?? effectivePatientId}</strong> (Confirmed
                  Stage <strong>{featuresInfo.confirmed_ckd_stage ?? 'Not available'}</strong>
                  {featuresInfo.latest_egfr_category
                    ? ` · Latest eGFR Band ${featuresInfo.latest_egfr_category}`
                    : ''}
                  ), the packaged Module 11 models estimate a{' '}
                  <strong>{formatProbabilityPercent(prediction.horizon_90d_probability)}</strong>{' '}
                  (<strong>{category90d}</strong>) chance of meeting the CKD deterioration outcome
                  within 90 days, and a{' '}
                  <strong>{formatProbabilityPercent(prediction.horizon_180d_probability)}</strong>{' '}
                  (<strong>{category180d}</strong>) chance within 180 days.
                </p>

                <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2 text-xs text-slate-700">
                  <div className="rounded-lg border border-slate-200 bg-white p-3">
                    <p className="font-semibold text-slate-900">
                      90-Day vs. 180-Day Outcome Probabilities
                    </p>
                    <p className="mt-1 leading-relaxed text-slate-600">
                      The <strong>90-day probability</strong> estimates near-term deterioration risk
                      over 3 months, whereas the <strong>180-day probability</strong> evaluates risk
                      across a full 6-month window. They differ because they are produced by two
                      separate models with independent feature weights and calibration curves across
                      different cumulative observation windows.
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-200 bg-white p-3">
                    <p className="font-semibold text-slate-900">
                      Provisional LOW / MEDIUM / HIGH Meaning
                    </p>
                    <p className="mt-1 leading-relaxed text-slate-600">
                      Categories reflect operational screening tiers derived from frozen validation
                      cutoffs (<strong>LOW</strong>: below screening threshold [90d &lt;{' '}
                      {formatProbabilityPercent(prediction.horizon_90d.screening_threshold)}, 180d
                      &lt; {formatProbabilityPercent(prediction.horizon_180d.screening_threshold)}];{' '}
                      <strong>MEDIUM</strong>: flagged for screening review [90d{' '}
                      {formatProbabilityPercent(prediction.horizon_90d.screening_threshold)}–
                      {formatProbabilityPercent(prediction.horizon_90d.max_f1_threshold)}, 180d{' '}
                      {formatProbabilityPercent(prediction.horizon_180d.screening_threshold)}–
                      {formatProbabilityPercent(prediction.horizon_180d.max_f1_threshold)}];{' '}
                      <strong>HIGH</strong>: highest triage concentration at or above the Max-F1
                      cutoff).
                    </p>
                  </div>
                </div>

                <ul className="mt-3 list-disc space-y-1 pl-5 text-xs text-slate-600">
                  <li>
                    The percentage estimates the probability of a defined CKD deterioration event
                    within the horizon; it does <strong>not</strong> represent whether the patient
                    currently has CKD.
                  </li>
                  <li>
                    It is a statistical estimate rather than a guaranteed clinical outcome; actual
                    disease course varies across individuals.
                  </li>
                  <li>
                    <strong>Module 11 vs. Module 13 Scope:</strong> Module 11 predicts outcome
                    probability only—it does <strong>not</strong> predict exact future numeric eGFR
                    values or continuous kidney-function trajectories (which Module 13 will address
                    with a dedicated longitudinal eGFR forecasting model).
                  </li>
                  <li>
                    Clinical monitoring and care decisions must still be based on the patient&apos;s
                    overall clinical condition and laboratory follow-up.
                  </li>
                </ul>

                <div className="mt-3 flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2.5 text-[11px] font-semibold text-amber-950">
                  <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-700" />
                  <span>
                    SYNTHETIC_DATA_VALIDATION_ONLY – NOT CLINICALLY VALIDATED – NOT APPROVED FOR
                    CLINICAL USE. ({prediction.model_version} ·{' '}
                    {modelsInfo?.models['90d']?.algorithm ?? 'XGBoost'} + Platt)
                  </span>
                </div>
              </section>

              <ExplainableAiPanel
                memberRef={featuresInfo.patient_id ?? effectivePatientId}
              />
            </div>
          )}
        </div>
      )}
    </section>
  )
}
