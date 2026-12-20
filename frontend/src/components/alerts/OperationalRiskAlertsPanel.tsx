import {
  Activity,
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ChevronRight as RowChevron,
  RefreshCw,
  Search,
  ShieldAlert,
  Users,
} from 'lucide-react'
import { type KeyboardEvent, useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { useCohort } from '../../hooks/cohortContext'
import { type ApiClientError, toApiClientError } from '../../services/api'
import {
  fetchCareManagementMembers,
  fetchCareManagementSummary,
} from '../../services/careManagementService'
import type {
  CareManagementMemberSummary,
  CareManagementSummaryResponse,
  UserRiskCategory,
} from '../../types/api'
import { formatProbabilityPercent } from '../../utils/riskMapping'
import './alerts.css'
import { useAlertsCountUp, useAlertsPrefersReducedMotion } from './useAlertsCountUp'

const PAGE_SIZE = 15

export type AlertsSortOption = 'priority' | '90d_desc' | '180d_desc' | 'name_asc'

const RISK_PRIORITY_ORDER: Record<string, number> = {
  HIGH: 0,
  MEDIUM: 1,
  LOW: 2,
}

function riskLabel(category: UserRiskCategory | null): string {
  switch (category) {
    case 'HIGH':
      return 'High'
    case 'MEDIUM':
      return 'Medium'
    case 'LOW':
      return 'Low'
    default:
      return 'Unavailable'
  }
}

function riskBadgeStyle(category: UserRiskCategory | null): string {
  switch (category) {
    case 'HIGH':
      return 'bg-rose-50 text-rose-700 ring-1 ring-rose-200'
    case 'MEDIUM':
      return 'bg-amber-50 text-amber-700 ring-1 ring-amber-200'
    case 'LOW':
      return 'bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200'
    default:
      return 'bg-slate-100 text-slate-600 ring-1 ring-slate-200'
  }
}

function riskDotStyle(category: UserRiskCategory | null): string {
  switch (category) {
    case 'HIGH':
      return 'bg-rose-500'
    case 'MEDIUM':
      return 'bg-amber-500'
    case 'LOW':
      return 'bg-emerald-500'
    default:
      return 'bg-slate-400'
  }
}

function sortMembersGlobal(
  items: CareManagementMemberSummary[],
  sortBy: AlertsSortOption,
): CareManagementMemberSummary[] {
  const copy = [...items]
  if (sortBy === 'priority') {
    copy.sort((a, b) => {
      const ra = a.risk_category ? (RISK_PRIORITY_ORDER[a.risk_category] ?? 9) : 9
      const rb = b.risk_category ? (RISK_PRIORITY_ORDER[b.risk_category] ?? 9) : 9
      if (ra !== rb) return ra - rb
      const p180a = a.horizon_180d_probability ?? -1
      const p180b = b.horizon_180d_probability ?? -1
      if (p180a !== p180b) return p180b - p180a
      const p90a = a.horizon_90d_probability ?? -1
      const p90b = b.horizon_90d_probability ?? -1
      if (p90a !== p90b) return p90b - p90a
      return a.patient_id.localeCompare(b.patient_id)
    })
    return copy
  }
  if (sortBy === '90d_desc') {
    copy.sort((a, b) => {
      const p90a = a.horizon_90d_probability ?? -1
      const p90b = b.horizon_90d_probability ?? -1
      if (p90a !== p90b) return p90b - p90a
      const p180a = a.horizon_180d_probability ?? -1
      const p180b = b.horizon_180d_probability ?? -1
      if (p180a !== p180b) return p180b - p180a
      return a.patient_id.localeCompare(b.patient_id)
    })
    return copy
  }
  if (sortBy === '180d_desc') {
    copy.sort((a, b) => {
      const p180a = a.horizon_180d_probability ?? -1
      const p180b = b.horizon_180d_probability ?? -1
      if (p180a !== p180b) return p180b - p180a
      const p90a = a.horizon_90d_probability ?? -1
      const p90b = b.horizon_90d_probability ?? -1
      if (p90a !== p90b) return p90b - p90a
      return a.patient_id.localeCompare(b.patient_id)
    })
    return copy
  }
  // name_asc
  copy.sort((a, b) => {
    const na = (a.patient_name ?? '').trim()
    const nb = (b.patient_name ?? '').trim()
    if (!na && !nb) return a.patient_id.localeCompare(b.patient_id)
    if (!na) return 1
    if (!nb) return -1
    const cmp = na.localeCompare(nb, undefined, { sensitivity: 'base' })
    return cmp !== 0 ? cmp : a.patient_id.localeCompare(b.patient_id)
  })
  return copy
}

function SummaryStatCard({
  label,
  value,
  subtitle,
  icon: Icon,
  cardAnimClass,
  borderHoverClass,
  iconBgClass,
  valueTextClass,
  testId,
  loading,
}: {
  label: string
  value: number | null
  subtitle: string
  icon: typeof Users
  cardAnimClass: string
  borderHoverClass: string
  iconBgClass: string
  valueTextClass: string
  testId: string
  loading: boolean
}) {
  const animated = useAlertsCountUp(value, 280)

  return (
    <article
      className={`${cardAnimClass} pm-al-card min-w-0 rounded-2xl border border-slate-200/90 bg-white p-5 shadow-xs ${borderHoverClass}`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">{label}</p>
          {loading && value === null ? (
            <div className="pm-al-skeleton mt-2.5 h-8 w-16 rounded-md" />
          ) : (
            <p
              data-testid={testId}
              className={`tabular-nums mt-2 text-3xl font-extrabold tracking-tight ${valueTextClass}`}
            >
              {animated !== null ? animated : 'Unavailable'}
            </p>
          )}
        </div>
        <div
          className={`pm-al-icon flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ring-1 ${iconBgClass}`}
        >
          <Icon className="h-5 w-5" aria-hidden="true" />
        </div>
      </div>
      <p className="mt-3 text-xs text-slate-600">{subtitle}</p>
    </article>
  )
}

function AlertsTableSkeleton() {
  return (
    <div className="space-y-3 p-5" aria-busy="true" aria-label="Loading member risk overview">
      {[0, 1, 2, 3, 4, 5].map((idx) => (
        <div key={idx} className="pm-al-skeleton h-12 w-full rounded-lg" />
      ))}
    </div>
  )
}

export function OperationalRiskAlertsPanel() {
  const navigate = useNavigate()
  const { setSelectedPatientId } = useCohort()
  const prefersReduced = useAlertsPrefersReducedMotion()

  const [summary, setSummary] = useState<CareManagementSummaryResponse | null>(null)
  const [rawMembers, setRawMembers] = useState<CareManagementMemberSummary[]>([])
  const [loading, setLoading] = useState<boolean>(true)
  const [error, setError] = useState<ApiClientError | null>(null)

  const [searchQuery, setSearchQuery] = useState<string>('')
  const [riskFilter, setRiskFilter] = useState<'' | UserRiskCategory>('')
  const [sortBy, setSortBy] = useState<AlertsSortOption>('priority')
  const [page, setPage] = useState<number>(0)
  const [barMounted, setBarMounted] = useState<boolean>(() => prefersReduced)

  const loadAlerts = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true)
      setError(null)
      try {
        const [sumRes, memRes] = await Promise.all([
          fetchCareManagementSummary(undefined, signal),
          fetchCareManagementMembers(
            {
              risk_category: riskFilter || undefined,
              search: searchQuery.trim() || undefined,
              limit: 100,
              offset: 0,
            },
            signal,
          ),
        ])

        if (signal?.aborted) {
          return
        }

        // Defensively deduplicate by patient_id
        const seen = new Set<string>()
        const uniqueMembers: CareManagementMemberSummary[] = []
        for (const m of memRes.members) {
          if (!seen.has(m.patient_id)) {
            seen.add(m.patient_id)
            uniqueMembers.push(m)
          }
        }

        setSummary(sumRes)
        setRawMembers(uniqueMembers)
      } catch (err) {
        if (!signal?.aborted) {
          setError(toApiClientError(err))
        }
      } finally {
        if (!signal?.aborted) {
          setLoading(false)
        }
      }
    },
    [riskFilter, searchQuery],
  )

  useEffect(() => {
    const controller = new AbortController()
    void (async () => {
      await Promise.resolve()
      if (!controller.signal.aborted) {
        await loadAlerts(controller.signal)
      }
    })()
    return () => controller.abort()
  }, [loadAlerts])

  useEffect(() => {
    if (!summary || prefersReduced) {
      return
    }
    const rafId = requestAnimationFrame(() => setBarMounted(true))
    return () => cancelAnimationFrame(rafId)
  }, [summary, prefersReduced])

  const distribution = useMemo(() => {
    const total = summary?.total_non_test_cohort_members ?? 0
    if (!summary || total <= 0) {
      return {
        total: 0,
        highCount: 0,
        medCount: 0,
        lowCount: 0,
        highPctExact: 0,
        medPctExact: 0,
        lowPctExact: 0,
        highPctLabel: 0,
        medPctLabel: 0,
        lowPctLabel: 0,
      }
    }
    const highPctExact = (summary.high_risk_count / total) * 100
    const medPctExact = (summary.medium_risk_count / total) * 100
    const lowPctExact = (summary.low_risk_count / total) * 100
    return {
      total,
      highCount: summary.high_risk_count,
      medCount: summary.medium_risk_count,
      lowCount: summary.low_risk_count,
      highPctExact,
      medPctExact,
      lowPctExact,
      highPctLabel: Math.round(highPctExact),
      medPctLabel: Math.round(medPctExact),
      lowPctLabel: Math.round(lowPctExact),
    }
  }, [summary])

  const sortedMembers = useMemo(
    () => sortMembersGlobal(rawMembers, sortBy),
    [rawMembers, sortBy],
  )

  const totalMatching = sortedMembers.length
  const totalPages = Math.max(1, Math.ceil(totalMatching / PAGE_SIZE))
  const safePage = Math.min(page, totalPages - 1)

  const displayedMembers = useMemo(
    () => sortedMembers.slice(safePage * PAGE_SIZE, (safePage + 1) * PAGE_SIZE),
    [sortedMembers, safePage],
  )

  const handleOpenProfile = (patientId: string) => {
    setSelectedPatientId(patientId)
    navigate(`/patients/${encodeURIComponent(patientId)}`)
  }

  const handleRowKeyDown = (e: KeyboardEvent<HTMLTableRowElement>, patientId: string) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      handleOpenProfile(patientId)
    }
  }

  const hasActiveFilters = searchQuery.trim() !== '' || riskFilter !== ''

  return (
    <div className="pm-al-page min-w-0 space-y-6">
      {/* 1. FOUR RISK SUMMARY CARDS */}
      <section aria-label="Operational Cohort Risk Summary">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <SummaryStatCard
            label="Total Members"
            value={summary ? summary.total_non_test_cohort_members : null}
            subtitle="Operational cohort monitored"
            icon={Users}
            cardAnimClass="pm-al-card-1"
            borderHoverClass="hover:border-indigo-300"
            iconBgClass="bg-indigo-50 text-indigo-700 ring-indigo-200"
            valueTextClass="text-[#0B1B34]"
            testId="alerts-card-total"
            loading={loading}
          />
          <SummaryStatCard
            label="High Risk"
            value={summary ? summary.high_risk_count : null}
            subtitle={
              summary ? `${distribution.highPctLabel}% of monitored cohort` : 'Loading share of cohort'
            }
            icon={ShieldAlert}
            cardAnimClass="pm-al-card-2"
            borderHoverClass="hover:border-rose-300"
            iconBgClass="bg-rose-50 text-rose-600 ring-rose-200"
            valueTextClass="text-rose-700"
            testId="alerts-card-high"
            loading={loading}
          />
          <SummaryStatCard
            label="Medium Risk"
            value={summary ? summary.medium_risk_count : null}
            subtitle={
              summary ? `${distribution.medPctLabel}% of monitored cohort` : 'Loading share of cohort'
            }
            icon={AlertTriangle}
            cardAnimClass="pm-al-card-3"
            borderHoverClass="hover:border-amber-300"
            iconBgClass="bg-amber-50 text-amber-600 ring-amber-200"
            valueTextClass="text-amber-700"
            testId="alerts-card-medium"
            loading={loading}
          />
          <SummaryStatCard
            label="Low Risk"
            value={summary ? summary.low_risk_count : null}
            subtitle={
              summary ? `${distribution.lowPctLabel}% of monitored cohort` : 'Loading share of cohort'
            }
            icon={CheckCircle2}
            cardAnimClass="pm-al-card-4"
            borderHoverClass="hover:border-emerald-300"
            iconBgClass="bg-emerald-50 text-emerald-700 ring-emerald-200"
            valueTextClass="text-emerald-700"
            testId="alerts-card-low"
            loading={loading}
          />
        </div>
      </section>

      {/* 2. OPERATIONAL RISK TIER DISTRIBUTION */}
      {summary ? (
        <section
          aria-labelledby="risk-tier-distribution-heading"
          className="pm-card space-y-4 rounded-2xl border border-slate-200/90 bg-white p-5 shadow-xs"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2
              id="risk-tier-distribution-heading"
              className="text-sm font-bold tracking-tight text-[#0B1B34]"
            >
              Operational Risk Tier Distribution
            </h2>
            <span className="tabular-nums text-xs font-medium text-slate-500">
              {distribution.total} Members
            </span>
          </div>

          <div
            className="flex h-4 w-full overflow-hidden rounded-full bg-slate-100 p-0.5 ring-1 ring-slate-200"
            role="img"
            aria-label={`Operational risk tier distribution: High ${distribution.highCount} (${distribution.highPctLabel}%), Medium ${distribution.medCount} (${distribution.medPctLabel}%), Low ${distribution.lowCount} (${distribution.lowPctLabel}%)`}
          >
            {distribution.highCount > 0 ? (
              <div
                style={{ width: barMounted || prefersReduced ? `${distribution.highPctExact}%` : '0%' }}
                className="pm-al-bar-segment h-full rounded-l-full bg-rose-500"
                title={`High Risk: ${distribution.highCount} (${distribution.highPctLabel}%)`}
              />
            ) : null}
            {distribution.medCount > 0 ? (
              <div
                style={{ width: barMounted || prefersReduced ? `${distribution.medPctExact}%` : '0%' }}
                className="pm-al-bar-segment h-full bg-amber-500"
                title={`Medium Risk: ${distribution.medCount} (${distribution.medPctLabel}%)`}
              />
            ) : null}
            {distribution.lowCount > 0 ? (
              <div
                style={{ width: barMounted || prefersReduced ? `${distribution.lowPctExact}%` : '0%' }}
                className="pm-al-bar-segment h-full rounded-r-full bg-emerald-500"
                title={`Low Risk: ${distribution.lowCount} (${distribution.lowPctLabel}%)`}
              />
            ) : null}
          </div>

          <div className="flex flex-wrap items-center gap-3 text-xs">
            <div className="pm-al-legend-pill inline-flex items-center gap-2 rounded-lg border border-slate-200/80 px-3 py-1.5 text-slate-700">
              <span className="h-2.5 w-2.5 rounded-full bg-rose-500" aria-hidden="true" />
              <span className="font-medium">High Risk</span>
              <span className="tabular-nums font-bold text-[#0B1B34]">
                {distribution.highCount} ({distribution.highPctLabel}%)
              </span>
            </div>
            <div className="pm-al-legend-pill inline-flex items-center gap-2 rounded-lg border border-slate-200/80 px-3 py-1.5 text-slate-700">
              <span className="h-2.5 w-2.5 rounded-full bg-amber-500" aria-hidden="true" />
              <span className="font-medium">Medium Risk</span>
              <span className="tabular-nums font-bold text-[#0B1B34]">
                {distribution.medCount} ({distribution.medPctLabel}%)
              </span>
            </div>
            <div className="pm-al-legend-pill inline-flex items-center gap-2 rounded-lg border border-slate-200/80 px-3 py-1.5 text-slate-700">
              <span className="h-2.5 w-2.5 rounded-full bg-emerald-500" aria-hidden="true" />
              <span className="font-medium">Low Risk</span>
              <span className="tabular-nums font-bold text-[#0B1B34]">
                {distribution.lowCount} ({distribution.lowPctLabel}%)
              </span>
            </div>
          </div>
        </section>
      ) : null}

      {/* 3. MEMBER RISK OVERVIEW */}
      {error ? (
        <section
          aria-labelledby="member-risk-overview-heading"
          className="pm-card rounded-2xl border border-rose-200 bg-rose-50/70 p-6 text-center shadow-xs"
        >
          <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-full bg-rose-100 text-rose-700">
            <AlertCircle className="h-5 w-5" aria-hidden="true" />
          </div>
          <h2 id="member-risk-overview-heading" className="mt-3 text-sm font-bold text-rose-950">
            Member Risk Overview Unavailable
          </h2>
          <p className="mt-1 text-xs text-rose-800">{error.message}</p>
          <button
            type="button"
            onClick={() => void loadAlerts()}
            className="pm-al-btn pm-focus-ring mt-4 inline-flex items-center gap-1.5 rounded-lg border border-rose-300 bg-white px-3.5 py-1.5 text-xs font-semibold text-rose-900 shadow-2xs hover:bg-rose-100"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Retry</span>
          </button>
        </section>
      ) : (
        <section
          aria-labelledby="member-risk-overview-heading"
          className="pm-card overflow-hidden rounded-2xl border border-slate-200/90 bg-white shadow-xs"
        >
          {/* Section Header + Search / Risk Filter / Sort Toolbar */}
          <div className="flex flex-col gap-4 border-b border-slate-200/80 p-5 lg:flex-row lg:items-center lg:justify-between">
            <div>
              <h2
                id="member-risk-overview-heading"
                className="text-base font-bold tracking-tight text-[#0B1B34]"
              >
                Member Risk Overview
              </h2>
              <p className="mt-0.5 text-xs text-slate-600">
                View and identify members based on their CKD deterioration risk.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <div className="relative min-w-[220px] flex-1 sm:flex-initial">
                <Search
                  className="pointer-events-none absolute top-1/2 left-3 h-3.5 w-3.5 -translate-y-1/2 text-slate-400"
                  aria-hidden="true"
                />
                <input
                  type="search"
                  aria-label="Search by member ID or name"
                  value={searchQuery}
                  onChange={(e) => {
                    setSearchQuery(e.target.value)
                    setPage(0)
                  }}
                  placeholder="Search by member ID or name..."
                  className="pm-al-control pm-focus-ring w-full rounded-lg border border-slate-200 bg-slate-50 py-2 pr-3 pl-8 text-xs font-medium text-slate-900 placeholder:text-slate-400 focus:border-[#0F766E] focus:bg-white focus:outline-none sm:w-60"
                />
              </div>

              <select
                aria-label="Filter by risk category"
                value={riskFilter}
                onChange={(e) => {
                  setRiskFilter(e.target.value as '' | UserRiskCategory)
                  setPage(0)
                }}
                className="pm-al-control pm-focus-ring rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-800 focus:border-[#0F766E] focus:bg-white focus:outline-none"
              >
                <option value="">All Risk Categories</option>
                <option value="HIGH">High Risk</option>
                <option value="MEDIUM">Medium Risk</option>
                <option value="LOW">Low Risk</option>
              </select>

              <select
                aria-label="Sort members"
                value={sortBy}
                onChange={(e) => {
                  setSortBy(e.target.value as AlertsSortOption)
                  setPage(0)
                }}
                className="pm-al-control pm-focus-ring rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-800 focus:border-[#0F766E] focus:bg-white focus:outline-none"
              >
                <option value="priority">Risk Priority</option>
                <option value="90d_desc">90-Day Risk — Highest First</option>
                <option value="180d_desc">180-Day Risk — Highest First</option>
                <option value="name_asc">Member Name — A to Z</option>
              </select>
            </div>
          </div>

          {/* Member Table (Exactly 5 Clickable Columns) */}
          {loading ? (
            <AlertsTableSkeleton />
          ) : displayedMembers.length === 0 ? (
            <div className="p-10 text-center">
              <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-full bg-slate-100 text-slate-500">
                <Users className="h-5 w-5" aria-hidden="true" />
              </div>
              <p className="mt-3 text-sm font-semibold text-[#0B1B34]">
                No matching operational members found
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Try adjusting your search query or risk category filter.
              </p>
              {hasActiveFilters ? (
                <button
                  type="button"
                  onClick={() => {
                    setSearchQuery('')
                    setRiskFilter('')
                    setPage(0)
                  }}
                  className="pm-al-btn pm-focus-ring mt-4 rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-1.5 text-xs font-semibold text-[#0F766E] hover:bg-teal-50"
                >
                  Reset Filters
                </button>
              ) : null}
            </div>
          ) : (
            <>
              <div className="w-full max-w-full overflow-x-auto">
                <table className="min-w-full divide-y divide-slate-200/80 text-left text-xs">
                  <thead className="bg-slate-50/90 text-[11px] font-semibold tracking-wider text-slate-600 uppercase">
                    <tr>
                      <th className="px-5 py-3.5">Member</th>
                      <th className="px-4 py-3.5">Risk</th>
                      <th className="px-4 py-3.5">90-Day Risk</th>
                      <th className="px-4 py-3.5">180-Day Risk</th>
                      <th className="px-5 py-3.5">eGFR / Stage</th>
                    </tr>
                  </thead>
                  <tbody
                    key={`${sortBy}-${riskFilter}-${safePage}-${searchQuery}`}
                    className="divide-y divide-slate-100 bg-white"
                  >
                    {displayedMembers.map((member, idx) => {
                      const hasEgfr =
                        member.latest_egfr !== null && member.latest_egfr !== undefined
                      const hasStage = Boolean(member.confirmed_ckd_stage)
                      return (
                        <tr
                          key={member.patient_id}
                          tabIndex={0}
                          role="link"
                          aria-label={`Open profile for ${member.patient_id}${
                            member.patient_name ? ` — ${member.patient_name}` : ''
                          }`}
                          style={{ animationDelay: `${Math.min(idx, 12) * 20}ms` }}
                          onClick={() => handleOpenProfile(member.patient_id)}
                          onKeyDown={(e) => handleRowKeyDown(e, member.patient_id)}
                          className="pm-al-row group cursor-pointer"
                        >
                          <td className="px-5 py-3.5 align-middle">
                            <div className="flex items-center gap-2">
                              <div>
                                <div className="font-mono text-xs font-bold text-[#0B1B34] group-hover:text-[#0F766E]">
                                  {member.patient_id}
                                </div>
                                <div className="mt-0.5 text-xs text-slate-600">
                                  {member.patient_name ?? 'Unavailable'}
                                </div>
                              </div>
                            </div>
                          </td>

                          <td className="whitespace-nowrap px-4 py-3.5 align-middle">
                            <span
                              className={`pm-al-badge inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-bold ${riskBadgeStyle(
                                member.risk_category,
                              )}`}
                            >
                              <span
                                className={`h-1.5 w-1.5 rounded-full ${riskDotStyle(
                                  member.risk_category,
                                )}`}
                                aria-hidden="true"
                              />
                              {riskLabel(member.risk_category)}
                            </span>
                          </td>

                          <td className="tabular-nums whitespace-nowrap px-4 py-3.5 align-middle font-semibold text-[#0B1B34]">
                            {member.horizon_90d_probability !== null
                              ? formatProbabilityPercent(member.horizon_90d_probability)
                              : 'Unavailable'}
                          </td>

                          <td className="tabular-nums whitespace-nowrap px-4 py-3.5 align-middle font-semibold text-[#0B1B34]">
                            {member.horizon_180d_probability !== null
                              ? formatProbabilityPercent(member.horizon_180d_probability)
                              : 'Unavailable'}
                          </td>

                          <td className="px-5 py-3.5 align-middle">
                            <div className="flex items-center justify-between gap-3">
                              <div>
                                <div className="tabular-nums inline-flex items-center gap-1.5 font-semibold text-[#0B1B34]">
                                  <Activity
                                    className="h-3.5 w-3.5 text-[#0F766E]"
                                    aria-hidden="true"
                                  />
                                  <span>
                                    {hasEgfr
                                      ? `${member.latest_egfr!.toFixed(1)} mL/min/1.73 m²`
                                      : 'Unavailable'}
                                  </span>
                                </div>
                                <div className="mt-0.5 text-[11px] text-slate-500">
                                  {hasStage
                                    ? `Stage ${member.confirmed_ckd_stage}`
                                    : 'Stage Unavailable'}
                                </div>
                              </div>
                              <RowChevron
                                className="h-4 w-4 shrink-0 text-slate-300 transition-transform duration-150 group-hover:translate-x-0.5 group-hover:text-[#0F766E]"
                                aria-hidden="true"
                              />
                            </div>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>

              {/* Pagination Footer */}
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200/80 bg-slate-50/70 px-5 py-3.5 text-xs">
                <p className="tabular-nums text-slate-600">
                  Showing {safePage * PAGE_SIZE + 1}–
                  {Math.min((safePage + 1) * PAGE_SIZE, totalMatching)} of {totalMatching}{' '}
                  matching members
                </p>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={safePage <= 0 || loading}
                    onClick={() => setPage((p) => Math.max(0, p - 1))}
                    className="pm-al-btn pm-focus-ring inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-45"
                  >
                    <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Previous</span>
                  </button>
                  <span className="tabular-nums px-1.5 font-semibold text-[#0B1B34]">
                    Page {safePage + 1} of {totalPages}
                  </span>
                  <button
                    type="button"
                    disabled={safePage + 1 >= totalPages || loading}
                    onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
                    className="pm-al-btn pm-focus-ring inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-45"
                  >
                    <span>Next</span>
                    <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                </div>
              </div>
            </>
          )}
        </section>
      )}
    </div>
  )
}
