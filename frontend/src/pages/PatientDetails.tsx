import {
  Activity,
  AlertTriangle,
  ArrowRight,
  FileCheck2,
  FlaskConical,
  HeartPulse,
  Pill,
  ShieldCheck,
  Stethoscope,
  TrendingUp,
} from 'lucide-react'
import { useEffect, useMemo } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'

import { GovernanceNotice } from '../components/common/GovernanceNotice'
import { PatientSelectorBar } from '../components/common/PatientSelectorBar'
import { SectionHeader } from '../components/common/SectionHeader'
import { StatusBadge } from '../components/common/StatusBadge'
import { EmptyState, ErrorState, LoadingState } from '../components/common/StatusBanner'
import { AppShell } from '../components/layout/AppShell'
import { useCohort } from '../hooks/cohortContext'
import { useAsyncData } from '../hooks/useAsyncData'
import { fetchForecastPatientHistory } from '../services/forecastService'
import {
  fetchPatientMlFeatures,
  fetchV11PatientFeatures,
  runSyntheticPrediction,
} from '../services/mlService'
import {
  fetchClinicalTimeline,
  fetchInsurance,
  fetchKidneyObservations,
  fetchPatientDetail,
} from '../services/patientService'
import type {
  ForecastPatientHistoryResponse,
  PatientMlFeaturesResponse,
  PredictionResponse,
} from '../types/api'
import { formatDateOnly, formatDateTime } from '../utils/formatters'
import {
  formatProbabilityPercent,
  mapTierToUserRiskCategory,
  riskCategoryBadgeClass,
} from '../utils/riskMapping'

function isV11Identifier(id: string): boolean {
  const upper = id.trim().toUpperCase()
  return upper.startsWith('PAT') || upper.startsWith('PM-')
}

