import {
  AlertCircle,
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  RefreshCw,
  RotateCcw,
  Search,
  SearchX,
  Users,
  X,
} from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'

import { AppShell } from '../components/layout/AppShell'
import '../components/patients/patients.css'
import { usePatientCountUp } from '../components/patients/usePatientCountUp'
import { type ApiClientError, toApiClientError } from '../services/api'
import {
  fetchCareManagementMembers,
  fetchCareManagementSummary,
} from '../services/careManagementService'
import type {
  CareManagementMemberSummary,
  CareManagementSummaryResponse,
  UserRiskCategory,
} from '../types/api'

const PAGE_SIZE = 10

const STAGE_OPTIONS: { value: string; label: string }[] = [
  { value: '', label: 'All Stages' },
  { value: 'G1', label: 'G1' },
  { value: 'G2', label: 'G2' },
  { value: 'G3a', label: 'G3a' },
  { value: 'G3b', label: 'G3b' },
  { value: 'G4', label: 'G4' },
  { value: 'G5', label: 'G5' },
  { value: 'UNCONFIRMED', label: 'Unconfirmed' },
]

const RISK_OPTIONS: { value: '' | UserRiskCategory; label: string }[] = [
  { value: '', label: 'All Levels' },
  { value: 'HIGH', label: 'High' },
  { value: 'MEDIUM', label: 'Medium' },
  { value: 'LOW', label: 'Low' },
]

const RISK_BADGE_CLASSES: Record<UserRiskCategory, string> = {
  HIGH: 'border-rose-200 bg-rose-50 text-rose-700',
  MEDIUM: 'border-amber-200 bg-amber-50 text-amber-800',
  LOW: 'border-emerald-200 bg-emerald-50 text-emerald-700',
}

function formatRiskLabel(risk: UserRiskCategory | null): string {
  if (risk === 'HIGH') return 'High'
  if (risk === 'MEDIUM') return 'Medium'
  if (risk === 'LOW') return 'Low'
  return 'Unavailable'
}

