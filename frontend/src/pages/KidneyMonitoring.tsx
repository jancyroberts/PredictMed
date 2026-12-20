import {
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  FileText,
  RefreshCw,
  TestTube2,
} from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'

import { KidneySeriesChart } from '../components/charts/KidneySeriesChart'
import { EmptyState, ErrorState } from '../components/common/StatusBanner'
import { LatestMeasurementsGrid } from '../components/kidney/LatestMeasurementsGrid'
import { SelectedMemberCard } from '../components/kidney/SelectedMemberCard'
import {
  CORE_TEST_CODES,
  DATE_RANGE_OPTIONS,
  computeHistoryCoverage,
  extractLatestCoreMeasurements,
  filterObservationsByDateRange,
  formatAvailableHistoryLabel,
  formatNumericResult,
  sortObservationsNewestFirst,
} from '../components/kidney/kidneyHelpers'
import '../components/kidney/kidney.css'
import { useKidneyCountUp } from '../components/kidney/useKidneyCountUp'
import { AppShell } from '../components/layout/AppShell'
import { useCohort } from '../hooks/cohortContext'
import { useAsyncData } from '../hooks/useAsyncData'
import { fetchKidneyObservations } from '../services/patientService'
import type { KidneyDateRangeOption } from '../types/api'
import { formatDateTime } from '../utils/formatters'

const TABLE_PAGE_SIZE = 15

function isValidKidneyRouteIdentifier(id: string | undefined): boolean {
  return Boolean(id && /^(PAT|HP)\d+/i.test(id.trim()))
}

function ObservationStatCard({
  label,
  value,
  subtitle,
  icon: Icon,
  accentClass,
  testId,
}: {
  label: string
  value: number
  subtitle: string
  icon: typeof ClipboardList
  accentClass: string
  testId: string
}) {
  const animated = useKidneyCountUp(value, 0, 480) ?? value
  return (
    <article className="pm-kh-card min-w-0 rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">
            {label}
          </p>
          <p
            data-testid={testId}
            className="tabular-nums mt-2 text-2xl font-bold tracking-tight text-[#0B1B34]"
          >
            {animated}
          </p>
        </div>
        <div
          className={`pm-kh-icon-badge flex h-10 w-10 shrink-0 items-center justify-center rounded-lg ring-1 ${accentClass}`}
        >
          <Icon className="h-5 w-5" aria-hidden="true" />
        </div>
      </div>
      <p className="mt-2.5 text-xs text-slate-500">{subtitle}</p>
    </article>
  )
}

