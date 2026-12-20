import {
  AlertCircle,
  AlertTriangle,
  Calendar,
  HeartPulse,
  Info,
  Layers,
  Loader2,
  Play,
  ShieldCheck,
  TrendingUp,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'

import {
  LongitudinalEgfrForecastChart,
  type HistoricalEgfrPoint,
} from '../components/charts/LongitudinalEgfrForecastChart'
import { SearchableMemberSelect } from '../components/common/SearchableMemberSelect'
import { AppShell } from '../components/layout/AppShell'
import { DeteriorationRiskComparisonChart } from '../components/riskInsights/DeteriorationRiskComparisonChart'
import { RevealSection } from '../components/riskInsights/RevealSection'
import { UnderstandingPredictionSection } from '../components/riskInsights/UnderstandingPredictionSection'
import '../components/riskInsights/riskInsights.css'
import {
  usePrefersReducedMotion,
  useRiskCountUp,
} from '../components/riskInsights/useRiskInsightsAnimations'
import { useCohort } from '../hooks/cohortContext'
import { ApiClientError } from '../services/api'
import {
  fetchCareManagementMembers,
  fetchMemberExplainability,
} from '../services/careManagementService'
import {
  fetchEgfrForecast,
  fetchForecastPatientHistory,
} from '../services/forecastService'
import {
  fetchV11PatientFeatures,
  runSyntheticPrediction,
} from '../services/mlService'
import { fetchKidneyObservations } from '../services/patientService'
import type {
  CareManagementMemberSummary,
  ForecastHorizon,
  ForecastPatientHistoryResponse,
  ForecastResponse,
  KidneyObservationsResponse,
  MemberExplainabilityResponse,
  PatientMlFeaturesResponse,
  PredictionResponse,
  UserRiskCategory,
} from '../types/api'
import { formatSignedEgfrDelta } from '../utils/forecastHelpers'
import { formatDateOnly } from '../utils/formatters'
import {
  formatProbabilityPercent,
  mapTierToUserRiskCategory,
  riskCategoryBadgeClass,
} from '../utils/riskMapping'

function deriveSingleReadingEgfrCategory(egfr: number | null): string | null {
  if (egfr === null || !Number.isFinite(egfr)) {
    return null
  }
  if (egfr >= 90) return 'G1'
  if (egfr >= 60) return 'G2'
  if (egfr >= 45) return 'G3a'
  if (egfr >= 30) return 'G3b'
  if (egfr >= 15) return 'G4'
  return 'G5'
}

function formatRiskCategoryTitle(category: UserRiskCategory): string {
  switch (category) {
    case 'HIGH':
      return 'High'
    case 'MEDIUM':
      return 'Medium'
    case 'LOW':
    default:
      return 'Low'
  }
}

function describeInsuranceHorizonRisk(
  horizonDays: 90 | 180,
  probability: number,
  category: UserRiskCategory,
): string {
  const pct = formatProbabilityPercent(probability)
  switch (category) {
    case 'HIGH':
      return `Estimated ${pct} chance of kidney-function deterioration within ${horizonDays} days, placing this member in the high-priority review group.`
    case 'MEDIUM':
      return `Estimated ${pct} chance of kidney-function deterioration within ${horizonDays} days, suggesting closer care-management follow-up.`
    case 'LOW':
    default:
      return `Estimated ${pct} chance of kidney-function deterioration within ${horizonDays} days, remaining in the lower monitoring tier.`
  }
}

function describeForecastTrendPlain(trend: ForecastResponse['forecast_trend']): {
  label: string
  badgeClass: string
} {
  switch (trend) {
    case 'worsening':
      return {
        label: 'Declining',
        badgeClass: 'bg-rose-100 text-rose-800 ring-1 ring-rose-300',
      }
    case 'improving':
      return {
        label: 'Improving',
        badgeClass: 'bg-emerald-100 text-emerald-800 ring-1 ring-emerald-300',
      }
    case 'stable':
    default:
      return {
        label: 'Stable',
        badgeClass: 'bg-sky-100 text-[#0369A1] ring-1 ring-sky-200',
      }
  }
}

function PredictionLoadingSkeletons({ memberId }: { memberId: string }) {
  return (
    <div
      aria-busy="true"
      aria-label={`Running prediction for ${memberId}`}
      className="space-y-6"
    >
      {/* Risk skeleton */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="pm-cri-skeleton h-4 w-56 rounded" />
        <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="pm-cri-skeleton h-36 rounded-xl" />
          <div className="pm-cri-skeleton h-36 rounded-xl" />
        </div>
        <div className="pm-cri-skeleton mt-4 h-64 rounded-xl" />
      </div>

      {/* Forecast skeleton */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="pm-cri-skeleton h-4 w-60 rounded" />
        <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <div className="pm-cri-skeleton h-24 rounded-xl" />
          <div className="pm-cri-skeleton h-24 rounded-xl" />
          <div className="pm-cri-skeleton h-24 rounded-xl" />
          <div className="pm-cri-skeleton h-24 rounded-xl" />
        </div>
        <div className="pm-cri-skeleton mt-4 h-64 rounded-xl" />
      </div>

      {/* Explanation skeleton */}
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="pm-cri-skeleton h-4 w-52 rounded" />
        <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="pm-cri-skeleton h-28 rounded-xl" />
          <div className="pm-cri-skeleton h-28 rounded-xl" />
        </div>
        <div className="pm-cri-skeleton mt-4 h-40 rounded-xl" />
      </div>
    </div>
  )
}

function RiskHorizonCard({
  horizonDays,
  probability,
  category,
  accentClass,
  cardAnimClass,
}: {
  horizonDays: 90 | 180
  probability: number
  category: UserRiskCategory
  accentClass: string
  cardAnimClass: string
}) {
  const animatedPct = useRiskCountUp(Number((probability * 100).toFixed(2)), 520)
  const displayPct = animatedPct !== null ? `${animatedPct.toFixed(2)}%` : formatProbabilityPercent(probability)

  return (
    <article
      className={`${cardAnimClass} pm-cri-card-hover rounded-xl border border-slate-200 bg-white p-5 shadow-xs`}
    >
      <div className="flex items-start justify-between gap-2">
        <div>
          <span className={`text-[11px] font-bold tracking-wide uppercase ${accentClass}`}>
            {horizonDays}-Day Outlook
          </span>
          <h3 className="mt-0.5 text-base font-bold text-[#0B1B34]">{horizonDays}-Day Risk</h3>
        </div>
        <span
          data-testid={`risk-category-${horizonDays}d`}
          className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-bold ${riskCategoryBadgeClass(
            category,
          )}`}
        >
          {formatRiskCategoryTitle(category)}
        </span>
      </div>

      <p
        data-testid={`risk-prob-${horizonDays}d`}
        className="tabular-nums mt-3 text-3xl font-extrabold tracking-tight text-[#0B1B34]"
      >
        {displayPct}
      </p>

      <p className="mt-2.5 text-xs leading-relaxed text-slate-600">
        {describeInsuranceHorizonRisk(horizonDays, probability, category)}
      </p>
    </article>
  )
}

interface ClinicalSnapshotState {
  patientId: string
  loading: boolean
  error: string | null
  featuresInfo: PatientMlFeaturesResponse | null
  kidneyObs: KidneyObservationsResponse | null
}

interface PredictionBundleState {
  patientId: string
  hasRun: boolean
  running: boolean
  prediction: PredictionResponse | null
  predictionError: string | null
  ineligibleReasons: string[]
  forecastHorizon: ForecastHorizon
  forecastLoading: boolean
  forecast: ForecastResponse | null
  forecastError: { code: string; message: string; status: number | null } | null
  forecastHistory: ForecastPatientHistoryResponse | null
  explainability: MemberExplainabilityResponse | null
  explainabilityError: string | null
}

export function CkdRiskAndInsights() {
  const [searchParams, setSearchParams] = useSearchParams()
  const {
    patients,
    patientsError,
    operationalPatients,
    operationalLoading,
    operationalError,
    selectedPatientId,
    setSelectedPatientId,
  } = useCohort()

  const prefersReduced = usePrefersReducedMotion()

  const selectorPatients = operationalPatients.length > 0 ? operationalPatients : patients
  const selectorLoading =
    operationalPatients.length > 0 ? false : operationalLoading && patients.length === 0
  const selectorError =
    operationalPatients.length > 0
      ? null
      : operationalError && patients.length === 0
        ? operationalError
        : patients.length === 0
          ? patientsError
          : null

  const queryPatient = searchParams.get('patient') ?? ''

  const activePatientId = useMemo(() => {
    if (queryPatient && selectorPatients.some((p) => p.patient_id === queryPatient)) {
      return queryPatient
    }
    if (queryPatient && /^(PAT|HP)\d+/i.test(queryPatient.trim())) {
      return queryPatient.trim()
    }
    if (
      selectedPatientId &&
      selectorPatients.some((p) => p.patient_id === selectedPatientId)
    ) {
      return selectedPatientId
    }
    return selectorPatients[0]?.patient_id ?? selectedPatientId ?? ''
  }, [queryPatient, selectorPatients, selectedPatientId])

  useEffect(() => {
    if (
      queryPatient &&
      queryPatient !== selectedPatientId &&
      selectorPatients.some((p) => p.patient_id === queryPatient)
    ) {
      setSelectedPatientId(queryPatient)
    }
  }, [queryPatient, selectedPatientId, selectorPatients, setSelectedPatientId])

  // Cache care-management summary list once to show confirmed CKD stage & baseline tags smoothly
  const [careMemberById, setCareMemberById] = useState<
    Record<string, CareManagementMemberSummary>
  >({})

  useEffect(() => {
    const controller = new AbortController()
    void fetchCareManagementMembers({ limit: 100, offset: 0 }, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return
        const mapped: Record<string, CareManagementMemberSummary> = {}
        for (const m of res.members) {
          mapped[m.patient_id] = m
        }
        setCareMemberById(mapped)
      })
      .catch(() => {
        // Non-blocking: baseline metadata also loads directly per patient below
      })
    return () => controller.abort()
  }, [])

  // Clinical baseline state (loads automatically on member change)
  const [clinicalState, setClinicalState] = useState<ClinicalSnapshotState>({
    patientId: '',
    loading: false,
    error: null,
    featuresInfo: null,
    kidneyObs: null,
  })

  // Prediction, Forecast & XAI bundle (triggered on Run Prediction click; cleared on patient change)
  const [bundle, setBundle] = useState<PredictionBundleState>({
    patientId: '',
    hasRun: false,
    running: false,
    prediction: null,
    predictionError: null,
    ineligibleReasons: [],
    forecastHorizon: '180d',
    forecastLoading: false,
    forecast: null,
    forecastError: null,
    forecastHistory: null,
    explainability: null,
    explainabilityError: null,
  })

  const runAbortRef = useRef<AbortController | null>(null)
  const horizonAbortRef = useRef<AbortController | null>(null)

  useEffect(() => {
    runAbortRef.current?.abort()
    horizonAbortRef.current?.abort()

    if (!activePatientId) {
      return
    }

    const controller = new AbortController()

    void (async () => {
      await Promise.resolve()
      if (controller.signal.aborted) {
        return
      }
      setBundle((prev) => ({
        ...prev,
        patientId: activePatientId,
        hasRun: false,
        running: false,
        prediction: null,
        predictionError: null,
        ineligibleReasons: [],
        forecastLoading: false,
        forecast: null,
        forecastError: null,
        forecastHistory: null,
        explainability: null,
        explainabilityError: null,
      }))
      setClinicalState({
        patientId: activePatientId,
        loading: true,
        error: null,
        featuresInfo: null,
        kidneyObs: null,
      })

      const [featRes, kidneyRes] = await Promise.allSettled([
        fetchV11PatientFeatures(activePatientId, controller.signal),
        fetchKidneyObservations(activePatientId, { limit: 2000 }, controller.signal),
      ])
      if (controller.signal.aborted) {
        return
      }
      const featuresInfo = featRes.status === 'fulfilled' ? featRes.value : null
      const kidneyObs = kidneyRes.status === 'fulfilled' ? kidneyRes.value : null
      const error =
        featRes.status === 'rejected' && kidneyRes.status === 'rejected'
          ? featRes.reason instanceof Error
            ? featRes.reason.message
            : 'Unable to load current kidney health records.'
          : null

      setClinicalState({
        patientId: activePatientId,
        loading: false,
        error,
        featuresInfo,
        kidneyObs,
      })
    })()

    return () => controller.abort()
  }, [activePatientId])

  useEffect(() => {
    return () => {
      runAbortRef.current?.abort()
      horizonAbortRef.current?.abort()
    }
  }, [])

  const activeClinical =
    clinicalState.patientId === activePatientId ? clinicalState : null
  const activeBundle = bundle.patientId === activePatientId ? bundle : null

  const selectedMemberSummary =
    selectorPatients.find((p) => p.patient_id === activePatientId) ?? null
  const cachedCareMember = activePatientId ? careMemberById[activePatientId] ?? null : null

  // Derive Current Kidney Health values strictly from member's available data
  const latestKhEgfr = useMemo(() => {
    const summaryLatest = activeClinical?.kidneyObs?.summary.latest_measurements?.find(
      (m) => m.test_code.toUpperCase() === 'EGFR' && m.available,
    )
    if (summaryLatest && summaryLatest.result_value !== null) {
      return {
        value: summaryLatest.result_value,
        date: summaryLatest.observed_at,
      }
    }
    const obsList = activeClinical?.kidneyObs?.observations ?? []
    const egfrObs = obsList
      .filter((o) => o.test_code.toUpperCase() === 'EGFR' && o.result_value !== null)
      .sort((a, b) => (b.observed_at ?? '').localeCompare(a.observed_at ?? ''))
    if (egfrObs.length > 0 && egfrObs[0].result_value !== null) {
      return {
        value: egfrObs[0].result_value,
        date: egfrObs[0].observed_at,
      }
    }
    return null
  }, [activeClinical?.kidneyObs])

  const latestObservationDateAny = useMemo(() => {
    if (latestKhEgfr?.date) {
      return latestKhEgfr.date
    }
    const obsList = activeClinical?.kidneyObs?.observations ?? []
    const dated = obsList
      .map((o) => o.observed_at)
      .filter((d): d is string => Boolean(d))
      .sort((a, b) => b.localeCompare(a))
    if (dated.length > 0) {
      return dated[0]
    }
    return activeClinical?.featuresInfo?.index_datetime ?? null
  }, [latestKhEgfr, activeClinical?.kidneyObs, activeClinical?.featuresInfo?.index_datetime])

  const latestObservedEgfr: number | null =
    latestKhEgfr?.value ??
    activeClinical?.featuresInfo?.latest_egfr ??
    cachedCareMember?.latest_egfr ??
    null

  const confirmedCkdStage: string | null =
    activeClinical?.featuresInfo?.confirmed_ckd_stage ??
    cachedCareMember?.confirmed_ckd_stage ??
    null

  const latestEgfrCategory: string | null =
    latestKhEgfr?.value !== undefined
      ? deriveSingleReadingEgfrCategory(latestKhEgfr.value)
      : (activeClinical?.featuresInfo?.latest_egfr_category ??
          cachedCareMember?.latest_egfr_category ??
          deriveSingleReadingEgfrCategory(latestObservedEgfr))

  const memberName =
    selectedMemberSummary?.patient_name ??
    activeClinical?.featuresInfo?.patient_name ??
    cachedCareMember?.patient_name ??
    null

  const handleSelectMember = (nextId: string) => {
    if (!nextId) {
      return
    }
    setSelectedPatientId(nextId)
    setSearchParams({ patient: nextId }, { replace: true })
  }

  const handleRunPrediction = useCallback(async () => {
    if (!activePatientId) {
      return
    }
    const targetId = activePatientId
    const horizonToUse = bundle.forecastHorizon

    runAbortRef.current?.abort()
    horizonAbortRef.current?.abort()
    const controller = new AbortController()
    runAbortRef.current = controller

    setBundle({
      patientId: targetId,
      hasRun: true,
      running: true,
      prediction: null,
      predictionError: null,
      ineligibleReasons: [],
      forecastHorizon: horizonToUse,
      forecastLoading: true,
      forecast: null,
      forecastError: null,
      forecastHistory: null,
      explainability: null,
      explainabilityError: null,
    })

    // Ensure baseline features are available for Module 11
    let featuresInfo = activeClinical?.featuresInfo ?? null
    let featuresFetchError: string | null = null
    if (!featuresInfo || featuresInfo.patient_id !== targetId) {
      try {
        featuresInfo = await fetchV11PatientFeatures(targetId, controller.signal)
        if (!controller.signal.aborted) {
          setClinicalState((prev) =>
            prev.patientId === targetId
              ? { ...prev, featuresInfo }
              : prev,
          )
        }
      } catch (err) {
        featuresFetchError =
          err instanceof Error ? err.message : 'Unable to retrieve member prediction inputs.'
      }
    }

    if (controller.signal.aborted) {
      return
    }

    const predPromise = (async (): Promise<{
      prediction: PredictionResponse | null
      error: string | null
      ineligible: string[]
    }> => {
      if (featuresFetchError) {
        return { prediction: null, error: featuresFetchError, ineligible: [] }
      }
      if (!featuresInfo || !featuresInfo.eligible || !featuresInfo.features) {
        return {
          prediction: null,
          error: null,
          ineligible:
            featuresInfo?.ineligibility_reasons.length
              ? featuresInfo.ineligibility_reasons
              : ['Required clinical inputs for deterioration risk prediction are unavailable.'],
        }
      }
      const pred = await runSyntheticPrediction({
        patient_ref: featuresInfo.patient_ref,
        operating_mode: 'screening',
        features: featuresInfo.features,
      })
      return { prediction: pred, error: null, ineligible: [] }
    })()

    const [predSettled, fcSettled, histSettled, xaiSettled] = await Promise.allSettled([
      predPromise,
      fetchEgfrForecast(
        {
          patient_ref: targetId,
          horizon: horizonToUse,
          interval_level: 90,
          coverage_mode: 'patient_weighted_marginal',
        },
        controller.signal,
      ),
      fetchForecastPatientHistory(targetId, null, controller.signal),
      fetchMemberExplainability(targetId, controller.signal),
    ])

    if (controller.signal.aborted) {
      return
    }

    const predictionResult =
      predSettled.status === 'fulfilled'
        ? predSettled.value
        : {
            prediction: null,
            error:
              predSettled.reason instanceof Error
                ? predSettled.reason.message
                : 'Unable to run deterioration risk prediction.',
            ineligible: [] as string[],
          }

    let forecast: ForecastResponse | null = null
    let forecastError: PredictionBundleState['forecastError'] = null
    if (fcSettled.status === 'fulfilled') {
      forecast = fcSettled.value
    } else if (fcSettled.reason instanceof ApiClientError) {
      forecastError = {
        code: fcSettled.reason.code,
        message: fcSettled.reason.message,
        status: fcSettled.reason.status,
      }
    } else {
      forecastError = {
        code: 'FORECAST_UNAVAILABLE',
        message:
          fcSettled.reason instanceof Error
            ? fcSettled.reason.message
            : 'Unable to generate future kidney-function forecast.',
        status: null,
      }
    }

    const forecastHistory =
      histSettled.status === 'fulfilled' ? histSettled.value : null

    const explainability =
      xaiSettled.status === 'fulfilled' ? xaiSettled.value : null
    const explainabilityError =
      xaiSettled.status === 'rejected'
        ? xaiSettled.reason instanceof Error
          ? xaiSettled.reason.message
          : 'Explanation details are temporarily unavailable.'
        : null

    setBundle({
      patientId: targetId,
      hasRun: true,
      running: false,
      prediction: predictionResult.prediction,
      predictionError: predictionResult.error,
      ineligibleReasons: predictionResult.ineligible,
      forecastHorizon: horizonToUse,
      forecastLoading: false,
      forecast,
      forecastError,
      forecastHistory,
      explainability,
      explainabilityError,
    })
  }, [activePatientId, activeClinical?.featuresInfo, bundle.forecastHorizon])

  const handleForecastHorizonChange = async (nextHorizon: ForecastHorizon) => {
    setBundle((prev) => ({
      ...prev,
      forecastHorizon: nextHorizon,
    }))
    if (!activeBundle?.hasRun || !activePatientId) {
      return
    }
    const targetId = activePatientId
    horizonAbortRef.current?.abort()
    const controller = new AbortController()
    horizonAbortRef.current = controller

    setBundle((prev) =>
      prev.patientId === targetId
        ? { ...prev, forecastHorizon: nextHorizon, forecastLoading: true, forecastError: null }
        : prev,
    )

    try {
      const resp = await fetchEgfrForecast(
        {
          patient_ref: targetId,
          horizon: nextHorizon,
          interval_level: 90,
          coverage_mode: 'patient_weighted_marginal',
        },
        controller.signal,
      )
      if (controller.signal.aborted) return
      setBundle((prev) =>
        prev.patientId === targetId
          ? {
              ...prev,
              forecastHorizon: nextHorizon,
              forecastLoading: false,
              forecast: resp,
              forecastError: null,
            }
          : prev,
      )
    } catch (err) {
      if (controller.signal.aborted) return
      const formattedErr =
        err instanceof ApiClientError
          ? { code: err.code, message: err.message, status: err.status }
          : {
              code: 'FORECAST_UNAVAILABLE',
              message:
                err instanceof Error ? err.message : 'Unable to update forecast horizon.',
              status: null,
            }
      setBundle((prev) =>
        prev.patientId === targetId
          ? {
              ...prev,
              forecastHorizon: nextHorizon,
              forecastLoading: false,
              forecast: null,
              forecastError: formattedErr,
            }
          : prev,
      )
    }
  }

  // Historical eGFR points for forecast chart (observed prior labs up to index_date; never fabricated)
  const historicalChartPoints: HistoricalEgfrPoint[] = useMemo(() => {
    const fc = activeBundle?.forecast
    if (!fc) return []
    const histObs = activeBundle?.forecastHistory?.observed_egfr ?? []
    if (histObs.length > 0) {
      return histObs
        .filter((pt) => pt.collection_datetime && pt.value !== null)
        .map((pt) => ({
          date: pt.collection_datetime as string,
          egfr: pt.value as number,
          encounterType: pt.encounter_type,
          unit: pt.unit,
        }))
    }
    const cutoff = fc.index_date.slice(0, 10)
    const fallbackObs = activeClinical?.kidneyObs?.observations ?? []
    return fallbackObs
      .filter(
        (o) =>
          o.test_code.toUpperCase() === 'EGFR' &&
          o.result_value !== null &&
          o.observed_at &&
          o.observed_at.slice(0, 10) <= cutoff,
      )
      .map((o) => ({
        date: o.observed_at as string,
        egfr: o.result_value as number,
        unit: o.unit,
      }))
  }, [activeBundle?.forecast, activeBundle?.forecastHistory?.observed_egfr, activeClinical?.kidneyObs])

  const cat90 = activeBundle?.prediction
    ? mapTierToUserRiskCategory(activeBundle.prediction.horizon_90d.operational_risk_tier)
    : null
  const cat180 = activeBundle?.prediction
    ? mapTierToUserRiskCategory(activeBundle.prediction.horizon_180d.operational_risk_tier)
    : null

  const stageAndReadingDiffer =
    Boolean(confirmedCkdStage && latestEgfrCategory) && confirmedCkdStage !== latestEgfrCategory

  return (
    <AppShell
      title="CKD Risk & Insights"
      subtitle="Understand a member's current kidney health, estimated deterioration risk and future kidney function."
      breadcrumbs={[{ label: 'Overview', to: '/' }, { label: 'CKD Risk & Insights' }]}
      hideSystemTelemetry
    >
      <div className="pm-cri-page min-w-0 space-y-6">
        {/* 2. MEMBER SELECTION */}
        <section
          aria-label="Member Selection"
          className="pm-card rounded-2xl border border-slate-200 bg-white p-5 shadow-xs"
        >
          <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
            <div className="min-w-0 flex-1 space-y-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-teal-50 text-[#0F766E] ring-1 ring-teal-200">
                  <ShieldCheck className="h-4 w-4" aria-hidden="true" />
                </span>
                <h2 className="text-xs font-bold tracking-wide text-[#0B1B34] uppercase">
                  Select Member
                </h2>
                {selectorPatients.length > 0 && (
                  <span className="tabular-nums rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold text-slate-600">
                    {selectorPatients.length} Members
                  </span>
                )}
              </div>

              {selectorLoading ? (
                <div className="flex flex-wrap gap-2">
                  <div className="pm-cri-skeleton h-9 w-52 rounded-lg" />
                  <div className="pm-cri-skeleton h-9 w-64 rounded-lg" />
                </div>
              ) : selectorError ? (
                <div
                  role="alert"
                  className="rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-800"
                >
                  Unable to load the operational member list: {selectorError.message}
                </div>
              ) : (
                <SearchableMemberSelect
                  members={selectorPatients}
                  selectedPatientId={activePatientId}
                  onSelectPatient={handleSelectMember}
                  disabled={Boolean(activeBundle?.running)}
                  selectId="ckd-risk-insights-member-select"
                  selectAriaLabel="Select member"
                  searchAriaLabel="Search member by ID or name"
                />
              )}

              {activePatientId && (
                <div
                  key={activePatientId}
                  className="pm-cri-member-switch flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1.5 text-xs text-slate-600"
                >
                  <span
                    data-testid="selected-member-id"
                    className="font-mono font-bold text-[#0B1B34]"
                  >
                    {activePatientId}
                  </span>
                  {memberName && (
                    <>
                      <span className="text-slate-300" aria-hidden="true">
                        •
                      </span>
                      <span data-testid="selected-member-name" className="font-semibold text-[#0B1B34]">
                        {memberName}
                      </span>
                    </>
                  )}
                  <span className="text-slate-300" aria-hidden="true">
                    •
                  </span>
                  <span>
                    Confirmed Stage:{' '}
                    <strong className="text-[#0B1B34]">
                      {confirmedCkdStage ?? (activeClinical?.loading ? 'Loading...' : 'Not confirmed')}
                    </strong>
                  </span>
                  <span className="text-slate-300" aria-hidden="true">
                    •
                  </span>
                  <span className="tabular-nums">
                    Latest eGFR:{' '}
                    <strong className="text-[#0B1B34]">
                      {latestObservedEgfr !== null
                        ? `${latestObservedEgfr.toFixed(1)} mL/min/1.73 m²`
                        : activeClinical?.loading
                          ? 'Loading...'
                          : 'Not available'}
                    </strong>
                    {latestObservationDateAny
                      ? ` (${formatDateOnly(latestObservationDateAny)})`
                      : ''}
                  </span>
                </div>
              )}
            </div>

            <div className="flex shrink-0 items-center lg:pl-4">
              <button
                type="button"
                onClick={() => void handleRunPrediction()}
                disabled={!activePatientId || Boolean(activeBundle?.running) || selectorLoading}
                className="pm-cri-btn pm-focus-ring inline-flex w-full items-center justify-center gap-2 rounded-xl bg-[#0F766E] px-5 py-2.5 text-sm font-semibold text-white shadow-xs hover:bg-[#0D655E] disabled:cursor-not-allowed disabled:opacity-60 lg:w-auto"
              >
                {activeBundle?.running ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                    <span>Running Prediction...</span>
                  </>
                ) : (
                  <>
                    <Play className="h-4 w-4" aria-hidden="true" />
                    <span>Run Prediction</span>
                  </>
                )}
              </button>
            </div>
          </div>
        </section>

        {/* 3. CURRENT KIDNEY HEALTH */}
        <section aria-labelledby="current-kidney-health-heading" className="space-y-3.5">
          <div>
            <h2
              id="current-kidney-health-heading"
              className="text-base font-bold text-[#0B1B34]"
            >
              Current Kidney Health
            </h2>
            <p className="mt-0.5 text-xs text-slate-600">
              Latest observed kidney measurements and historical confirmed CKD diagnosis status.
            </p>
          </div>

          {activeClinical?.loading ? (
            <div
              aria-busy="true"
              aria-label="Loading current kidney health"
              className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4"
            >
              {[0, 1, 2, 3].map((idx) => (
                <div key={idx} className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
                  <div className="pm-cri-skeleton h-3.5 w-28 rounded" />
                  <div className="pm-cri-skeleton mt-3 h-7 w-24 rounded" />
                  <div className="pm-cri-skeleton mt-3 h-3 w-36 rounded" />
                </div>
              ))}
            </div>
          ) : activeClinical?.error ? (
            <div
              role="alert"
              className="rounded-xl border border-rose-200 bg-rose-50/70 p-4 text-xs text-rose-900"
            >
              {activeClinical.error}
            </div>
          ) : (
            <div
              key={`ckh-${activePatientId}`}
              className="pm-cri-member-switch space-y-3"
            >
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
                <article className="pm-cri-card-stagger-1 pm-cri-card-hover rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
                  <div className="flex items-start justify-between gap-2">
                    <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">
                      Latest Observed eGFR
                    </p>
                    <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-teal-50 text-[#0F766E] ring-1 ring-teal-200">
                      <HeartPulse className="h-4 w-4" aria-hidden="true" />
                    </span>
                  </div>
                  <p
                    data-testid="ckh-latest-egfr"
                    className="tabular-nums mt-2 text-2xl font-bold text-[#0B1B34]"
                  >
                    {latestObservedEgfr !== null ? latestObservedEgfr.toFixed(1) : 'Not available'}
                  </p>
                  <p className="mt-1 text-xs text-slate-500">
                    {latestObservedEgfr !== null
                      ? `mL/min/1.73 m²${latestKhEgfr?.date ? ` · ${formatDateOnly(latestKhEgfr.date)}` : ''}`
                      : 'No eGFR result on file'}
                  </p>
                </article>

                <article className="pm-cri-card-stagger-2 pm-cri-card-hover rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
                  <div className="flex items-start justify-between gap-2">
                    <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">
                      Confirmed CKD Stage
                    </p>
                    <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-sky-50 text-[#0369A1] ring-1 ring-sky-200">
                      <ShieldCheck className="h-4 w-4" aria-hidden="true" />
                    </span>
                  </div>
                  <p
                    data-testid="ckh-confirmed-stage"
                    className="mt-2 text-2xl font-bold text-[#0B1B34]"
                  >
                    {confirmedCkdStage ?? 'Not confirmed'}
                  </p>
                  <p className="mt-1 text-xs text-slate-500">
                    Historical persistent CKD diagnosis (≥ 90 days)
                  </p>
                </article>

                <article className="pm-cri-card-stagger-3 pm-cri-card-hover rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
                  <div className="flex items-start justify-between gap-2">
                    <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">
                      Latest eGFR Category
                    </p>
                    <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-700 ring-1 ring-slate-200">
                      <Layers className="h-4 w-4" aria-hidden="true" />
                    </span>
                  </div>
                  <p
                    data-testid="ckh-latest-category"
                    className="mt-2 text-2xl font-bold text-[#0B1B34]"
                  >
                    {latestEgfrCategory ?? 'Not available'}
                  </p>
                  <p className="mt-1 text-xs text-slate-500">
                    Based on latest single reading (not a diagnosis)
                  </p>
                </article>

                <article className="pm-cri-card-stagger-4 pm-cri-card-hover rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
                  <div className="flex items-start justify-between gap-2">
                    <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">
                      Last Measurement Date
                    </p>
                    <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-indigo-50 text-indigo-700 ring-1 ring-indigo-200">
                      <Calendar className="h-4 w-4" aria-hidden="true" />
                    </span>
                  </div>
                  <p
                    data-testid="ckh-last-date"
                    className="tabular-nums mt-2 text-2xl font-bold text-[#0B1B34]"
                  >
                    {latestObservationDateAny
                      ? formatDateOnly(latestObservationDateAny)
                      : 'Not available'}
                  </p>
                  <p className="mt-1 text-xs text-slate-500">
                    Most recent kidney laboratory record
                  </p>
                </article>
              </div>

              {stageAndReadingDiffer && (
                <div className="flex items-start gap-2.5 rounded-xl border border-sky-200 bg-sky-50/70 px-4 py-3 text-xs text-sky-950">
                  <Info className="mt-0.5 h-4 w-4 shrink-0 text-[#0369A1]" aria-hidden="true" />
                  <span>
                    <strong>Confirmed CKD Stage ({confirmedCkdStage})</strong> reflects a sustained
                    historical diagnosis, whereas{' '}
                    <strong>Latest eGFR Category ({latestEgfrCategory})</strong> reflects only the
                    most recent single lab measurement.
                  </span>
                </div>
              )}
            </div>
          )}
        </section>

        {/* Prompt / Loading / Full Prediction Results (Sections 4, 5, 6 in exact order) */}
        {!activeBundle?.hasRun ? (
          <section
            aria-label="Prediction prompt"
            className="rounded-2xl border border-dashed border-slate-300 bg-white p-8 text-center shadow-xs"
          >
            <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-full bg-teal-50 text-[#0F766E] ring-1 ring-teal-200">
              <TrendingUp className="h-5 w-5" aria-hidden="true" />
            </div>
            <h3 className="mt-3 text-sm font-bold text-[#0B1B34]">
              Ready to evaluate {memberName ? `${memberName} (${activePatientId})` : activePatientId || 'a member'}
            </h3>
            <p className="mx-auto mt-1 max-w-xl text-xs text-slate-600">
              Click <strong>Run Prediction</strong> to generate 90-day and 180-day CKD deterioration
              risk estimates, view the future kidney-function forecast, and inspect the key
              contributing factors.
            </p>
          </section>
        ) : activeBundle.running ? (
          <PredictionLoadingSkeletons memberId={activePatientId} />
        ) : (
          <div
            key={`results-${activePatientId}`}
            className="pm-cri-member-switch space-y-6"
          >
            {/* 4. FUTURE CKD DETERIORATION RISK — MODULE 11 */}
            <RevealSection>
              <section
                aria-labelledby="future-deterioration-risk-heading"
                className="space-y-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs"
              >
                <div className="border-b border-slate-100 pb-4">
                  <h2
                    id="future-deterioration-risk-heading"
                    className="text-base font-bold text-[#0B1B34]"
                  >
                    Future CKD Deterioration Risk
                  </h2>
                  <p className="mt-1 text-xs text-slate-600">
                    Calibrated 90-day and 180-day risk estimates of kidney-function deterioration.
                  </p>
                </div>

                {activeBundle.predictionError ? (
                  <div
                    role="alert"
                    className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 p-4 text-xs text-rose-900"
                  >
                    <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-700" aria-hidden="true" />
                    <div>
                      <p className="font-semibold">Deterioration Risk Prediction Failed</p>
                      <p className="mt-1">{activeBundle.predictionError}</p>
                    </div>
                  </div>
                ) : activeBundle.ineligibleReasons.length > 0 ? (
                  <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-4 text-xs text-amber-950">
                    <div className="flex items-start gap-2.5">
                      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
                      <div>
                        <p className="font-bold">
                          Deterioration Risk Prediction Unavailable for {activePatientId}
                        </p>
                        <ul className="mt-1.5 list-disc space-y-1 pl-4">
                          {activeBundle.ineligibleReasons.map((reason) => (
                            <li key={reason}>{reason}</li>
                          ))}
                        </ul>
                      </div>
                    </div>
                  </div>
                ) : activeBundle.prediction && cat90 && cat180 ? (
                  <div className="space-y-5">
                    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                      <RiskHorizonCard
                        horizonDays={90}
                        probability={activeBundle.prediction.horizon_90d_probability}
                        category={cat90}
                        accentClass="text-[#0369A1]"
                        cardAnimClass="pm-cri-risk-card-1"
                      />
                      <RiskHorizonCard
                        horizonDays={180}
                        probability={activeBundle.prediction.horizon_180d_probability}
                        category={cat180}
                        accentClass="text-[#0F766E]"
                        cardAnimClass="pm-cri-risk-card-2"
                      />
                    </div>

                    <DeteriorationRiskComparisonChart
                      prob90d={activeBundle.prediction.horizon_90d_probability}
                      prob180d={activeBundle.prediction.horizon_180d_probability}
                      category90d={cat90}
                      category180d={cat180}
                    />
                  </div>
                ) : null}
              </section>
            </RevealSection>

            {/* 5. FUTURE KIDNEY FUNCTION FORECAST — MODULE 13 */}
            <RevealSection>
              <section
                aria-labelledby="future-kidney-forecast-heading"
                className="space-y-5 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs"
              >
                <div className="flex flex-col justify-between gap-4 border-b border-slate-100 pb-4 sm:flex-row sm:items-center">
                  <div>
                    <h2
                      id="future-kidney-forecast-heading"
                      className="text-base font-bold text-[#0B1B34]"
                    >
                      Future Kidney Function Forecast
                    </h2>
                    <p className="mt-1 text-xs text-slate-600">
                      Estimated future eGFR with 90% prediction interval based on observed lab
                      history.
                    </p>
                  </div>

                  <div
                    role="group"
                    aria-label="Forecast Horizon Selection"
                    className="inline-flex shrink-0 items-center rounded-xl border border-slate-200 bg-slate-50 p-1"
                  >
                    {(['180d', '90d'] as const).map((h) => {
                      const active = activeBundle.forecastHorizon === h
                      return (
                        <button
                          key={h}
                          type="button"
                          aria-pressed={active}
                          disabled={activeBundle.forecastLoading}
                          onClick={() => void handleForecastHorizonChange(h)}
                          className={`pm-cri-btn pm-focus-ring rounded-lg px-3 py-1.5 text-xs font-semibold ${
                            active
                              ? 'bg-[#0F766E] text-white shadow-xs'
                              : 'text-slate-700 hover:bg-slate-200/60'
                          }`}
                        >
                          {h === '180d' ? '180 Days (Primary)' : '90 Days'}
                        </button>
                      )
                    })}
                  </div>
                </div>

                {activeBundle.forecastLoading ? (
                  <div className="space-y-4" aria-busy="true" aria-label="Loading eGFR forecast">
                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
                      <div className="pm-cri-skeleton h-24 rounded-xl" />
                      <div className="pm-cri-skeleton h-24 rounded-xl" />
                      <div className="pm-cri-skeleton h-24 rounded-xl" />
                      <div className="pm-cri-skeleton h-24 rounded-xl" />
                    </div>
                    <div className="pm-cri-skeleton h-64 rounded-xl" />
                  </div>
                ) : activeBundle.forecastError ? (
                  <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-6 text-center">
                    <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-full bg-slate-100 text-slate-500">
                      <TrendingUp className="h-5 w-5" aria-hidden="true" />
                    </div>
                    <p className="mt-3 text-sm font-semibold text-[#0B1B34]">
                      Future kidney-function forecast is not available for this member
                    </p>
                    <p className="mx-auto mt-1 max-w-xl text-xs text-slate-600">
                      {activeBundle.forecastError.code === 'PATIENT_OUTSIDE_FORECASTING_COHORT'
                        ? 'This member does not have sufficient longitudinal baseline kidney measurements required for a future eGFR trajectory forecast.'
                        : activeBundle.forecastError.message}
                    </p>
                  </div>
                ) : activeBundle.forecast ? (
                  <div className="space-y-5">
                    {(() => {
                      const fc = activeBundle.forecast
                      const trend = describeForecastTrendPlain(fc.forecast_trend)
                      return (
                        <>
                          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
                            <article className="pm-cri-interval-card pm-cri-card-hover rounded-xl border border-teal-200/80 bg-teal-50/40 p-4">
                              <p className="text-[11px] font-bold tracking-wide text-[#0F766E] uppercase">
                                Latest Observed eGFR
                              </p>
                              <p
                                data-testid="fc-latest-egfr"
                                className="tabular-nums mt-2 text-2xl font-bold text-[#0B1B34]"
                              >
                                {fc.latest_observed_egfr.toFixed(1)}{' '}
                                <span className="text-xs font-semibold text-slate-500">
                                  mL/min/1.73 m²
                                </span>
                              </p>
                              <p className="mt-1 text-xs text-slate-600">
                                Index date: {formatDateOnly(fc.index_date)}
                              </p>
                            </article>

                            <article className="pm-cri-interval-card pm-cri-card-hover rounded-xl border border-sky-200/80 bg-sky-50/50 p-4">
                              <div className="flex items-center justify-between gap-2">
                                <p className="text-[11px] font-bold tracking-wide text-[#0369A1] uppercase">
                                  Predicted Future eGFR
                                </p>
                                <span
                                  className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${trend.badgeClass}`}
                                >
                                  {trend.label}
                                </span>
                              </div>
                              <p
                                data-testid="fc-predicted-egfr"
                                className="tabular-nums mt-2 text-2xl font-bold text-[#0B1B34]"
                              >
                                {fc.predicted_future_egfr.toFixed(1)}{' '}
                                <span className="text-xs font-semibold text-slate-500">
                                  mL/min/1.73 m²
                                </span>
                              </p>
                              <p className="mt-1 text-xs text-slate-600">
                                Expected change: <strong>{formatSignedEgfrDelta(fc.predicted_egfr_change)}</strong>
                              </p>
                            </article>

                            <article className="pm-cri-interval-card pm-cri-card-hover rounded-xl border border-slate-200 bg-slate-50/70 p-4">
                              <p className="text-[11px] font-bold tracking-wide text-slate-600 uppercase">
                                Predicted Future G Category
                              </p>
                              <p
                                data-testid="fc-predicted-gcat"
                                className="mt-2 text-2xl font-bold text-[#0B1B34]"
                              >
                                {fc.predicted_ckd_g_category}
                              </p>
                              <p className="mt-1 text-xs text-slate-500">
                                Projected band at {fc.horizon_days} days (estimate only)
                              </p>
                            </article>

                            <article className="pm-cri-interval-card pm-cri-card-hover rounded-xl border border-slate-200 bg-white p-4">
                              <p className="text-[11px] font-bold tracking-wide text-slate-600 uppercase">
                                Forecast Target Date
                              </p>
                              <p
                                data-testid="fc-target-date"
                                className="tabular-nums mt-2 text-2xl font-bold text-[#0B1B34]"
                              >
                                {formatDateOnly(fc.forecast_target_date)}
                              </p>
                              <p className="mt-1 text-xs text-slate-500">
                                {fc.horizon_days}-day forecast window
                              </p>
                            </article>
                          </div>

                          <div className="pm-cri-interval-card rounded-xl border border-slate-200 bg-slate-50/70 p-4">
                            <div className="flex flex-wrap items-center justify-between gap-3">
                              <div>
                                <p className="text-xs font-bold text-[#0B1B34]">
                                  {fc.prediction_interval_nominal_level}% Prediction Interval Range
                                </p>
                                <p className="mt-0.5 text-xs text-slate-600">
                                  Expected range capturing typical variation across comparable
                                  member histories.
                                </p>
                              </div>
                              {fc.lower_prediction_bound !== null &&
                              fc.upper_prediction_bound !== null ? (
                                <p
                                  data-testid="fc-interval-bounds"
                                  className="tabular-nums text-sm font-bold text-[#0B1B34]"
                                >
                                  {fc.lower_prediction_bound.toFixed(1)} to{' '}
                                  {fc.upper_prediction_bound.toFixed(1)} mL/min/1.73 m²
                                  {fc.prediction_interval_width !== null
                                    ? ` (Width: ${fc.prediction_interval_width.toFixed(1)})`
                                    : ''}
                                </p>
                              ) : (
                                <p className="text-xs font-medium text-slate-600">
                                  Prediction interval bounds are unavailable for this range.
                                </p>
                              )}
                            </div>
                          </div>

                          <LongitudinalEgfrForecastChart
                            forecast={fc}
                            historicalPoints={historicalChartPoints}
                            audience="insurance"
                            disableAnimation={prefersReduced}
                          />
                        </>
                      )
                    })()}
                  </div>
                ) : null}
              </section>
            </RevealSection>

            {/* 6. UNDERSTANDING THIS PREDICTION — EXPLAINABLE AI */}
            <RevealSection>
              <UnderstandingPredictionSection
                memberId={activePatientId}
                memberName={memberName}
                confirmedStage={confirmedCkdStage}
                latestObservedEgfr={latestObservedEgfr}
                latestEgfrCategory={latestEgfrCategory}
                lastMeasurementDate={latestObservationDateAny}
                featuresInfo={activeClinical?.featuresInfo ?? null}
                prediction={activeBundle.prediction}
                explainability={activeBundle.explainability}
                explainabilityError={activeBundle.explainabilityError}
              />
            </RevealSection>
          </div>
        )}
      </div>
    </AppShell>
  )
}
