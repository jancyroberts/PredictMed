import {
  Activity,
  ArrowRight,
  CheckCircle2,
  Clock,
  FileCheck2,
  FlaskConical,
  HeartPulse,
  RefreshCw,
  Sparkles,
  Users,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'

import { ErrorState } from '../components/common/StatusBanner'
import { AppShell } from '../components/layout/AppShell'
import '../components/overview/overview.css'
import { useCountUp } from '../components/overview/useCountUp'
import { useCohort } from '../hooks/cohortContext'
import { type ApiClientError, toApiClientError } from '../services/api'
import { fetchCareManagementSummary } from '../services/careManagementService'
import type { CareManagementSummaryResponse } from '../types/api'

interface RefreshStatus {
  kind: 'idle' | 'success' | 'error'
  message: string
}

export function Overview() {
  const { selectedPatientId } = useCohort()
  const [summary, setSummary] = useState<CareManagementSummaryResponse | null>(null)
  const [loading, setLoading] = useState<boolean>(true)
  const [refreshing, setRefreshing] = useState<boolean>(false)
  const [error, setError] = useState<ApiClientError | null>(null)
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null)
  const [refreshStatus, setRefreshStatus] = useState<RefreshStatus>({ kind: 'idle', message: '' })
  const [barMounted, setBarMounted] = useState<boolean>(false)
  const inFlightRef = useRef<boolean>(false)

  const loadSummary = useCallback(async (signal?: AbortSignal, isManualRefresh = false) => {
    if (isManualRefresh && inFlightRef.current) {
      return
    }
    inFlightRef.current = true
    if (isManualRefresh) {
      setRefreshing(true)
    } else {
      setLoading(true)
    }
    setError(null)

    try {
      const data = await fetchCareManagementSummary(undefined, signal)
      if (signal?.aborted) {
        return
      }
      setSummary(data)
      setLastUpdated(new Date())
      setBarMounted(true)
      if (isManualRefresh) {
        setRefreshStatus({ kind: 'success', message: 'Updated' })
      } else {
        setRefreshStatus({ kind: 'idle', message: '' })
      }
    } catch (err) {
      if (!signal?.aborted) {
        const parsed = toApiClientError(err)
        setError(parsed)
        setRefreshStatus({ kind: 'error', message: 'Refresh failed' })
      }
    } finally {
      inFlightRef.current = false
      if (!signal?.aborted) {
        setLoading(false)
        setRefreshing(false)
      }
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    void (async () => {
      await Promise.resolve()
      if (!controller.signal.aborted) {
        await loadSummary(controller.signal, false)
      }
    })()
    return () => controller.abort()
  }, [loadSummary])

  const handleRefresh = useCallback(() => {
    if (inFlightRef.current || refreshing) {
      return
    }
    void loadSummary(undefined, true)
  }, [loadSummary, refreshing])

  const totalMembers = summary ? summary.total_non_test_cohort_members : null
  const highCount = summary ? summary.high_risk_count : null
  const mediumCount = summary ? summary.medium_risk_count : null
  const lowCount = summary ? summary.low_risk_count : null

  const animatedTotal = useCountUp(totalMembers)
  const animatedHigh = useCountUp(highCount)
  const animatedMedium = useCountUp(mediumCount)
  const animatedLow = useCountUp(lowCount)

  const percentages = useMemo(() => {
    if (!summary || summary.total_non_test_cohort_members <= 0) {
      return { high: null, medium: null, low: null, highExact: 0, medExact: 0, lowExact: 0 }
    }
    const denom = summary.total_non_test_cohort_members
    const highExact = (summary.high_risk_count / denom) * 100
    const medExact = (summary.medium_risk_count / denom) * 100
    const lowExact = (summary.low_risk_count / denom) * 100
    return {
      high: Math.round(highExact),
      medium: Math.round(medExact),
      low: Math.round(lowExact),
      highExact,
      medExact,
      lowExact,
    }
  }, [summary])

  const exploreCards = useMemo(() => {
    const timelinePath = selectedPatientId
      ? `/patients/${encodeURIComponent(selectedPatientId)}/timeline`
      : '/timeline'
    const insurancePath = selectedPatientId
      ? `/patients/${encodeURIComponent(selectedPatientId)}/insurance`
      : '/insurance'

    return [
      {
        title: 'Patients',
        description: 'Member information.',
        to: '/patients',
        icon: Users,
      },
      {
        title: 'Kidney Health',
        description: 'Clinical monitoring.',
        to: '/kidney-health',
        icon: HeartPulse,
      },
      {
        title: 'Timeline',
        description: 'Patient health history.',
        to: timelinePath,
        icon: Clock,
      },
      {
        title: 'Insurance',
        description: 'Coverage information.',
        to: insurancePath,
        icon: FileCheck2,
      },
    ]
  }, [selectedPatientId])

  const formattedUpdated = lastUpdated
    ? lastUpdated.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
    : loading
      ? 'Loading...'
      : 'Unavailable'

  return (
    <AppShell
      title="Member Health Overview"
      subtitle="Welcome to PredictMed · CKD Risk Intelligence"
      breadcrumbs={[{ label: 'Overview' }]}
      hideSystemTelemetry
      headerActions={
        <div className="inline-flex flex-wrap items-center gap-2.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-600 shadow-2xs">
          <span className="tabular-nums text-slate-500">Updated {formattedUpdated}</span>
          {refreshStatus.kind === 'success' ? (
            <span
              role="status"
              className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700"
            >
              <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
              {refreshStatus.message}
            </span>
          ) : refreshStatus.kind === 'error' ? (
            <span
              role="status"
              className="inline-flex items-center rounded-full bg-rose-50 px-2 py-0.5 text-[11px] font-medium text-rose-700"
            >
              {refreshStatus.message}
            </span>
          ) : null}
          <button
            type="button"
            onClick={handleRefresh}
            disabled={refreshing || loading}
            aria-label="Refresh member health overview"
            className="pm-focus-ring inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-[#0F766E] transition-colors hover:bg-teal-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${refreshing ? 'animate-spin' : ''}`}
              aria-hidden="true"
            />
            <span>{refreshing ? 'Refreshing' : 'Refresh'}</span>
          </button>
        </div>
      }
    >
      <div className="space-y-8">
        {error && !summary ? (
          <section className="pm-ov-section pm-ov-stagger-1">
            <ErrorState error={error} onRetry={handleRefresh} />
          </section>
        ) : null}

        {/* SECTION B — MONITORED POPULATION */}
        <section
          aria-label="Total Monitored CKD Members"
          className="pm-ov-section pm-ov-stagger-1"
        >
          <div className="pm-card pm-ov-card-hover border-slate-200/90 p-6 sm:p-7">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="space-y-1.5">
                <p className="text-xs font-semibold uppercase tracking-wider text-[#0F766E]">
                  Population Summary
                </p>
                <h2 className="text-lg font-semibold tracking-tight text-[#0B1B34]">
                  Total Monitored CKD Members
                </h2>
                <p className="text-sm text-slate-600">Current operational cohort</p>
              </div>

              <div className="flex items-center gap-4">
                <div className="text-right">
                  <div
                    data-testid="overview-total-members"
                    className="tabular-nums text-4xl font-bold tracking-tight text-[#0B1B34] sm:text-5xl"
                  >
                    {loading && !summary
                      ? '...'
                      : animatedTotal !== null
                        ? animatedTotal
                        : 'Unavailable'}
                  </div>
                </div>
                <div
                  className="pm-ov-icon-entrance pm-ov-hover-icon flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl border border-teal-200/80 bg-teal-50 text-[#0F766E]"
                  aria-hidden="true"
                >
                  <Users className="h-7 w-7" />
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* SECTION C — CKD RISK DISTRIBUTION */}
        <section
          aria-label="CKD Risk Distribution"
          className="pm-ov-section pm-ov-stagger-2 space-y-4"
        >
          <div>
            <h2 className="text-base font-semibold tracking-tight text-[#0B1B34]">
              CKD Risk Distribution
            </h2>
            <p className="mt-0.5 text-sm text-slate-600">
              Deterioration risk across the monitored population
            </p>
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            {/* HIGH RISK */}
            <article className="pm-card pm-ov-card-hover border-rose-200/80 p-5">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-rose-700">
                    <span className="h-2 w-2 rounded-full bg-rose-600" aria-hidden="true" />
                    HIGH RISK
                  </span>
                  <div
                    data-testid="overview-high-count"
                    className="tabular-nums mt-3 text-3xl font-bold tracking-tight text-[#0B1B34]"
                  >
                    {loading && !summary
                      ? '...'
                      : animatedHigh !== null
                        ? animatedHigh
                        : 'Unavailable'}
                  </div>
                </div>
                <span className="tabular-nums rounded-full border border-rose-200 bg-rose-50 px-2.5 py-1 text-xs font-semibold text-rose-700">
                  {percentages.high !== null ? `${percentages.high}%` : 'Unavailable'}
                </span>
              </div>
              <p className="mt-3 text-xs text-slate-500">
                {percentages.high !== null
                  ? `${percentages.high}% of the operational cohort`
                  : 'Cohort share unavailable'}
              </p>
            </article>

            {/* MEDIUM RISK */}
            <article className="pm-card pm-ov-card-hover border-amber-200/80 p-5">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-amber-700">
                    <span className="h-2 w-2 rounded-full bg-amber-500" aria-hidden="true" />
                    MEDIUM RISK
                  </span>
                  <div
                    data-testid="overview-medium-count"
                    className="tabular-nums mt-3 text-3xl font-bold tracking-tight text-[#0B1B34]"
                  >
                    {loading && !summary
                      ? '...'
                      : animatedMedium !== null
                        ? animatedMedium
                        : 'Unavailable'}
                  </div>
                </div>
                <span className="tabular-nums rounded-full border border-amber-200 bg-amber-50 px-2.5 py-1 text-xs font-semibold text-amber-800">
                  {percentages.medium !== null ? `${percentages.medium}%` : 'Unavailable'}
                </span>
              </div>
              <p className="mt-3 text-xs text-slate-500">
                {percentages.medium !== null
                  ? `${percentages.medium}% of the operational cohort`
                  : 'Cohort share unavailable'}
              </p>
            </article>

            {/* LOW RISK */}
            <article className="pm-card pm-ov-card-hover border-emerald-200/80 p-5">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-emerald-700">
                    <span className="h-2 w-2 rounded-full bg-emerald-600" aria-hidden="true" />
                    LOW RISK
                  </span>
                  <div
                    data-testid="overview-low-count"
                    className="tabular-nums mt-3 text-3xl font-bold tracking-tight text-[#0B1B34]"
                  >
                    {loading && !summary
                      ? '...'
                      : animatedLow !== null
                        ? animatedLow
                        : 'Unavailable'}
                  </div>
                </div>
                <span className="tabular-nums rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-700">
                  {percentages.low !== null ? `${percentages.low}%` : 'Unavailable'}
                </span>
              </div>
              <p className="mt-3 text-xs text-slate-500">
                {percentages.low !== null
                  ? `${percentages.low}% of the operational cohort`
                  : 'Cohort share unavailable'}
              </p>
            </article>
          </div>

          {/* Horizontal Segmented Distribution Bar */}
          <div className="pm-card p-4">
            {summary ? (
              <div className="space-y-2.5">
                <div
                  className="flex h-3.5 w-full overflow-hidden rounded-full bg-slate-100 ring-1 ring-slate-200/80"
                  role="img"
                  aria-label={`Risk distribution: ${summary.high_risk_count} HIGH, ${summary.medium_risk_count} MEDIUM, ${summary.low_risk_count} LOW`}
                >
                  <div
                    className="pm-ov-bar-segment h-full bg-rose-600"
                    style={{ width: barMounted ? `${percentages.highExact}%` : '0%' }}
                    title={`HIGH RISK: ${summary.high_risk_count}`}
                  />
                  <div
                    className="pm-ov-bar-segment h-full bg-amber-500"
                    style={{ width: barMounted ? `${percentages.medExact}%` : '0%' }}
                    title={`MEDIUM RISK: ${summary.medium_risk_count}`}
                  />
                  <div
                    className="pm-ov-bar-segment h-full bg-emerald-600"
                    style={{ width: barMounted ? `${percentages.lowExact}%` : '0%' }}
                    title={`LOW RISK: ${summary.low_risk_count}`}
                  />
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
                  <div className="flex flex-wrap items-center gap-4">
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2.5 w-2.5 rounded-full bg-rose-600" aria-hidden="true" />
                      High ({summary.high_risk_count})
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2.5 w-2.5 rounded-full bg-amber-500" aria-hidden="true" />
                      Medium ({summary.medium_risk_count})
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2.5 w-2.5 rounded-full bg-emerald-600" aria-hidden="true" />
                      Low ({summary.low_risk_count})
                    </span>
                  </div>
                  <Link
                    to="/alerts"
                    className="pm-focus-ring inline-flex items-center gap-1 font-medium text-[#0F766E] hover:underline"
                  >
                    <span>Review risk queue</span>
                    <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </Link>
                </div>
              </div>
            ) : (
              <p className="text-xs text-slate-500">
                {loading
                  ? 'Loading operational risk distribution...'
                  : 'Risk distribution summary is currently unavailable.'}
              </p>
            )}
          </div>
        </section>

        {/* SECTION D — KIDNEY HEALTH AT A GLANCE */}
        <section
          aria-label="Kidney Health at a Glance"
          className="pm-ov-section pm-ov-stagger-3 space-y-4"
        >
          <div>
            <h2 className="text-base font-semibold tracking-tight text-[#0B1B34]">
              Kidney Health at a Glance
            </h2>
            <p className="mt-0.5 text-sm text-slate-600">
              Population-level indicators from recorded clinical measurements
            </p>
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <article className="pm-card pm-ov-card-hover flex items-start gap-4 p-5">
              <div
                className="pm-ov-hover-icon flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-teal-200/80 bg-teal-50 text-[#0F766E]"
                aria-hidden="true"
              >
                <Activity className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-[#0B1B34]">Kidney Function</h3>
                <p className="mt-1 text-sm text-slate-600">eGFR trends across members.</p>
              </div>
            </article>

            <article className="pm-card pm-ov-card-hover flex items-start gap-4 p-5">
              <div
                className="pm-ov-hover-icon flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-sky-200/80 bg-sky-50 text-[#0369A1]"
                aria-hidden="true"
              >
                <FlaskConical className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-[#0B1B34]">Kidney Biomarkers</h3>
                <p className="mt-1 text-sm text-slate-600">
                  Creatinine and UACR measurements.
                </p>
              </div>
            </article>
          </div>
        </section>

        {/* SECTION E — PREDICTMED INTELLIGENCE */}
        <section
          aria-label="PredictMed Intelligence"
          className="pm-ov-section pm-ov-stagger-4"
        >
          <div className="pm-card pm-ov-card-hover border-teal-200/70 bg-gradient-to-br from-white via-white to-teal-50/40 p-6">
            <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex items-start gap-4">
                <div
                  className="pm-ov-icon-entrance pm-ov-hover-icon flex h-12 w-12 shrink-0 items-center justify-center rounded-xl border border-teal-200 bg-teal-50 text-[#0F766E]"
                  aria-hidden="true"
                >
                  <Sparkles className="h-6 w-6" />
                </div>
                <div className="space-y-1">
                  <h2 className="text-base font-semibold tracking-tight text-[#0B1B34]">
                    AI-Powered CKD Insights
                  </h2>
                  <p className="max-w-2xl text-sm text-slate-600">
                    PredictMed analyses kidney-health patterns to estimate deterioration risk and
                    forecast future kidney function.
                  </p>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2 sm:shrink-0">
                <span className="rounded-full border border-teal-200 bg-teal-50 px-3 py-1 text-xs font-semibold text-[#0F766E]">
                  90-Day Risk
                </span>
                <span className="rounded-full border border-sky-200 bg-sky-50 px-3 py-1 text-xs font-semibold text-[#0369A1]">
                  180-Day Risk
                </span>
                <span className="rounded-full border border-slate-200 bg-slate-100 px-3 py-1 text-xs font-semibold text-[#0B1B34]">
                  eGFR Forecasting
                </span>
              </div>
            </div>
          </div>
        </section>

        {/* SECTION F — EXPLORE PREDICTMED */}
        <section
          aria-label="Explore PredictMed"
          className="pm-ov-section pm-ov-stagger-5 space-y-4"
        >
          <div>
            <h2 className="text-base font-semibold tracking-tight text-[#0B1B34]">
              Explore PredictMed
            </h2>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {exploreCards.map((card) => {
              const Icon = card.icon
              return (
                <Link
                  key={card.title}
                  to={card.to}
                  className="pm-card pm-ov-card-hover pm-ov-nav-card pm-focus-ring group flex flex-col justify-between p-5"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div
                      className="pm-ov-hover-icon flex h-10 w-10 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-[#0F766E] transition-colors group-hover:border-teal-200 group-hover:bg-teal-50"
                      aria-hidden="true"
                    >
                      <Icon className="h-5 w-5" />
                    </div>
                    <ArrowRight
                      className="pm-ov-arrow h-4 w-4 text-slate-400 group-hover:text-[#0F766E]"
                      aria-hidden="true"
                    />
                  </div>
                  <div className="mt-4">
                    <h3 className="text-sm font-semibold text-[#0B1B34] group-hover:text-[#0F766E]">
                      {card.title}
                    </h3>
                    <p className="mt-1 text-xs text-slate-600">{card.description}</p>
                  </div>
                </Link>
              )
            })}
          </div>
        </section>
      </div>
    </AppShell>
  )
}