function KidneyBodySkeleton() {
  return (
    <div className="space-y-6" aria-busy="true" aria-label="Loading kidney health records">
      {/* Observation summary skeleton */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        {[0, 1, 2].map((idx) => (
          <div key={idx} className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
            <div className="pm-kh-skeleton h-3.5 w-28 rounded" />
            <div className="pm-kh-skeleton mt-3 h-7 w-16 rounded" />
            <div className="pm-kh-skeleton mt-3 h-3 w-36 rounded" />
          </div>
        ))}
      </div>

      {/* 4-Chart skeleton */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {[0, 1, 2, 3].map((idx) => (
          <div key={idx} className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <div className="space-y-2">
                <div className="pm-kh-skeleton h-4 w-44 rounded" />
                <div className="pm-kh-skeleton h-3 w-32 rounded" />
              </div>
              <div className="pm-kh-skeleton h-5 w-16 rounded-full" />
            </div>
            <div className="pm-kh-skeleton mt-4 h-56 w-full rounded-lg" />
          </div>
        ))}
      </div>

      {/* Table skeleton */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <div className="flex items-center justify-between pb-4">
          <div className="space-y-2">
            <div className="pm-kh-skeleton h-4 w-44 rounded" />
            <div className="pm-kh-skeleton h-3 w-64 rounded" />
          </div>
          <div className="pm-kh-skeleton h-8 w-36 rounded-lg" />
        </div>
        <div className="space-y-3">
          {[0, 1, 2, 3, 4].map((idx) => (
            <div key={idx} className="pm-kh-skeleton h-9 w-full rounded" />
          ))}
        </div>
      </div>
    </div>
  )
}

export function KidneyMonitoring() {
  const { patientId } = useParams<{ patientId: string }>()
  const [searchParams, setSearchParams] = useSearchParams()
  const navigate = useNavigate()
  const {
    patients,
    patientsLoading,
    patientsError,
    operationalPatients,
    operationalLoading,
    operationalError,
    selectedPatientId,
    setSelectedPatientId,
    refreshCohort,
  } = useCohort()

  const selectorPatients = operationalPatients.length > 0 ? operationalPatients : patients
  const selectorLoading =
    operationalPatients.length > 0 ? false : operationalLoading || patientsLoading
  const selectorError =
    operationalPatients.length > 0 ? null : (operationalError ?? patientsError)

  const queryPatient = searchParams.get('patient') ?? undefined

  const activePatientId = useMemo(() => {
    if (
      patientId &&
      (selectorPatients.some((p) => p.patient_id === patientId) ||
        isValidKidneyRouteIdentifier(patientId))
    ) {
      return patientId
    }
    if (
      queryPatient &&
      (selectorPatients.some((p) => p.patient_id === queryPatient) ||
        isValidKidneyRouteIdentifier(queryPatient))
    ) {
      return queryPatient
    }
    if (
      selectedPatientId &&
      selectorPatients.some((p) => p.patient_id === selectedPatientId)
    ) {
      return selectedPatientId
    }
    return selectorPatients[0]?.patient_id ?? selectedPatientId ?? ''
  }, [patientId, queryPatient, selectorPatients, selectedPatientId])

  useEffect(() => {
    if (
      patientId &&
      patientId !== selectedPatientId &&
      (selectorPatients.some((p) => p.patient_id === patientId) ||
        isValidKidneyRouteIdentifier(patientId))
    ) {
      setSelectedPatientId(patientId)
    }
  }, [patientId, selectedPatientId, setSelectedPatientId, selectorPatients])

  const [selectedOtherTest, setSelectedOtherTest] = useState<string>('NA')
  const [selectedDateRange, setSelectedDateRange] = useState<KidneyDateRangeOption>('ALL')
  const [tableTestFilter, setTableTestFilter] = useState<string>('ALL')
  const [tablePage, setTablePage] = useState<number>(1)

  const kidneyState = useAsyncData(
    async (signal) => {
      if (!activePatientId) {
        return null
      }
      return fetchKidneyObservations(activePatientId, { limit: 2000 }, signal)
    },
    [activePatientId],
  )

  const activeData =
    kidneyState.data && kidneyState.data.patient_id === activePatientId
      ? kidneyState.data
      : null

  const observations = useMemo(
    () => activeData?.observations ?? [],
    [activeData],
  )

  const latestMeasurements = useMemo(
    () =>
      extractLatestCoreMeasurements(
        observations,
        activeData?.summary.latest_measurements,
      ),
    [observations, activeData?.summary.latest_measurements],
  )

  const historyCoverage = useMemo(
    () =>
      computeHistoryCoverage(
        observations,
        activeData?.summary.history_coverage,
      ),
    [observations, activeData?.summary.history_coverage],
  )

  const effectiveDateRange: KidneyDateRangeOption =
    historyCoverage.available_ranges.includes(selectedDateRange)
      ? selectedDateRange
      : 'ALL'

  const chartObservations = useMemo(
    () => filterObservationsByDateRange(observations, effectiveDateRange, historyCoverage),
    [observations, effectiveDateRange, historyCoverage],
  )

  const groupedAll = useMemo(() => {
    const byCode = new Map<string, typeof observations>()
    for (const obs of observations) {
      const list = byCode.get(obs.test_code) ?? []
      list.push(obs)
      byCode.set(obs.test_code, list)
    }
    const otherNumericCodes = Array.from(byCode.entries())
      .filter(
        ([code, list]) =>
          !CORE_TEST_CODES.has(code) && list.some((item) => item.result_value !== null),
      )
      .map(([code]) => code)
      .sort()
    return { byCode, otherNumericCodes }
  }, [observations])

  const groupedChart = useMemo(() => {
    const byCode = new Map<string, typeof chartObservations>()
    for (const obs of chartObservations) {
      const list = byCode.get(obs.test_code) ?? []
      list.push(obs)
      byCode.set(obs.test_code, list)
    }
    return { byCode }
  }, [chartObservations])

  const effectiveOtherTest =
    groupedAll.otherNumericCodes.length === 0
      ? ''
      : groupedAll.otherNumericCodes.includes(selectedOtherTest)
        ? selectedOtherTest
        : groupedAll.otherNumericCodes[0]

  const allTableRows = useMemo(() => {
    const ordered = sortObservationsNewestFirst(observations)
    if (tableTestFilter === 'ALL') {
      return ordered
    }
    return ordered.filter((obs) => obs.test_code === tableTestFilter)
  }, [observations, tableTestFilter])

  const totalTablePages = Math.max(1, Math.ceil(allTableRows.length / TABLE_PAGE_SIZE))
  const safeTablePage = Math.min(tablePage, totalTablePages)
  const paginatedTableRows = useMemo(() => {
    const start = (safeTablePage - 1) * TABLE_PAGE_SIZE
    return allTableRows.slice(start, start + TABLE_PAGE_SIZE)
  }, [allTableRows, safeTablePage])

  const isRefreshing = selectorLoading || kidneyState.loading

  const handleRefresh = () => {
    if (isRefreshing) {
      return
    }
    if (selectorError || selectorPatients.length === 0) {
      refreshCohort()
    }
    kidneyState.refetch()
  }

  const handleSelectMember = (nextId: string) => {
    if (!nextId) {
      return
    }
    setSelectedPatientId(nextId)
    setSelectedDateRange('ALL')
    setTableTestFilter('ALL')
    setTablePage(1)

    if (patientId) {
      navigate(`/patients/${encodeURIComponent(nextId)}/kidney`)
    } else if (searchParams.has('patient')) {
      setSearchParams({ patient: nextId }, { replace: true })
    }
  }

  const handleTableFilterChange = (nextCode: string) => {
    setTableTestFilter(nextCode)
    setTablePage(1)
  }

  const otherBiomarkerTitle = effectiveOtherTest
    ? groupedAll.byCode.get(effectiveOtherTest)?.[0]?.test_name ?? effectiveOtherTest
    : 'Additional Biomarker'

  const showInitialLoading =
    (!activePatientId && selectorLoading) ||
    (Boolean(activePatientId) && kidneyState.loading && !activeData)

  const showEmpty =
    !kidneyState.loading &&
    !kidneyState.error &&
    Boolean(activePatientId) &&
    activeData !== null &&
    observations.length === 0

  return (
    <AppShell
      title="Kidney Health"
      subtitle="Monitor kidney function and laboratory results over time."
      breadcrumbs={[{ label: 'Overview', to: '/' }, { label: 'Kidney Health' }]}
      hideSystemTelemetry
      headerActions={
        <div className="flex items-center gap-2">
          {kidneyState.loading && activeData !== null && (
            <span
              role="status"
              className="text-xs font-medium text-slate-500"
            >
              Updating records...
            </span>
          )}
          <button
            type="button"
            onClick={handleRefresh}
            disabled={isRefreshing}
            aria-label="Refresh kidney health data"
            className="pm-kh-btn pm-focus-ring inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-[#0F766E] shadow-2xs hover:border-teal-200 hover:bg-teal-50 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${isRefreshing ? 'animate-spin' : ''}`}
              aria-hidden="true"
            />
            <span>{isRefreshing ? 'Refreshing...' : 'Refresh'}</span>
          </button>
        </div>
      }
    >
      <div className="min-w-0 space-y-6">
        <SelectedMemberCard
          patients={selectorPatients}
          selectedPatientId={activePatientId}
          onSelectPatient={handleSelectMember}
          loading={selectorLoading}
        />

        {selectorError && selectorPatients.length === 0 && !activePatientId ? (
          <ErrorState error={selectorError} onRetry={refreshCohort} />
        ) : kidneyState.error ? (
          <ErrorState error={kidneyState.error} onRetry={handleRefresh} />
        ) : (
          <>
            <LatestMeasurementsGrid
              measurements={latestMeasurements}
              loading={showInitialLoading}
            />

            {showInitialLoading ? (
              <KidneyBodySkeleton />
            ) : showEmpty ? (
              <EmptyState
                title="No kidney observations recorded"
                description={`No laboratory records are currently available for member ${activePatientId}.`}
              />
            ) : activeData ? (
              <>
                {/* Exactly 3 Observation Summary Statistics */}
                <section
                  aria-label="Observation Summary"
                  className="pm-kh-section pm-kh-stagger-3 grid min-w-0 grid-cols-1 gap-4 sm:grid-cols-3"
                >
                  <ObservationStatCard
                    label="Total Observations"
                    value={activeData.summary.total_observations}
                    subtitle="Recorded laboratory results for this member"
                    icon={ClipboardList}
                    accentClass="bg-sky-50 text-[#0369A1] ring-sky-200"
                    testId="stat-total-observations"
                  />
                  <ObservationStatCard
                    label="Distinct Tests"
                    value={activeData.summary.distinct_test_codes.length}
                    subtitle="Unique kidney and metabolic biomarkers"
                    icon={TestTube2}
                    accentClass="bg-teal-50 text-[#0F766E] ring-teal-200"
                    testId="stat-distinct-tests"
                  />
                  <ObservationStatCard
                    label="Qualitative Results"
                    value={activeData.summary.qualitative_count}
                    subtitle="Dipstick and non-numeric laboratory findings"
                    icon={FileText}
                    accentClass="bg-indigo-50 text-indigo-700 ring-indigo-200"
                    testId="stat-qualitative-results"
                  />
                </section>

                {/* Kidney Health Trends — Four-Graph Explorer */}
                <section
                  aria-label="Kidney Health Trends"
                  className="pm-kh-section pm-kh-stagger-4 space-y-4"
                >
                  <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
                    <div>
                      <h2 className="text-base font-bold tracking-tight text-[#0B1B34]">
                        Kidney Health Trends
                      </h2>
                      <p className="mt-0.5 text-xs text-slate-500">
                        Explore historical kidney-health measurements over time.
                      </p>
                    </div>

                    <div className="flex flex-col items-start gap-1.5 sm:items-end">
                      <div
                        role="group"
                        aria-label="Chart date range"
                        className="inline-flex flex-wrap items-center gap-1 rounded-xl border border-slate-200 bg-white p-1 shadow-2xs"
                      >
                        {DATE_RANGE_OPTIONS.map((option) => {
                          const available = historyCoverage.available_ranges.includes(option.value)
                          const active = effectiveDateRange === option.value
                          return (
                            <button
                              key={option.value}
                              type="button"
                              disabled={!available}
                              aria-pressed={active}
                              title={
                                available
                                  ? `Show ${option.label.toLowerCase()} chart history`
                                  : `${option.label} unavailable for this member's history`
                              }
                              onClick={() => setSelectedDateRange(option.value)}
                              className={`pm-kh-range-pill pm-focus-ring rounded-lg px-3 py-1.5 text-xs font-semibold ${
                                active
                                  ? 'bg-[#0F766E] text-white shadow-2xs'
                                  : available
                                    ? 'bg-transparent text-slate-700 hover:bg-slate-100 hover:text-slate-900'
                                    : 'cursor-not-allowed bg-transparent text-slate-400 opacity-50'
                              }`}
                            >
                              {option.label}
                            </button>
                          )
                        })}
                      </div>
                      <p
                        data-testid="available-history-label"
                        className="text-[11px] font-medium text-slate-500"
                      >
                        {formatAvailableHistoryLabel(historyCoverage)}
                      </p>
                    </div>
                  </div>

                  <div className="grid min-w-0 grid-cols-1 gap-6 lg:grid-cols-2">
                    <KidneySeriesChart
                      key={`egfr-${activePatientId}-${effectiveDateRange}`}
                      title="Estimated GFR (eGFR)"
                      testCode="EGFR"
                      observations={groupedChart.byCode.get('EGFR') ?? []}
                      strokeColor="#0284c7"
                      badgeToneClass="bg-sky-50 text-[#0369A1] ring-sky-200"
                      staggerClass="pm-kh-stagger-1"
                    />
                    <KidneySeriesChart
                      key={`creat-${activePatientId}-${effectiveDateRange}`}
                      title="Serum Creatinine"
                      testCode="CREAT"
                      observations={groupedChart.byCode.get('CREAT') ?? []}
                      strokeColor="#0f766e"
                      badgeToneClass="bg-teal-50 text-[#0F766E] ring-teal-200"
                      staggerClass="pm-kh-stagger-2"
                    />
                    <KidneySeriesChart
                      key={`uacr-${activePatientId}-${effectiveDateRange}`}
                      title="Urine Albumin-to-Creatinine Ratio"
                      testCode="UACR"
                      observations={groupedChart.byCode.get('UACR') ?? []}
                      strokeColor="#4f46e5"
                      badgeToneClass="bg-indigo-50 text-indigo-700 ring-indigo-200"
                      staggerClass="pm-kh-stagger-3"
                    />

                    <div className="min-w-0 space-y-3">
                      <div className="pm-card flex min-w-0 flex-wrap items-center justify-between gap-2 px-4 py-2.5">
                        <label
                          htmlFor="additional-biomarker-select"
                          className="text-xs font-bold text-[#0B1B34]"
                        >
                          Additional Biomarker
                        </label>
                        <select
                          id="additional-biomarker-select"
                          aria-label="Select additional biomarker"
                          value={effectiveOtherTest}
                          onChange={(e) => setSelectedOtherTest(e.target.value)}
                          disabled={groupedAll.otherNumericCodes.length === 0}
                          className="pm-kh-select pm-focus-ring max-w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-1 font-mono text-xs font-semibold text-slate-900 focus:bg-white focus:outline-none disabled:opacity-60"
                        >
                          {groupedAll.otherNumericCodes.length === 0 ? (
                            <option value="">No additional numeric tests</option>
                          ) : (
                            groupedAll.otherNumericCodes.map((code) => (
                              <option key={code} value={code}>
                                {code} — {groupedAll.byCode.get(code)?.[0]?.test_name ?? code}
                              </option>
                            ))
                          )}
                        </select>
                      </div>

                      <KidneySeriesChart
                        key={`other-${activePatientId}-${effectiveOtherTest}-${effectiveDateRange}`}
                        title={otherBiomarkerTitle}
                        testCode={effectiveOtherTest || '—'}
                        observations={
                          effectiveOtherTest
                            ? (groupedChart.byCode.get(effectiveOtherTest) ?? [])
                            : []
                        }
                        strokeColor="#0369a1"
                        badgeToneClass="bg-sky-50 text-[#0369A1] ring-sky-200"
                        staggerClass="pm-kh-stagger-4"
                      />
                    </div>
                  </div>
                </section>

                {/* Consolidated All Kidney Observations Table */}
                <section
                  aria-label="All Kidney Observations"
                  className="pm-kh-section pm-kh-stagger-5 pm-card min-w-0 w-full overflow-hidden"
                >
                  <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-4">
                    <div>
                      <h2 className="text-base font-bold tracking-tight text-[#0B1B34]">
                        All Kidney Observations
                      </h2>
                      <p className="mt-0.5 text-xs text-slate-500">
                        Complete laboratory measurement history for the selected member.
                      </p>
                    </div>

                    <div className="flex flex-wrap items-center gap-2.5">
                      <span className="tabular-nums rounded-full bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-700">
                        {allTableRows.length}{' '}
                        {allTableRows.length === 1 ? 'record' : 'records'}
                      </span>
                      <select
                        aria-label="Filter observations by test code"
                        value={tableTestFilter}
                        onChange={(e) => handleTableFilterChange(e.target.value)}
                        className={`pm-kh-select pm-focus-ring rounded-lg border px-3 py-1.5 font-mono text-xs font-semibold focus:outline-none ${
                          tableTestFilter !== 'ALL'
                            ? 'border-[#0F766E] bg-teal-50/70 text-[#0F766E]'
                            : 'border-slate-300 bg-slate-50 text-slate-800'
                        }`}
                      >
                        <option value="ALL">
                          All Test Codes ({observations.length})
                        </option>
                        {activeData.summary.distinct_test_codes.map((code) => (
                          <option key={code} value={code}>
                            {code} ({groupedAll.byCode.get(code)?.length ?? 0})
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>

                  {allTableRows.length === 0 ? (
                    <div className="p-8 text-center">
                      <p className="text-sm font-semibold text-slate-700">
                        No observations match the selected test filter.
                      </p>
                      <button
                        type="button"
                        onClick={() => handleTableFilterChange('ALL')}
                        className="pm-kh-btn pm-focus-ring mt-3 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-[#0F766E] hover:bg-teal-50"
                      >
                        Show All Test Codes
                      </button>
                    </div>
                  ) : (
                    <>
                      <div className="w-full max-w-full overflow-x-auto">
                        <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                          <thead className="bg-slate-50 text-[11px] font-semibold tracking-wide text-slate-600 uppercase">
                            <tr>
                              <th className="px-4 py-3">OBSERVED</th>
                              <th className="px-4 py-3">TEST</th>
                              <th className="px-4 py-3">VALUE</th>
                              <th className="px-4 py-3">UNIT</th>
                              <th className="px-4 py-3">REFERENCE RANGE</th>
                            </tr>
                          </thead>
                          <tbody
                            key={`${activePatientId}-${tableTestFilter}-${safeTablePage}`}
                            className="divide-y divide-slate-100 bg-white"
                          >
                            {paginatedTableRows.map((obs, idx) => {
                              const isQualitative =
                                obs.result_value === null && obs.result_text !== null
                              return (
                                <tr
                                  key={obs.result_id}
                                  style={{ animationDelay: `${Math.min(idx, 10) * 20}ms` }}
                                  className="pm-kh-row hover:bg-slate-50/80"
                                >
                                  <td className="tabular-nums whitespace-nowrap px-4 py-3 text-slate-700">
                                    {obs.observed_at || obs.observed_at_raw
                                      ? formatDateTime(obs.observed_at_raw ?? obs.observed_at)
                                      : 'Missing Date'}
                                  </td>
                                  <td className="px-4 py-3">
                                    <div className="font-mono text-xs font-bold text-[#0F766E]">
                                      {obs.test_code}
                                    </div>
                                    <div className="mt-0.5 text-xs text-slate-600">
                                      {obs.test_name}
                                    </div>
                                  </td>
                                  <td className="tabular-nums px-4 py-3 font-semibold text-slate-900">
                                    {obs.result_value !== null ? (
                                      <span>{formatNumericResult(obs.result_value)}</span>
                                    ) : isQualitative ? (
                                      <span className="pm-kh-badge-pop inline-flex items-center rounded-md bg-teal-50 px-2 py-0.5 text-xs font-semibold text-[#0F766E] ring-1 ring-teal-200">
                                        {obs.result_text}
                                      </span>
                                    ) : (
                                      <span className="text-slate-400">—</span>
                                    )}
                                  </td>
                                  <td className="whitespace-nowrap px-4 py-3 text-slate-600">
                                    {obs.unit ?? '—'}
                                  </td>
                                  <td className="whitespace-nowrap px-4 py-3 text-slate-600">
                                    {obs.reference_range ?? '—'}
                                  </td>
                                </tr>
                              )
                            })}
                          </tbody>
                        </table>
                      </div>

                      {totalTablePages > 1 && (
                        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 bg-slate-50/60 px-5 py-3 text-xs">
                          <p className="tabular-nums text-slate-600">
                            Showing {(safeTablePage - 1) * TABLE_PAGE_SIZE + 1}–
                            {Math.min(safeTablePage * TABLE_PAGE_SIZE, allTableRows.length)} of{' '}
                            {allTableRows.length} observations
                          </p>
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              disabled={safeTablePage <= 1}
                              onClick={() => setTablePage((p) => Math.max(1, p - 1))}
                              className="pm-kh-btn pm-focus-ring inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-semibold text-slate-700 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-45"
                            >
                              <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                              <span>Previous</span>
                            </button>
                            <span className="tabular-nums px-1 font-semibold text-slate-700">
                              Page {safeTablePage} of {totalTablePages}
                            </span>
                            <button
                              type="button"
                              disabled={safeTablePage >= totalTablePages}
                              onClick={() =>
                                setTablePage((p) => Math.min(totalTablePages, p + 1))
                              }
                              className="pm-kh-btn pm-focus-ring inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-semibold text-slate-700 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-45"
                            >
                              <span>Next</span>
                              <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
                            </button>
                          </div>
                        </div>
                      )}
                    </>
                  )}
                </section>
              </>
            ) : null}
          </>
        )}
      </div>
    </AppShell>
  )
}