export function Patients() {
  const [summary, setSummary] = useState<CareManagementSummaryResponse | null>(null)
  const [members, setMembers] = useState<CareManagementMemberSummary[]>([])
  const [totalMatching, setTotalMatching] = useState<number>(0)

  const [searchInput, setSearchInput] = useState<string>('')
  const [debouncedSearch, setDebouncedSearch] = useState<string>('')
  const [stageFilter, setStageFilter] = useState<string>('')
  const [riskFilter, setRiskFilter] = useState<'' | UserRiskCategory>('')
  const [pageIndex, setPageIndex] = useState<number>(0)

  const [loading, setLoading] = useState<boolean>(true)
  const [retrying, setRetrying] = useState<boolean>(false)
  const [error, setError] = useState<ApiClientError | null>(null)

  const tableRevealRef = useRef<HTMLElement | null>(null)
  const [tableVisible, setTableVisible] = useState<boolean>(() => {
    return typeof window === 'undefined' || typeof window.IntersectionObserver === 'undefined'
  })

  // Lightweight viewport reveal via IntersectionObserver (never attaches scroll listeners)
  useEffect(() => {
    const node = tableRevealRef.current
    if (!node || tableVisible) {
      return
    }
    if (typeof window === 'undefined' || typeof window.IntersectionObserver === 'undefined') {
      return
    }
    const observer = new window.IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setTableVisible(true)
          observer.disconnect()
        }
      },
      { threshold: 0.05 },
    )
    observer.observe(node)
    return () => observer.disconnect()
  }, [tableVisible])

  // Debounce search and automatically reset page to 1 when search changes
  useEffect(() => {
    const trimmed = searchInput.trim()
    if (trimmed === debouncedSearch) {
      return
    }
    const delay = trimmed === '' ? 0 : 180
    const timer = window.setTimeout(() => {
      setDebouncedSearch(trimmed)
      setPageIndex(0)
    }, delay)
    return () => window.clearTimeout(timer)
  }, [searchInput, debouncedSearch])

  const loadDirectory = useCallback(
    async (signal?: AbortSignal, isRetry = false) => {
      if (isRetry) {
        setRetrying(true)
      } else {
        setLoading(true)
      }
      setError(null)

      try {
        const [sumRes, memRes] = await Promise.all([
          fetchCareManagementSummary(undefined, signal),
          fetchCareManagementMembers(
            {
              search: debouncedSearch || undefined,
              ckd_stage: stageFilter || undefined,
              risk_category: riskFilter || undefined,
              limit: PAGE_SIZE,
              offset: pageIndex * PAGE_SIZE,
            },
            signal,
          ),
        ])

        if (signal?.aborted) {
          return
        }
        setSummary(sumRes)
        setMembers(memRes.members)
        setTotalMatching(memRes.total)
      } catch (err) {
        if (!signal?.aborted) {
          setError(toApiClientError(err))
          setMembers([])
          setTotalMatching(0)
        }
      } finally {
        if (!signal?.aborted) {
          setLoading(false)
          setRetrying(false)
        }
      }
    },
    [debouncedSearch, stageFilter, riskFilter, pageIndex],
  )

  useEffect(() => {
    const controller = new AbortController()
    void (async () => {
      await Promise.resolve()
      if (!controller.signal.aborted) {
        await loadDirectory(controller.signal, false)
      }
    })()
    return () => controller.abort()
  }, [loadDirectory])

  const handleStageChange = (value: string) => {
    setStageFilter(value)
    setPageIndex(0)
  }

  const handleRiskChange = (value: '' | UserRiskCategory) => {
    setRiskFilter(value)
    setPageIndex(0)
  }

  const handleResetFilters = () => {
    setSearchInput('')
    setDebouncedSearch('')
    setStageFilter('')
    setRiskFilter('')
    setPageIndex(0)
  }

  const operationalTotal = summary ? summary.total_non_test_cohort_members : null
  const animatedOperationalTotal = usePatientCountUp(operationalTotal)
  const animatedMatchingTotal = usePatientCountUp(loading && !members.length ? null : totalMatching)

  const hasActiveFilters = Boolean(searchInput.trim() || stageFilter || riskFilter)
  const totalPages = Math.max(1, Math.ceil(totalMatching / PAGE_SIZE))
  const startRow = totalMatching === 0 ? 0 : pageIndex * PAGE_SIZE + 1
  const endRow = Math.min(totalMatching, pageIndex * PAGE_SIZE + members.length)
  const rowAnimKey = `${debouncedSearch}|${stageFilter}|${riskFilter}|${pageIndex}`

  return (
    <AppShell
      title="Patient Directory"
      subtitle="Search and view monitored members and their kidney-health information."
      breadcrumbs={[{ label: 'Overview', to: '/' }, { label: 'Patients' }]}
      hideSystemTelemetry
      headerActions={
        <div
          data-testid="patients-header-cohort-indicator"
          className="inline-flex items-center gap-2 rounded-full border border-teal-200/80 bg-teal-50/70 px-3 py-1 text-xs font-semibold text-[#0F766E]"
        >
          <span className="h-1.5 w-1.5 rounded-full bg-[#0F766E]" aria-hidden="true" />
          <span className="tabular-nums">
            {operationalTotal !== null
              ? `${operationalTotal} Monitored Members`
              : loading
                ? 'Loading Cohort'
                : 'Cohort Unavailable'}
          </span>
        </div>
      }
    >
      <div className="space-y-6">
        {/* SECTION 3 — MEMBER SUMMARY CARD */}
        <section
          aria-label="Member Summary"
          className="pm-pt-section pm-pt-stagger-1"
        >
          {loading && !summary ? (
            <div
              data-testid="patients-summary-skeleton"
              className="rounded-xl border border-slate-200 bg-white p-5 shadow-2xs"
            >
              <div className="flex items-center justify-between gap-4">
                <div className="space-y-2.5">
                  <div className="pm-pt-skeleton h-3.5 w-40 rounded" />
                  <div className="pm-pt-skeleton h-8 w-20 rounded" />
                  <div className="pm-pt-skeleton h-3 w-36 rounded" />
                </div>
                <div className="pm-pt-skeleton h-12 w-12 rounded-xl" />
              </div>
            </div>
          ) : (
            <div className="pm-pt-card flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-2xs sm:p-6">
              <div className="space-y-1">
                <h2 className="text-sm font-semibold text-[#0B1B34]">Total Monitored Members</h2>
                <div
                  data-testid="patients-total-monitored"
                  className="tabular-nums text-3xl font-bold tracking-tight text-[#0B1B34] sm:text-4xl"
                >
                  {animatedOperationalTotal !== null ? animatedOperationalTotal : 'Unavailable'}
                </div>
                <p className="text-xs text-slate-500">Current operational cohort</p>
              </div>
              <div
                className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl border border-teal-200/80 bg-teal-50 text-[#0F766E]"
                aria-hidden="true"
              >
                <Users className="h-6 w-6" />
              </div>
            </div>
          )}
        </section>

        {/* SECTION 4 — SEARCH AND FILTERS */}
        <section
          aria-label="Search and Filters"
          className="pm-pt-section pm-pt-stagger-2 rounded-xl border border-slate-200 bg-white p-4 shadow-2xs sm:p-5"
        >
          <div className="grid grid-cols-1 gap-3 md:grid-cols-12 md:items-end">
            <div className="md:col-span-5">
              <label
                htmlFor="patients-search-input"
                className="mb-1.5 block text-xs font-semibold text-slate-700"
              >
                Search Members
              </label>
              <div className="pm-pt-search-box relative rounded-lg border border-slate-300 bg-slate-50">
                <Search
                  className="pm-pt-search-icon pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400"
                  aria-hidden="true"
                />
                <input
                  id="patients-search-input"
                  type="text"
                  value={searchInput}
                  onChange={(e) => setSearchInput(e.target.value)}
                  placeholder="Search by patient ID or patient name..."
                  aria-label="Search by patient ID or patient name"
                  className="w-full rounded-lg bg-transparent py-2 pr-9 pl-9 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none"
                />
                {searchInput ? (
                  <button
                    type="button"
                    onClick={() => {
                      setSearchInput('')
                      setDebouncedSearch('')
                      setPageIndex(0)
                    }}
                    aria-label="Clear search"
                    className="pm-pt-btn pm-focus-ring absolute top-1/2 right-2 -translate-y-1/2 rounded-md p-1 text-slate-400 hover:bg-slate-200/70 hover:text-slate-700"
                  >
                    <X className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                ) : null}
              </div>
            </div>

            <div className="md:col-span-3">
              <label
                htmlFor="patients-stage-filter"
                className="mb-1.5 block text-xs font-semibold text-slate-700"
              >
                CKD Stage
              </label>
              <select
                id="patients-stage-filter"
                aria-label="Filter by CKD Stage"
                value={stageFilter}
                onChange={(e) => handleStageChange(e.target.value)}
                className="pm-pt-select pm-focus-ring w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800"
              >
                {STAGE_OPTIONS.map((opt) => (
                  <option key={opt.value || 'all'} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="md:col-span-2">
              <label
                htmlFor="patients-risk-filter"
                className="mb-1.5 block text-xs font-semibold text-slate-700"
              >
                Risk Level
              </label>
              <select
                id="patients-risk-filter"
                aria-label="Filter by Risk Level"
                value={riskFilter}
                onChange={(e) => handleRiskChange(e.target.value as '' | UserRiskCategory)}
                className="pm-pt-select pm-focus-ring w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800"
              >
                {RISK_OPTIONS.map((opt) => (
                  <option key={opt.value || 'all'} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex items-center justify-between gap-2 md:col-span-2 md:justify-end">
              <button
                type="button"
                onClick={handleResetFilters}
                disabled={!hasActiveFilters}
                className="pm-pt-btn pm-focus-ring inline-flex w-full items-center justify-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-45 md:w-auto"
              >
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Reset Filters</span>
              </button>
            </div>
          </div>

          <div className="mt-3.5 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3 text-xs">
            <div className="flex flex-wrap items-center gap-2 text-slate-600">
              <span>
                Matching members:{' '}
                <strong data-testid="patients-matching-count" className="tabular-nums text-[#0B1B34]">
                  {loading && members.length === 0 ? '...' : (animatedMatchingTotal ?? totalMatching)}
                </strong>
              </span>
              {stageFilter ? (
                <span className="pm-pt-filter-pill rounded-full border border-teal-200 bg-teal-50 px-2.5 py-0.5 text-[11px] font-medium text-[#0F766E]">
                  Stage: {stageFilter === 'UNCONFIRMED' ? 'Unconfirmed' : stageFilter}
                </span>
              ) : null}
              {riskFilter ? (
                <span className="pm-pt-filter-pill rounded-full border border-sky-200 bg-sky-50 px-2.5 py-0.5 text-[11px] font-medium text-[#0369A1]">
                  Risk: {formatRiskLabel(riskFilter)}
                </span>
              ) : null}
              {debouncedSearch ? (
                <span className="pm-pt-filter-pill rounded-full border border-slate-200 bg-slate-100 px-2.5 py-0.5 text-[11px] font-medium text-slate-700">
                  Query: “{debouncedSearch}”
                </span>
              ) : null}
            </div>
          </div>
        </section>

        {/* SECTION 5 & 6 — PATIENT RECORDS TABLE + MOBILE CARDS + PAGINATION */}
        <section
          ref={tableRevealRef}
          aria-label="Patient Records"
          className={`pm-pt-section pm-pt-stagger-3 pm-pt-reveal overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xs ${
            tableVisible ? 'is-visible' : ''
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
            <div>
              <h2 className="text-base font-semibold text-[#0B1B34]">Patient Records</h2>
              <p className="mt-0.5 text-xs text-slate-500">
                Member information and latest available kidney-health indicators.
              </p>
            </div>
            <span className="tabular-nums rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-semibold text-slate-700">
              {operationalTotal !== null
                ? `${totalMatching} of ${operationalTotal} operational members`
                : 'Operational Directory'}
            </span>
          </div>

          {loading ? (
            <div data-testid="patients-table-skeleton" className="space-y-3 p-5">
              {Array.from({ length: 6 }).map((_, idx) => (
                <div
                  key={idx}
                  className="grid grid-cols-5 items-center gap-4 border-b border-slate-100 pb-3 last:border-b-0 last:pb-0"
                >
                  <div className="space-y-1.5">
                    <div className="pm-pt-skeleton h-3.5 w-24 rounded" />
                    <div className="pm-pt-skeleton h-3 w-32 rounded" />
                  </div>
                  <div className="pm-pt-skeleton h-6 w-14 rounded-full" />
                  <div className="pm-pt-skeleton h-4 w-24 rounded" />
                  <div className="pm-pt-skeleton h-6 w-16 rounded-full" />
                  <div className="ml-auto pm-pt-skeleton h-7 w-16 rounded-lg" />
                </div>
              ))}
            </div>
          ) : error ? (
            <div className="p-8 text-center">
              <div className="pm-pt-empty-icon mx-auto flex h-12 w-12 items-center justify-center rounded-full border border-rose-200 bg-rose-50 text-rose-600">
                <AlertCircle className="h-6 w-6" aria-hidden="true" />
              </div>
              <h3 className="mt-3 text-sm font-semibold text-[#0B1B34]">
                Patient information is temporarily unavailable.
              </h3>
              <p className="mt-1 text-xs text-slate-500">{error.message}</p>
              <button
                type="button"
                disabled={retrying}
                onClick={() => void loadDirectory(undefined, true)}
                className="pm-pt-btn pm-focus-ring mt-4 inline-flex items-center gap-1.5 rounded-lg bg-[#0F766E] px-4 py-2 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-60"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${retrying ? 'animate-spin' : ''}`}
                  aria-hidden="true"
                />
                <span>{retrying ? 'Retrying...' : 'Retry'}</span>
              </button>
            </div>
          ) : members.length === 0 ? (
            <div className="p-8 text-center">
              <div className="pm-pt-empty-icon mx-auto flex h-12 w-12 items-center justify-center rounded-full border border-slate-200 bg-slate-50 text-slate-500">
                <SearchX className="h-6 w-6" aria-hidden="true" />
              </div>
              <h3 className="mt-3 text-sm font-semibold text-[#0B1B34]">No members found</h3>
              <p className="mt-1 text-xs text-slate-500">Try changing your search or filters.</p>
              {hasActiveFilters ? (
                <button
                  type="button"
                  onClick={handleResetFilters}
                  className="pm-pt-btn pm-focus-ring mt-4 inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3.5 py-1.5 text-xs font-semibold text-[#0F766E] hover:bg-teal-50"
                >
                  <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Reset Filters</span>
                </button>
              ) : null}
            </div>
          ) : (
            <>
              {/* Desktop / Tablet 5-column table */}
              <div className="hidden overflow-x-auto md:block">
                <table
                  aria-label="Patient directory table"
                  className="min-w-full divide-y divide-slate-200 text-left text-sm"
                >
                  <thead className="bg-slate-50/80 text-[11px] font-semibold tracking-wider text-slate-500 uppercase">
                    <tr>
                      <th scope="col" className="px-5 py-3.5">
                        PATIENT
                      </th>
                      <th scope="col" className="px-5 py-3.5">
                        STAGE
                      </th>
                      <th scope="col" className="px-5 py-3.5">
                        eGFR
                      </th>
                      <th scope="col" className="px-5 py-3.5">
                        RISK
                      </th>
                      <th scope="col" className="px-5 py-3.5 text-right">
                        ACTION
                      </th>
                    </tr>
                  </thead>
                  <tbody key={rowAnimKey} className="divide-y divide-slate-100 bg-white">
                    {members.map((member, idx) => (
                      <tr
                        key={member.patient_id}
                        style={{ animationDelay: `${idx * 28}ms` }}
                        className="pm-pt-row hover:bg-slate-50/90"
                      >
                        <td className="px-5 py-4 align-middle">
                          <div className="font-mono text-sm font-semibold text-[#0B1B34]">
                            {member.patient_id}
                          </div>
                          <div className="mt-0.5 text-xs text-slate-500">
                            {member.patient_name ?? 'Name unavailable'}
                          </div>
                        </td>
                        <td className="px-5 py-4 align-middle">
                          {member.confirmed_ckd_stage ? (
                            <span className="inline-flex items-center rounded-full border border-slate-200 bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-[#0B1B34]">
                              {member.confirmed_ckd_stage}
                            </span>
                          ) : (
                            <span className="inline-flex items-center rounded-full border border-slate-200 bg-white px-2.5 py-0.5 text-xs font-medium text-slate-500">
                              Unconfirmed
                            </span>
                          )}
                        </td>
                        <td className="tabular-nums px-5 py-4 align-middle">
                          {member.latest_egfr !== null && member.latest_egfr !== undefined ? (
                            <div>
                              <span className="text-sm font-semibold text-[#0B1B34]">
                                {member.latest_egfr.toFixed(1)}
                              </span>
                              <span className="ml-1.5 text-xs text-slate-500">
                                mL/min/1.73m²
                              </span>
                            </div>
                          ) : (
                            <span className="text-xs text-slate-400">Not recorded</span>
                          )}
                        </td>
                        <td className="px-5 py-4 align-middle">
                          {member.risk_category ? (
                            <span
                              className={`pm-pt-risk-badge inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold ${RISK_BADGE_CLASSES[member.risk_category]}`}
                            >
                              {formatRiskLabel(member.risk_category)}
                            </span>
                          ) : (
                            <span className="inline-flex items-center rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-xs font-medium text-slate-500">
                              Unavailable
                            </span>
                          )}
                        </td>
                        <td className="px-5 py-4 text-right align-middle">
                          <Link
                            to={`/patients/${encodeURIComponent(member.patient_id)}`}
                            className="pm-pt-view-link pm-focus-ring inline-flex items-center gap-1 rounded-lg border border-teal-200/80 bg-teal-50/70 px-3 py-1.5 text-xs font-semibold text-[#0F766E] hover:border-[#0F766E] hover:bg-[#0F766E] hover:text-white"
                          >
                            <span>View</span>
                            <ArrowRight
                              className="pm-pt-view-arrow h-3.5 w-3.5"
                              aria-hidden="true"
                            />
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Mobile card layout (< 768px) */}
              <div key={`m-${rowAnimKey}`} className="divide-y divide-slate-100 md:hidden">
                {members.map((member, idx) => (
                  <article
                    key={member.patient_id}
                    style={{ animationDelay: `${idx * 28}ms` }}
                    className="pm-pt-row space-y-3 p-4 hover:bg-slate-50/80"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <div className="font-mono text-sm font-semibold text-[#0B1B34]">
                          {member.patient_id}
                        </div>
                        <div className="truncate text-xs text-slate-500">
                          {member.patient_name ?? 'Name unavailable'}
                        </div>
                      </div>
                      {member.risk_category ? (
                        <span
                          className={`pm-pt-risk-badge inline-flex shrink-0 items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold ${RISK_BADGE_CLASSES[member.risk_category]}`}
                        >
                          {formatRiskLabel(member.risk_category)}
                        </span>
                      ) : (
                        <span className="inline-flex shrink-0 items-center rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-xs font-medium text-slate-500">
                          Unavailable
                        </span>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <div className="flex items-center gap-3">
                        <span className="inline-flex items-center rounded-full border border-slate-200 bg-slate-100 px-2.5 py-0.5 font-semibold text-[#0B1B34]">
                          {member.confirmed_ckd_stage ?? 'Unconfirmed'}
                        </span>
                        <span className="tabular-nums text-slate-700">
                          {member.latest_egfr !== null && member.latest_egfr !== undefined ? (
                            <>
                              <strong>{member.latest_egfr.toFixed(1)}</strong>{' '}
                              <span className="text-slate-500">mL/min/1.73m²</span>
                            </>
                          ) : (
                            <span className="text-slate-400">eGFR not recorded</span>
                          )}
                        </span>
                      </div>

                      <Link
                        to={`/patients/${encodeURIComponent(member.patient_id)}`}
                        className="pm-pt-view-link pm-focus-ring inline-flex items-center gap-1 rounded-lg border border-teal-200/80 bg-teal-50/70 px-3 py-1.5 text-xs font-semibold text-[#0F766E] hover:border-[#0F766E] hover:bg-[#0F766E] hover:text-white"
                      >
                        <span>View</span>
                        <ArrowRight className="pm-pt-view-arrow h-3.5 w-3.5" aria-hidden="true" />
                      </Link>
                    </div>
                  </article>
                ))}
              </div>

              {/* SECTION 6 — PAGINATION */}
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 bg-slate-50/60 px-5 py-3.5 text-xs text-slate-600">
                <div data-testid="patients-pagination-summary" className="tabular-nums">
                  Showing{' '}
                  <strong className="text-[#0B1B34]">
                    {startRow}–{endRow}
                  </strong>{' '}
                  of <strong className="text-[#0B1B34]">{totalMatching}</strong> members
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setPageIndex((p) => Math.max(0, p - 1))}
                    disabled={pageIndex === 0}
                    className="pm-pt-btn pm-focus-ring inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-45"
                  >
                    <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Previous</span>
                  </button>

                  <span
                    data-testid="patients-active-page"
                    className="tabular-nums rounded-lg border border-teal-200/80 bg-teal-50/80 px-3 py-1.5 font-semibold text-[#0F766E]"
                  >
                    Page {pageIndex + 1} of {totalPages}
                  </span>

                  <button
                    type="button"
                    onClick={() => setPageIndex((p) => Math.min(totalPages - 1, p + 1))}
                    disabled={pageIndex + 1 >= totalPages}
                    className="pm-pt-btn pm-focus-ring inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-45"
                  >
                    <span>Next</span>
                    <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                </div>
              </div>
            </>
          )}
        </section>
      </div>
    </AppShell>
  )
}