export function PatientDetails() {
  const { patientId } = useParams<{ patientId: string }>()
  const navigate = useNavigate()
  const { patients, selectedPatientId, setSelectedPatientId } = useCohort()
  const activeId = patientId || selectedPatientId
  const v11Mode = Boolean(activeId && isV11Identifier(activeId))

  useEffect(() => {
    if (patientId && !isV11Identifier(patientId) && patientId !== selectedPatientId) {
      setSelectedPatientId(patientId)
    }
  }, [patientId, selectedPatientId, setSelectedPatientId])

  // Dataset v1.1 patient detail bundle (features + risk + causal history)
  const v11State = useAsyncData<{
    featuresResp: PatientMlFeaturesResponse
    prediction: PredictionResponse | null
    history: ForecastPatientHistoryResponse | null
  } | null>(
    async (signal) => {
      if (!activeId || !v11Mode) {
        return null
      }
      const [featuresRes, historyRes] = await Promise.allSettled([
        fetchV11PatientFeatures(activeId, signal),
        fetchForecastPatientHistory(activeId, null, signal),
      ])
      if (featuresRes.status === 'rejected') {
        throw featuresRes.reason
      }
      const featuresResp = featuresRes.value
      let prediction: PredictionResponse | null = null
      if (featuresResp.eligible && featuresResp.features) {
        try {
          prediction = await runSyntheticPrediction({
            patient_ref: featuresResp.patient_ref,
            operating_mode: 'screening',
            features: featuresResp.features,
          })
        } catch {
          prediction = null
        }
      }
      return {
        featuresResp,
        prediction,
        history: historyRes.status === 'fulfilled' ? historyRes.value : null,
      }
    },
    [activeId, v11Mode],
  )

  // Lakehouse cohort bundle (Phase 3 detail, timeline, kidney, insurance — never blocked by optional ML)
  const lakehouseState = useAsyncData(
    async (signal) => {
      if (!activeId || v11Mode) {
        return null
      }
      const [detail, timeline, kidney, insurance] = await Promise.all([
        fetchPatientDetail(activeId, signal),
        fetchClinicalTimeline(activeId, { limit: 1000 }, signal),
        fetchKidneyObservations(activeId, { limit: 2000 }, signal),
        fetchInsurance(activeId, { limit: 200 }, signal),
      ])
      return { detail, timeline, kidney, insurance }
    },
    [activeId, v11Mode],
  )

  const lakehouseMlState = useAsyncData<{
    mlFeatures: PatientMlFeaturesResponse | null
    mlPrediction: PredictionResponse | null
  } | null>(
    async (signal) => {
      if (!activeId || v11Mode) {
        return null
      }
      try {
        const mlFeatures = await fetchPatientMlFeatures(activeId, signal)
        let mlPrediction: PredictionResponse | null = null
        if (mlFeatures.eligible && mlFeatures.features) {
          mlPrediction = await runSyntheticPrediction({
            patient_ref: mlFeatures.patient_ref,
            operating_mode: 'screening',
            features: mlFeatures.features,
          })
        }
        return { mlFeatures, mlPrediction }
      } catch {
        return { mlFeatures: null, mlPrediction: null }
      }
    },
    [activeId, v11Mode],
  )

  const lakehouseDerived = useMemo(() => {
    if (!lakehouseState.data) {
      return null
    }
    const events = lakehouseState.data.timeline.events
    const diagnoses = events.filter((ev) => ev.event_category === 'Diagnosis')
    const vitals = events.filter((ev) => ev.event_category === 'Vital')
    const prescriptions = events.filter((ev) => ev.event_category === 'Prescription')
    const latestVital = vitals.length > 0 ? vitals[vitals.length - 1] : null
    const obs = lakehouseState.data.kidney.observations
    const latestLabs = [...obs].reverse().slice(0, 8)
    const findLatest = (code: string) =>
      [...obs].reverse().find((o) => o.test_code.toUpperCase() === code) ?? null
    const latestEgfr = findLatest('EGFR')
    const latestUacr = findLatest('UACR')
    const confirmedCkdDx =
      diagnoses.find(
        (dx) =>
          String(dx.structured_data.diagnosis_status ?? '').toLowerCase() === 'confirmed' &&
          String(dx.structured_data.diagnosis_code ?? '').toUpperCase().startsWith('N18'),
      ) ?? null

    return {
      diagnoses,
      vitals,
      latestVital,
      prescriptions,
      latestLabs,
      latestEgfr,
      latestUacr,
      confirmedCkdDx,
    }
  }, [lakehouseState.data])

  return (
    <AppShell
      title={activeId ? `Patient Details — ${activeId}` : 'Patient Details'}
      subtitle="Patient overview, observed renal measurements, calibrated deterioration risk, and forecasting access"
      breadcrumbs={[
        { label: 'Overview', to: '/' },
        { label: 'Patients', to: '/patients' },
        { label: activeId || 'Profile' },
      ]}
    >
      <div className="space-y-6">
        <GovernanceNotice />

        {!v11Mode && patients.length > 0 && (
          <PatientSelectorBar
            patients={patients}
            selectedPatientId={activeId}
            onSelectPatient={(id) => {
              setSelectedPatientId(id)
              navigate(`/patients/${id}`)
            }}
            activeSection="profile"
          />
        )}

        {!activeId ? (
          <LoadingState message="Resolving patient profile..." />
        ) : v11Mode ? (
          v11State.loading ? (
            <LoadingState message={`Loading Dataset v1.1 patient details for ${activeId}...`} />
          ) : v11State.error ? (
            <ErrorState error={v11State.error} onRetry={v11State.refetch} />
          ) : v11State.data ? (
            (() => {
              const { featuresResp, prediction, history } = v11State.data
              const feat = featuresResp.features
              const latestUacr =
                feat && typeof feat.latest_uacr === 'number'
                  ? feat.latest_uacr
                  : history && history.observed_uacr.length > 0
                    ? history.observed_uacr[history.observed_uacr.length - 1].value
                    : null
              const latestUacrDate =
                history && history.observed_uacr.length > 0
                  ? history.observed_uacr[history.observed_uacr.length - 1].collection_datetime ??
                    history.observed_uacr[history.observed_uacr.length - 1].report_datetime
                  : null
              const risk90Cat = prediction
                ? mapTierToUserRiskCategory(prediction.horizon_90d.operational_risk_tier)
                : null
              const risk180Cat = prediction
                ? mapTierToUserRiskCategory(prediction.horizon_180d.operational_risk_tier)
                : null

              return (
                <div className="space-y-6">
                  {/* 1. Patient Overview */}
                  <section aria-label="Patient Overview" className="pm-card">
                    <SectionHeader
                      title="Patient Overview"
                      description="Dataset v1.1 non-test synthetic profile and confirmed diagnostic baseline"
                      badge={
                        <StatusBadge
                          label={
                            featuresResp.confirmed_ckd_stage
                              ? `Confirmed CKD ${featuresResp.confirmed_ckd_stage}`
                              : 'Confirmed CKD Stage: None Recorded'
                          }
                          tone={featuresResp.confirmed_ckd_stage ? 'teal' : 'slate'}
                        />
                      }
                      action={
                        <div className="flex flex-wrap gap-2">
                          <Link
                            to={`/kidney-health?patient=${encodeURIComponent(activeId)}`}
                            className="rounded-lg bg-[#0F766E] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#0d655e]"
                          >
                            Kidney Health &amp; 4 Graphs
                          </Link>
                          <Link
                            to={`/ckd-risk-insights?patient=${encodeURIComponent(activeId)}`}
                            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-[#0369A1] hover:bg-sky-50"
                          >
                            CKD Risk &amp; Insights
                          </Link>
                          <Link
                            to="/timeline"
                            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                          >
                            Clinical Timeline
                          </Link>
                          <Link
                            to="/insurance"
                            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                          >
                            Insurance Records
                          </Link>
                        </div>
                      }
                    />
                    <div className="grid grid-cols-2 gap-4 p-5 text-xs sm:grid-cols-3 lg:grid-cols-6">
                      <div>
                        <p className="font-semibold text-slate-500">Patient Identifier</p>
                        <p className="mt-1 font-mono font-bold text-slate-900">
                          {featuresResp.patient_id ?? activeId}
                        </p>
                        <p className="font-mono text-[10px] text-slate-500">
                          {featuresResp.patient_ref}
                        </p>
                      </div>
                      <div>
                        <p className="font-semibold text-slate-500">Name</p>
                        <p className="mt-1 font-semibold text-slate-900">
                          {featuresResp.patient_name ?? 'Synthetic Patient'}
                        </p>
                      </div>
                      <div>
                        <p className="font-semibold text-slate-500">Demographics</p>
                        <p className="tabular-nums mt-1 font-medium text-slate-900">
                          {feat ? `${feat.sex === 'F' ? 'Female' : 'Male'} • ${Number(feat.age_years).toFixed(0)} yrs` : 'Not available'}
                        </p>
                      </div>
                      <div>
                        <p className="font-semibold text-slate-500">Confirmed CKD Stage</p>
                        <p className="mt-1 font-semibold text-slate-900">
                          {featuresResp.confirmed_ckd_stage ?? 'None recorded'}
                        </p>
                      </div>
                      <div>
                        <p className="font-semibold text-slate-500">Latest eGFR Category</p>
                        <p className="mt-1 font-semibold text-slate-900">
                          {featuresResp.latest_egfr_category ?? 'Unavailable'}
                        </p>
                      </div>
                      <div>
                        <p className="font-semibold text-slate-500">Index Date</p>
                        <p className="tabular-nums mt-1 font-medium text-slate-900">
                          {formatDateOnly(featuresResp.index_datetime)}
                        </p>
                      </div>
                    </div>
                  </section>

                  {/* 2. Kidney Health */}
                  <section aria-label="Kidney Health" className="pm-card">
                    <SectionHeader
                      title="Kidney Health"
                      description="Observed pre-index kidney measurements and validated data-quality indicators"
                      action={
                        <Link
                          to={`/kidney-health?patient=${encodeURIComponent(activeId)}`}
                          className="inline-flex items-center gap-1 text-xs font-semibold text-[#0F766E] hover:underline"
                        >
                          <span>Inspect Full Trend</span>
                          <ArrowRight className="h-3.5 w-3.5" />
                        </Link>
                      }
                    />
                    <div className="space-y-4 p-5">
                      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                        <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4">
                          <p className="text-xs font-semibold text-slate-500">Latest Observed eGFR</p>
                          <p className="tabular-nums mt-1 text-xl font-bold text-slate-900">
                            {featuresResp.latest_egfr !== null && featuresResp.latest_egfr !== undefined
                              ? `${featuresResp.latest_egfr.toFixed(1)} mL/min/1.73m²`
                              : 'Not recorded'}
                          </p>
                          <p className="mt-1 text-[11px] text-slate-600">
                            Measured on {formatDateOnly(featuresResp.index_datetime)}
                          </p>
                        </div>
                        <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4">
                          <p className="text-xs font-semibold text-slate-500">Latest Observed UACR</p>
                          <p className="tabular-nums mt-1 text-xl font-bold text-slate-900">
                            {latestUacr !== null ? `${latestUacr.toFixed(1)} mg/g` : 'Not recorded'}
                          </p>
                          <p className="mt-1 text-[11px] text-slate-600">
                            {latestUacrDate
                              ? `Measured on ${formatDateOnly(latestUacrDate)}`
                              : `${featuresResp.data_summary.uacr_count_365d} measurement(s) in 365d`}
                          </p>
                        </div>
                        <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4">
                          <p className="text-xs font-semibold text-slate-500">Historical Coverage</p>
                          <p className="tabular-nums mt-1 text-xl font-bold text-slate-900">
                            {history
                              ? `${history.data_quality.total_egfr_points} eGFR pts`
                              : `${featuresResp.data_summary.egfr_count_365d} (365d)`}
                          </p>
                          <p className="mt-1 text-[11px] text-slate-600">
                            Lookback window: {featuresResp.lookback_days} days
                          </p>
                        </div>
                      </div>

                      {(featuresResp.ineligibility_reasons.length > 0 ||
                        featuresResp.data_summary.missing_optional_labs.length > 0) && (
                        <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-4 text-xs text-amber-950">
                          <div className="flex items-center gap-2 font-bold">
                            <AlertTriangle className="h-4 w-4 text-amber-700" />
                            <span>Data-Quality &amp; Eligibility Warnings</span>
                          </div>
                          {featuresResp.data_summary.missing_optional_labs.length > 0 && (
                            <p className="mt-1.5">
                              Missing optional 365-day labs:{' '}
                              <strong>
                                {featuresResp.data_summary.missing_optional_labs.join(', ')}
                              </strong>
                            </p>
                          )}
                          {featuresResp.ineligibility_reasons.length > 0 && (
                            <ul className="mt-1.5 list-disc space-y-1 pl-5">
                              {featuresResp.ineligibility_reasons.map((r) => (
                                <li key={r}>{r}</li>
                              ))}
                            </ul>
                          )}
                        </div>
                      )}
                    </div>
                  </section>

                  {/* 3. Risk Assessment & 4. Forecast */}
                  <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
                    <section aria-label="Risk Assessment" className="pm-card">
                      <SectionHeader
                        title="Risk Assessment (Module 11)"
                        description="Provisional deterioration probabilities — not a clinical diagnosis"
                        badge={
                          <StatusBadge
                            label={prediction ? 'Assessed' : 'Ineligible / Unavailable'}
                            tone={prediction ? 'sky' : 'amber'}
                          />
                        }
                      />
                      <div className="space-y-4 p-5 text-xs">
                        {prediction && risk90Cat && risk180Cat ? (
                          <>
                            <div className="grid grid-cols-2 gap-3">
                              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5">
                                <div className="flex items-center justify-between gap-2">
                                  <span className="font-semibold text-slate-600">90-Day Risk</span>
                                  <span
                                    className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${riskCategoryBadgeClass(risk90Cat)}`}
                                  >
                                    {risk90Cat}
                                  </span>
                                </div>
                                <div className="tabular-nums mt-2 text-2xl font-bold text-slate-900">
                                  {formatProbabilityPercent(prediction.horizon_90d_probability)}
                                </div>
                              </div>

                              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5">
                                <div className="flex items-center justify-between gap-2">
                                  <span className="font-semibold text-slate-600">180-Day Risk</span>
                                  <span
                                    className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${riskCategoryBadgeClass(risk180Cat)}`}
                                  >
                                    {risk180Cat}
                                  </span>
                                </div>
                                <div className="tabular-nums mt-2 text-2xl font-bold text-slate-900">
                                  {formatProbabilityPercent(prediction.horizon_180d_probability)}
                                </div>
                              </div>
                            </div>
                            <p className="rounded-lg border border-slate-200 bg-slate-50/70 p-3 text-slate-600">
                              Provisional LOW/MEDIUM/HIGH tiers reflect calibrated screening thresholds
                              on synthetic data only and must be reviewed alongside full clinical context.
                            </p>
                          </>
                        ) : (
                          <EmptyState
                            title="Risk assessment not run for this patient"
                            description="Patient did not satisfy Module 11 baseline eligibility requirements at this index date."
                          />
                        )}
                        <Link
                          to={`/ckd-risk-insights?patient=${encodeURIComponent(activeId)}`}
                          className="inline-flex items-center gap-1.5 font-semibold text-[#0369A1] hover:underline"
                        >
                          <ShieldCheck className="h-4 w-4" />
                          <span>Open CKD Risk &amp; Insights</span>
                        </Link>
                      </div>
                    </section>

                    <section aria-label="Forecast" className="pm-card">
                      <SectionHeader
                        title="Longitudinal eGFR Forecast (Module 13)"
                        description="Future predicted trajectories are model estimates, separate from observed labs"
                        badge={
                          <StatusBadge
                            label={
                              history?.in_forecasting_cohort
                                ? 'Forecasting Eligible'
                                : 'Outside Forecast Cohort'
                            }
                            tone={history?.in_forecasting_cohort ? 'teal' : 'slate'}
                          />
                        }
                      />
                      <div className="space-y-4 p-5 text-xs text-slate-600">
                        <p>
                          Continuous 90-day and 180-day eGFR trajectory forecasts include calibrated
                          conformal uncertainty intervals anchored strictly to measured pre-index
                          outpatient labs.
                        </p>
                        <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3">
                          <strong>Important distinction:</strong> Forecasted eGFR values and
                          predicted G categories are statistical estimates and never replace a
                          confirmed CKD diagnosis.
                        </div>
                        <Link
                          to={`/kidney-health?patient=${encodeURIComponent(activeId)}`}
                          className="inline-flex items-center gap-2 rounded-lg bg-[#0F766E] px-3.5 py-2 font-semibold text-white hover:bg-[#0d655e]"
                        >
                          <TrendingUp className="h-4 w-4" />
                          <span>Open Observed eGFR &amp; Forecast Chart</span>
                        </Link>
                      </div>
                    </section>
                  </div>
                </div>
              )
            })()
          ) : null
        ) : lakehouseState.loading ? (
          <LoadingState message={`Loading clinical, laboratory, and insurance profile for ${activeId}...`} />
        ) : lakehouseState.error ? (
          <ErrorState error={lakehouseState.error} onRetry={lakehouseState.refetch} />
        ) : lakehouseState.data && lakehouseDerived ? (
          <div className="space-y-6">
            {/* 1. Patient Overview */}
            <section aria-label="Patient Overview" className="pm-card p-6">
              <div className="flex flex-col justify-between gap-4 border-b border-slate-100 pb-4 sm:flex-row sm:items-center">
                <div>
                  <div className="flex flex-wrap items-center gap-3">
                    <h2 className="text-xl font-bold text-slate-900">
                      {lakehouseState.data.detail.patient_name}
                    </h2>
                    <span className="rounded-md bg-sky-50 px-2.5 py-0.5 font-mono text-xs font-bold text-sky-800 ring-1 ring-sky-200">
                      {lakehouseState.data.detail.patient_id}
                    </span>
                    {lakehouseDerived.confirmedCkdDx ? (
                      <StatusBadge
                        label={`Confirmed CKD (${String(lakehouseDerived.confirmedCkdDx.structured_data.diagnosis_code ?? 'Recorded')})`}
                        tone="teal"
                      />
                    ) : (
                      <StatusBadge label="No Confirmed CKD Diagnosis" tone="slate" />
                    )}
                  </div>
                  <p className="mt-1 text-xs text-slate-500">
                    {lakehouseState.data.detail.address}
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Link
                    to={`/patients/${activeId}/kidney`}
                    className="rounded-lg border border-teal-300 bg-teal-50 px-3.5 py-2 text-xs font-semibold text-[#0F766E] hover:bg-teal-100"
                  >
                    Kidney Health ({lakehouseState.data.kidney.summary.total_observations})
                  </Link>
                  <Link
                    to={`/patients/${activeId}/timeline`}
                    className="rounded-lg bg-[#0369A1] px-3.5 py-2 text-xs font-semibold text-white hover:bg-sky-800"
                  >
                    Timeline ({lakehouseState.data.detail.clinical_event_count})
                  </Link>
                  <Link
                    to={`/patients/${activeId}/insurance`}
                    className="rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    Insurance ({lakehouseState.data.insurance.pagination.total})
                  </Link>
                </div>
              </div>

              <dl className="mt-4 grid grid-cols-2 gap-4 text-xs sm:grid-cols-3 lg:grid-cols-6">
                <div>
                  <dt className="font-semibold text-slate-500">Gender</dt>
                  <dd className="mt-1 font-medium text-slate-900">
                    {lakehouseState.data.detail.gender}
                  </dd>
                </div>
                <div>
                  <dt className="font-semibold text-slate-500">Date of Birth</dt>
                  <dd className="tabular-nums mt-1 font-medium text-slate-900">
                    {lakehouseState.data.detail.date_of_birth}
                  </dd>
                </div>
                <div>
                  <dt className="font-semibold text-slate-500">Phone Number</dt>
                  <dd className="tabular-nums mt-1 font-mono font-medium text-slate-900">
                    {lakehouseState.data.detail.phone_number}
                  </dd>
                </div>
                <div>
                  <dt className="font-semibold text-slate-500">Blood Group</dt>
                  <dd className="mt-1 font-medium text-slate-900">
                    {lakehouseState.data.detail.blood_group ?? 'Not recorded'}
                  </dd>
                </div>
                <div>
                  <dt className="font-semibold text-slate-500">Registered</dt>
                  <dd className="tabular-nums mt-1 font-medium text-slate-900">
                    {lakehouseState.data.detail.registration_date}
                  </dd>
                </div>
                <div>
                  <dt className="font-semibold text-slate-500">Event Span</dt>
                  <dd className="tabular-nums mt-1 font-medium text-slate-900">
                    {formatDateOnly(lakehouseState.data.detail.first_event_date)} →{' '}
                    {formatDateOnly(lakehouseState.data.detail.last_event_date)}
                  </dd>
                </div>
              </dl>
            </section>

            {/* 2. Kidney Health */}
            <section aria-label="Kidney Health" className="pm-card">
              <SectionHeader
                title="Kidney Health"
                description="Latest observed renal markers and validated Phase 3 data-quality notices"
                action={
                  <Link
                    to={`/patients/${activeId}/kidney`}
                    className="inline-flex items-center gap-1 text-xs font-semibold text-[#0F766E] hover:underline"
                  >
                    <Activity className="h-3.5 w-3.5" />
                    <span>Inspect Kidney Monitoring</span>
                  </Link>
                }
              />
              <div className="space-y-4 p-5">
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                  <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4">
                    <p className="text-xs font-semibold text-slate-500">Latest Observed eGFR</p>
                    <p className="tabular-nums mt-1 text-xl font-bold text-slate-900">
                      {lakehouseDerived.latestEgfr?.result_value !== null &&
                      lakehouseDerived.latestEgfr?.result_value !== undefined
                        ? `${lakehouseDerived.latestEgfr.result_value} ${lakehouseDerived.latestEgfr.unit ?? 'mL/min/1.73m2'}`
                        : 'Not recorded'}
                    </p>
                    <p className="mt-1 text-[11px] text-slate-600">
                      {lakehouseDerived.latestEgfr
                        ? formatDateTime(
                            lakehouseDerived.latestEgfr.observed_at_raw ??
                              lakehouseDerived.latestEgfr.observed_at,
                          )
                        : 'No eGFR observation'}
                    </p>
                  </div>

                  <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4">
                    <p className="text-xs font-semibold text-slate-500">Latest Observed UACR</p>
                    <p className="tabular-nums mt-1 text-xl font-bold text-slate-900">
                      {lakehouseDerived.latestUacr?.result_value !== null &&
                      lakehouseDerived.latestUacr?.result_value !== undefined
                        ? `${lakehouseDerived.latestUacr.result_value} ${lakehouseDerived.latestUacr.unit ?? ''}`
                        : 'Not recorded'}
                    </p>
                    <p className="mt-1 text-[11px] text-slate-600">
                      {lakehouseDerived.latestUacr
                        ? formatDateTime(
                            lakehouseDerived.latestUacr.observed_at_raw ??
                              lakehouseDerived.latestUacr.observed_at,
                          )
                        : 'No UACR observation'}
                    </p>
                  </div>

                  <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4">
                    <p className="text-xs font-semibold text-slate-500">Recorded Observations</p>
                    <p className="tabular-nums mt-1 text-xl font-bold text-slate-900">
                      {lakehouseState.data.kidney.summary.total_observations}
                    </p>
                    <p className="mt-1 text-[11px] text-slate-600">
                      {lakehouseState.data.kidney.summary.distinct_test_codes.length} distinct test
                      codes
                    </p>
                  </div>
                </div>

                {lakehouseState.data.detail.data_quality_warnings.length > 0 && (
                  <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-4">
                    <div className="flex items-center gap-2 text-xs font-bold text-amber-900">
                      <AlertTriangle className="h-4 w-4 text-amber-600" />
                      <span>Validated Phase 3 Data-Quality Notices</span>
                    </div>
                    <ul className="mt-2 list-disc space-y-1 pl-5 text-xs text-amber-900">
                      {lakehouseState.data.detail.data_quality_warnings.map((w) => (
                        <li key={w}>{w}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            </section>

            {/* 3. Risk Assessment & 4. Forecast */}
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              <section aria-label="Risk Assessment" className="pm-card">
                <SectionHeader
                  title="Risk Assessment (Module 11)"
                  description="Provisional deterioration screening on Lakehouse features (non-diagnostic)"
                />
                <div className="space-y-3 p-5 text-xs">
                  {lakehouseMlState.data?.mlPrediction ? (
                    <div className="grid grid-cols-2 gap-3">
                      <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                        <span className="font-semibold text-slate-600">90-Day Risk</span>
                        <p className="tabular-nums mt-1 text-lg font-bold text-slate-900">
                          {formatProbabilityPercent(
                            lakehouseMlState.data.mlPrediction.horizon_90d_probability,
                          )}
                        </p>
                      </div>
                      <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                        <span className="font-semibold text-slate-600">180-Day Risk</span>
                        <p className="tabular-nums mt-1 text-lg font-bold text-slate-900">
                          {formatProbabilityPercent(
                            lakehouseMlState.data.mlPrediction.horizon_180d_probability,
                          )}
                        </p>
                      </div>
                    </div>
                  ) : lakehouseMlState.data?.mlFeatures ? (
                    <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-900">
                      <strong>Not eligible for Module 11 ML inference:</strong>{' '}
                      {lakehouseMlState.data.mlFeatures.ineligibility_reasons.join(' ')}
                    </div>
                  ) : (
                    <p className="text-slate-600">
                      On-demand Module 11 screening is available from the Risk Assessment page for
                      eligible synthetic patients.
                    </p>
                  )}
                  <Link
                    to="/ckd-risk-insights"
                    className="inline-flex items-center gap-1.5 font-semibold text-[#0369A1] hover:underline"
                  >
                    <ShieldCheck className="h-4 w-4" />
                    <span>Open CKD Risk &amp; Insights</span>
                  </Link>
                </div>
              </section>

              <section aria-label="Forecast" className="pm-card">
                <SectionHeader
                  title="Longitudinal eGFR Forecast (Module 13)"
                  description="Distinguishes future model-estimated eGFR from observed clinical labs"
                />
                <div className="space-y-3 p-5 text-xs text-slate-600">
                  <p>
                    Module 13 conformal eGFR forecasting is validated on the non-test Dataset v1.1
                    cohort (`PAT...`), while Lakehouse patients (`HP...`) display strictly measured
                    historical kidney series without synthetic forecast extrapolation.
                  </p>
                  <div className="flex flex-wrap gap-2">
                    <Link
                      to={`/patients/${activeId}/kidney`}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-50"
                    >
                      <span>View Measured {activeId} Trends</span>
                    </Link>
                    <Link
                      to="/kidney-health"
                      className="inline-flex items-center gap-1.5 rounded-lg bg-[#0F766E] px-3 py-1.5 font-semibold text-white hover:bg-[#0d655e]"
                    >
                      <TrendingUp className="h-3.5 w-3.5" />
                      <span>Open Module 13 Forecast Explorer</span>
                    </Link>
                  </div>
                </div>
              </section>
            </div>

            {/* Detailed Clinical Tables (Preserved from Lakehouse Profile) */}
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              <section className="pm-card p-5">
                <div className="mb-3 flex items-center gap-2">
                  <Stethoscope className="h-4 w-4 text-sky-600" />
                  <h3 className="text-sm font-bold text-slate-900">
                    Available Diagnoses ({lakehouseDerived.diagnoses.length})
                  </h3>
                </div>
                {lakehouseDerived.diagnoses.length === 0 ? (
                  <EmptyState
                    title="No diagnosis records present"
                    description={`No diagnosis events exist in clinical_events for ${activeId}. Missing clinical data is preserved explicitly without assumption.`}
                  />
                ) : (
                  <div className="space-y-2.5">
                    {lakehouseDerived.diagnoses.map((dx) => (
                      <div
                        key={dx.event_id}
                        className="rounded-lg border border-slate-100 bg-slate-50/70 p-3 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-slate-900">{dx.title}</span>
                          <span className="tabular-nums text-slate-500">
                            {formatDateOnly(dx.event_date)}
                          </span>
                        </div>
                        <p className="mt-1 text-slate-600">
                          Status: {String(dx.structured_data.diagnosis_status ?? 'Recorded')} • Code:{' '}
                          {String(dx.structured_data.diagnosis_code ?? '—')}
                        </p>
                      </div>
                    ))}
                  </div>
                )}
              </section>

              <section className="pm-card p-5">
                <div className="mb-3 flex items-center gap-2">
                  <HeartPulse className="h-4 w-4 text-rose-600" />
                  <h3 className="text-sm font-bold text-slate-900">
                    Latest Available Vitals ({lakehouseDerived.vitals.length} total)
                  </h3>
                </div>
                {!lakehouseDerived.latestVital ? (
                  <EmptyState
                    title="No vital signs recorded"
                    description={`No vital sign measurements exist for ${activeId}.`}
                  />
                ) : (
                  <div className="space-y-3">
                    <p className="text-xs text-slate-500">
                      Recorded{' '}
                      {formatDateTime(
                        lakehouseDerived.latestVital.event_date,
                        lakehouseDerived.latestVital.date_precision,
                      )}{' '}
                      ({lakehouseDerived.latestVital.source_record_id})
                    </p>
                    <p className="rounded-lg border border-slate-100 bg-slate-50 p-3 text-xs font-medium text-slate-800">
                      {lakehouseDerived.latestVital.description || lakehouseDerived.latestVital.title}
                    </p>
                    <dl className="grid grid-cols-2 gap-2 text-xs">
                      {Object.entries(lakehouseDerived.latestVital.structured_data)
                        .filter(([key]) => key !== 'date_precision')
                        .map(([key, val]) => (
                          <div key={key} className="rounded bg-slate-50 px-2.5 py-1.5">
                            <dt className="text-[11px] text-slate-500">{key}</dt>
                            <dd className="tabular-nums font-semibold text-slate-900">
                              {val === null || val === undefined ? 'Null' : String(val)}
                            </dd>
                          </div>
                        ))}
                    </dl>
                  </div>
                )}
              </section>

              <section className="pm-card p-5">
                <div className="mb-3 flex items-center gap-2">
                  <Pill className="h-4 w-4 text-indigo-600" />
                  <h3 className="text-sm font-bold text-slate-900">
                    Prescription History ({lakehouseDerived.prescriptions.length})
                  </h3>
                </div>
                {lakehouseDerived.prescriptions.length === 0 ? (
                  <EmptyState
                    title="No prescription records present"
                    description={`No prescription events exist in clinical_events for ${activeId}.`}
                  />
                ) : (
                  <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
                    {lakehouseDerived.prescriptions
                      .slice(-10)
                      .reverse()
                      .map((rx) => (
                        <div
                          key={rx.event_id}
                          className="flex items-start justify-between gap-2 rounded-lg border border-slate-100 bg-slate-50/70 p-2.5 text-xs"
                        >
                          <div>
                            <p className="font-semibold text-slate-900">{rx.title}</p>
                            <p className="mt-0.5 text-slate-600">{rx.description}</p>
                          </div>
                          <span className="tabular-nums shrink-0 text-slate-500">
                            {formatDateOnly(rx.event_date)}
                          </span>
                        </div>
                      ))}
                  </div>
                )}
              </section>

              <section className="pm-card p-5">
                <div className="mb-3 flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <FileCheck2 className="h-4 w-4 text-teal-600" />
                    <h3 className="text-sm font-bold text-slate-900">
                      Insurance Status (Separate Endpoint)
                    </h3>
                  </div>
                  <Link
                    to={`/patients/${activeId}/insurance`}
                    className="text-xs font-semibold text-[#0F766E] hover:underline"
                  >
                    Insurance details
                  </Link>
                </div>
                {!lakehouseState.data.insurance.has_insurance ? (
                  <EmptyState
                    title="No linked insurance coverage"
                    description="This patient has no linked insurance_member_id, policy, or claim records."
                  />
                ) : (
                  <div className="space-y-3 text-xs">
                    <div className="grid grid-cols-2 gap-3 rounded-lg border border-teal-100 bg-teal-50/50 p-3">
                      <div>
                        <p className="text-slate-500">Member ID</p>
                        <p className="font-mono font-bold text-slate-900">
                          {lakehouseState.data.insurance.insurance_member_id}
                        </p>
                      </div>
                      <div>
                        <p className="text-slate-500">Provider</p>
                        <p className="font-semibold text-slate-900">
                          {lakehouseState.data.insurance.insurance_provider ?? '—'}
                        </p>
                      </div>
                      <div>
                        <p className="text-slate-500">Active Policy</p>
                        <p className="font-mono font-semibold text-slate-900">
                          {lakehouseState.data.insurance.policy_number ?? '—'}
                        </p>
                      </div>
                      <div>
                        <p className="text-slate-500">Insurance Events</p>
                        <p className="tabular-nums font-semibold text-slate-900">
                          {lakehouseState.data.insurance.pagination.total}
                        </p>
                      </div>
                    </div>
                  </div>
                )}
              </section>
            </div>

            <section className="pm-card p-5">
              <div className="mb-3 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <FlaskConical className="h-4 w-4 text-teal-600" />
                  <h3 className="text-sm font-bold text-slate-900">
                    Latest Kidney Laboratory Results ({lakehouseState.data.kidney.summary.total_observations} total)
                  </h3>
                </div>
                <Link
                  to={`/patients/${activeId}/kidney`}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-[#0F766E] hover:underline"
                >
                  <Activity className="h-3.5 w-3.5" />
                  Inspect All Kidney Charts
                </Link>
              </div>
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                  <thead className="bg-slate-50 font-semibold text-slate-600 uppercase">
                    <tr>
                      <th className="px-3 py-2.5">Observed</th>
                      <th className="px-3 py-2.5">Test Code</th>
                      <th className="px-3 py-2.5">Test Name</th>
                      <th className="px-3 py-2.5">Value</th>
                      <th className="px-3 py-2.5">Unit</th>
                      <th className="px-3 py-2.5">Ref Range</th>
                      <th className="px-3 py-2.5">Flag</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {lakehouseDerived.latestLabs.map((obs) => (
                      <tr key={obs.result_id}>
                        <td className="tabular-nums px-3 py-2 text-slate-600">
                          {formatDateTime(obs.observed_at_raw ?? obs.observed_at)}
                        </td>
                        <td className="px-3 py-2 font-mono font-semibold text-teal-800">
                          {obs.test_code}
                        </td>
                        <td className="px-3 py-2 text-slate-900">{obs.test_name}</td>
                        <td className="tabular-nums px-3 py-2 font-bold text-slate-900">
                          {obs.result_value !== null
                            ? obs.result_value
                            : (obs.result_text ?? 'Null')}
                        </td>
                        <td className="px-3 py-2 text-slate-600">{obs.unit ?? 'Null'}</td>
                        <td className="px-3 py-2 text-slate-600">
                          {obs.reference_range ?? 'Null'}
                        </td>
                        <td className="px-3 py-2 text-slate-600">
                          {obs.result_flag ?? 'Null'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        ) : null}
      </div>
    </AppShell>
  )
}
