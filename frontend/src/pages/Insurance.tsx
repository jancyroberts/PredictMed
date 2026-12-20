import {
  AlertCircle,
  BadgeCheck,
  Building2,
  ChevronLeft,
  ChevronRight,
  FileCheck2,
  FileText,
  Layers,
  RefreshCw,
  ShieldOff,
} from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'

import { PatientSelectorBar } from '../components/common/PatientSelectorBar'
import '../components/insurance/insurance.css'
import { useInsuranceCountUp } from '../components/insurance/useInsuranceCountUp'
import { AppShell } from '../components/layout/AppShell'
import { useCohort } from '../hooks/cohortContext'
import { useAsyncData } from '../hooks/useAsyncData'
import { fetchInsurance } from '../services/patientService'
import { formatCurrencyAmount, formatDateOnly } from '../utils/formatters'

const TABLE_PAGE_SIZE = 15

function claimStatusBadgeClass(status: string | null): string {
  switch ((status ?? '').toLowerCase()) {
    case 'approved':
      return 'bg-emerald-50 text-emerald-800 ring-emerald-200'
    case 'partially approved':
      return 'bg-sky-50 text-[#0369A1] ring-sky-200'
    case 'pending':
      return 'bg-amber-50 text-amber-800 ring-amber-200'
    case 'rejected':
      return 'bg-rose-50 text-rose-800 ring-rose-200'
    default:
      return 'bg-slate-100 text-slate-700 ring-slate-200'
  }
}

function InsuranceSelectorSkeleton() {
  return (
    <div
      aria-busy="true"
      aria-label="Loading selected member"
      className="pm-card flex flex-col justify-between gap-4 p-4 xl:flex-row xl:items-center"
    >
      <div className="space-y-2.5">
        <div className="pm-ins-skeleton h-4 w-32 rounded" />
        <div className="flex flex-wrap gap-2">
          <div className="pm-ins-skeleton h-9 w-48 rounded-lg" />
          <div className="pm-ins-skeleton h-9 w-60 rounded-lg" />
        </div>
        <div className="pm-ins-skeleton h-3.5 w-64 rounded" />
      </div>
      <div className="flex gap-2">
        <div className="pm-ins-skeleton h-8 w-16 rounded-lg" />
        <div className="pm-ins-skeleton h-8 w-20 rounded-lg" />
        <div className="pm-ins-skeleton h-8 w-24 rounded-lg" />
        <div className="pm-ins-skeleton h-8 w-20 rounded-lg" />
      </div>
    </div>
  )
}

function InsuranceBodySkeleton() {
  return (
    <div className="space-y-5" aria-busy="true" aria-label="Loading insurance history">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[0, 1, 2, 3].map((idx) => (
          <div key={idx} className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
            <div className="pm-ins-skeleton h-3.5 w-24 rounded" />
            <div className="pm-ins-skeleton mt-3 h-6 w-32 rounded" />
          </div>
        ))}
      </div>
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <div className="flex items-center justify-between pb-4">
          <div className="pm-ins-skeleton h-4 w-52 rounded" />
          <div className="pm-ins-skeleton h-8 w-36 rounded-lg" />
        </div>
        <div className="space-y-3">
          {[0, 1, 2, 3, 4].map((idx) => (
            <div key={idx} className="pm-ins-skeleton h-10 w-full rounded" />
          ))}
        </div>
      </div>
    </div>
  )
}

export function Insurance() {
  const { patientId } = useParams<{ patientId: string }>()
  const navigate = useNavigate()
  const {
    patients,
    patientsLoading,
    operationalPatients,
    operationalLoading,
    selectedPatientId,
    setSelectedPatientId,
    refreshCohort,
  } = useCohort()

  const selectorPatients = operationalPatients.length > 0 ? operationalPatients : patients
  const selectorLoading =
    operationalPatients.length > 0 ? false : operationalLoading || patientsLoading
  const activeId = patientId || selectedPatientId || selectorPatients[0]?.patient_id || ''

  const [categoryFilter, setCategoryFilter] = useState<string>('ALL')
  const [tablePage, setTablePage] = useState<number>(1)

  useEffect(() => {
    if (patientId && patientId !== selectedPatientId) {
      setSelectedPatientId(patientId)
    }
  }, [patientId, selectedPatientId, setSelectedPatientId])

  const state = useAsyncData(
    async (signal) => {
      if (!activeId) {
        return null
      }
      return fetchInsurance(
        activeId,
        {
          event_category: categoryFilter === 'ALL' ? undefined : categoryFilter,
          limit: 200,
        },
        signal,
      )
    },
    [activeId, categoryFilter],
  )

  const activeData =
    state.data && state.data.patient_id === activeId ? state.data : null

  const totalEventsCount = useInsuranceCountUp(
    activeData ? activeData.pagination.total : null,
    460,
  )

  const allEvents = useMemo(() => activeData?.events ?? [], [activeData])
  const totalPages = Math.max(1, Math.ceil(allEvents.length / TABLE_PAGE_SIZE))
  const safePage = Math.min(tablePage, totalPages)
  const paginatedEvents = useMemo(() => {
    const start = (safePage - 1) * TABLE_PAGE_SIZE
    return allEvents.slice(start, start + TABLE_PAGE_SIZE)
  }, [allEvents, safePage])

  const isRefreshing = selectorLoading || state.loading
  const showSelectorSkeleton = selectorLoading && selectorPatients.length === 0
  const showBodySkeleton = (!activeId && selectorLoading) || (state.loading && !activeData)

  const handleRefresh = () => {
    if (isRefreshing) {
      return
    }
    if (selectorPatients.length === 0) {
      refreshCohort()
    }
    state.refetch()
  }

  return (
    <AppShell
      title="Insurance"
      subtitle="View member coverage, insurance policies and claim history."
      breadcrumbs={[
        { label: 'Overview', to: '/' },
        { label: 'Patients', to: '/patients' },
        ...(activeId ? [{ label: activeId, to: `/patients/${encodeURIComponent(activeId)}` }] : []),
        { label: 'Insurance' },
      ]}
      hideSystemTelemetry
      headerActions={
        <div className="flex items-center gap-2">
          {state.loading && activeData !== null && (
            <span role="status" className="text-xs font-medium text-slate-500">
              Updating records...
            </span>
          )}
          <button
            type="button"
            onClick={handleRefresh}
            disabled={isRefreshing}
            aria-label="Refresh insurance data"
            className="pm-ins-btn pm-focus-ring inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-[#0F766E] shadow-2xs hover:border-teal-200 hover:bg-teal-50 disabled:cursor-not-allowed disabled:opacity-60"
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
      <div className="min-w-0 space-y-5">
        <div className="pm-ins-section pm-ins-stagger-1 min-w-0">
          {showSelectorSkeleton ? (
            <InsuranceSelectorSkeleton />
          ) : selectorPatients.length > 0 ? (
            <PatientSelectorBar
              patients={selectorPatients}
              selectedPatientId={activeId}
              onSelectPatient={(id) => {
                setSelectedPatientId(id)
                setTablePage(1)
                navigate(`/patients/${encodeURIComponent(id)}/insurance`)
              }}
              activeSection="insurance"
              searchable
              cleanPresentation
            />
          ) : null}
        </div>

        {showBodySkeleton ? (
          <InsuranceBodySkeleton />
        ) : state.error ? (
          <div
            role="alert"
            className="pm-ins-section rounded-xl border border-rose-200 bg-rose-50/70 p-6 text-center shadow-xs"
          >
            <div className="pm-ins-empty-icon mx-auto flex h-11 w-11 items-center justify-center rounded-full bg-rose-100 text-rose-700">
              <AlertCircle className="h-5 w-5" aria-hidden="true" />
            </div>
            <p className="mt-3 text-sm font-semibold text-rose-950">
              Insurance information is temporarily unavailable.
            </p>
            <p className="mt-1 text-xs text-rose-800">{state.error.message}</p>
            <button
              type="button"
              onClick={handleRefresh}
              className="pm-ins-btn pm-focus-ring mt-4 inline-flex items-center gap-1.5 rounded-lg border border-rose-300 bg-white px-3.5 py-1.5 text-xs font-semibold text-rose-900 shadow-2xs hover:bg-rose-100"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Retry</span>
            </button>
          </div>
        ) : !activeData ? null : !activeData.has_insurance ? (
          <div className="pm-ins-section rounded-xl border border-slate-200 bg-white p-10 text-center shadow-xs">
            <div className="pm-ins-empty-icon mx-auto flex h-11 w-11 items-center justify-center rounded-full bg-slate-100 text-slate-500">
              <ShieldOff className="h-5 w-5" aria-hidden="true" />
            </div>
            <p className="mt-3 text-sm font-semibold text-[#0B1B34]">
              No insurance records available for this member.
            </p>
            <p className="mt-1 text-xs text-slate-500">
              Member {activeId} currently has no linked insurance membership, policy, or claim records.
            </p>
          </div>
        ) : (
          <div className="min-w-0 space-y-5">
            {/* Four Compact Summary Cards */}
            <section
              aria-label="Insurance summary"
              className="grid min-w-0 grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4"
            >
              <article className="pm-ins-section pm-ins-stagger-1 pm-ins-card min-w-0 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">
                      Member ID
                    </p>
                    <p
                      data-testid="ins-member-id"
                      className="mt-2 truncate font-mono text-sm font-bold text-[#0B1B34]"
                    >
                      {activeData.insurance_member_id ?? 'Not available'}
                    </p>
                  </div>
                  <div className="pm-ins-icon-badge flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-sky-50 text-[#0369A1] ring-1 ring-sky-200">
                    <BadgeCheck className="h-4 w-4" aria-hidden="true" />
                  </div>
                </div>
              </article>

              <article className="pm-ins-section pm-ins-stagger-2 pm-ins-card min-w-0 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">
                      Insurance Provider
                    </p>
                    <p
                      data-testid="ins-provider"
                      className="mt-2 break-words text-sm font-semibold text-[#0B1B34]"
                    >
                      {activeData.insurance_provider ?? 'Not available'}
                    </p>
                  </div>
                  <div className="pm-ins-icon-badge flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-teal-50 text-[#0F766E] ring-1 ring-teal-200">
                    <Building2 className="h-4 w-4" aria-hidden="true" />
                  </div>
                </div>
              </article>

              <article className="pm-ins-section pm-ins-stagger-3 pm-ins-card min-w-0 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">
                      Latest Policy Number
                    </p>
                    <p
                      data-testid="ins-policy-number"
                      className="mt-2 truncate font-mono text-sm font-semibold text-[#0B1B34]"
                    >
                      {activeData.policy_number ?? 'Not available'}
                    </p>
                  </div>
                  <div className="pm-ins-icon-badge flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-indigo-50 text-indigo-700 ring-1 ring-indigo-200">
                    <FileText className="h-4 w-4" aria-hidden="true" />
                  </div>
                </div>
              </article>

              <article className="pm-ins-section pm-ins-stagger-4 pm-ins-card min-w-0 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">
                      Total Insurance Events
                    </p>
                    <p
                      data-testid="ins-total-events"
                      className="tabular-nums mt-1.5 text-xl font-bold text-[#0F766E]"
                    >
                      {totalEventsCount ?? activeData.pagination.total}
                    </p>
                  </div>
                  <div className="pm-ins-icon-badge flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-teal-50 text-[#0F766E] ring-1 ring-teal-200">
                    <Layers className="h-4 w-4" aria-hidden="true" />
                  </div>
                </div>
              </article>
            </section>

            {/* Chronological Insurance History */}
            <section
              aria-label="Chronological Insurance History"
              className="pm-ins-section pm-ins-stagger-3 pm-card min-w-0 w-full overflow-hidden"
            >
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-4">
                <div className="flex items-center gap-2">
                  <FileCheck2 className="h-4 w-4 text-[#0F766E]" aria-hidden="true" />
                  <h2 className="text-sm font-bold text-[#0B1B34]">
                    Chronological Insurance History ({activeData.events.length})
                  </h2>
                </div>
                <select
                  aria-label="Filter insurance events by category"
                  value={categoryFilter}
                  onChange={(e) => {
                    setCategoryFilter(e.target.value)
                    setTablePage(1)
                  }}
                  className="pm-ins-select pm-focus-ring rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-800 focus:bg-white focus:outline-none"
                >
                  <option value="ALL">All Categories</option>
                  <option value="Insurance Membership">Insurance Membership</option>
                  <option value="Policy">Policy</option>
                  <option value="Claim">Claim</option>
                </select>
              </div>

              {allEvents.length === 0 ? (
                <div className="p-8 text-center">
                  <div className="pm-ins-empty-icon mx-auto flex h-10 w-10 items-center justify-center rounded-full bg-slate-100 text-slate-500">
                    <FileCheck2 className="h-5 w-5" aria-hidden="true" />
                  </div>
                  <p className="mt-3 text-sm font-semibold text-[#0B1B34]">
                    {categoryFilter === 'ALL'
                      ? 'No insurance records available for this member.'
                      : 'No insurance records match the selected category.'}
                  </p>
                  {categoryFilter !== 'ALL' && (
                    <button
                      type="button"
                      onClick={() => {
                        setCategoryFilter('ALL')
                        setTablePage(1)
                      }}
                      className="pm-ins-btn pm-focus-ring mt-3 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-[#0F766E] hover:bg-teal-50"
                    >
                      Show All Categories
                    </button>
                  )}
                </div>
              ) : (
                <>
                  <div className="w-full max-w-full overflow-x-auto">
                    <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                      <thead className="bg-slate-50 text-[11px] font-semibold tracking-wide text-slate-600 uppercase">
                        <tr>
                          <th className="px-4 py-3">DATE</th>
                          <th className="px-4 py-3">CATEGORY</th>
                          <th className="px-4 py-3">RECORD / POLICY / CLAIM</th>
                          <th className="px-4 py-3">SUMMARY</th>
                          <th className="px-4 py-3">CLAIM STATUS</th>
                          <th className="px-4 py-3 text-right">BILLED</th>
                          <th className="px-4 py-3 text-right">APPROVED</th>
                          <th className="px-4 py-3 text-right">REJECTED</th>
                        </tr>
                      </thead>
                      <tbody
                        key={`${activeId}-${categoryFilter}-${safePage}`}
                        className="divide-y divide-slate-100 bg-white"
                      >
                        {paginatedEvents.map((ev, idx) => (
                          <tr
                            key={ev.event_id}
                            style={{ animationDelay: `${Math.min(idx, 10) * 24}ms` }}
                            className="pm-ins-row hover:bg-slate-50/80"
                          >
                            <td className="tabular-nums whitespace-nowrap px-4 py-3 text-slate-600">
                              {ev.event_date ? formatDateOnly(ev.event_date) : 'Date unavailable'}
                            </td>
                            <td className="whitespace-nowrap px-4 py-3">
                              <span className="pm-ins-badge inline-flex rounded bg-teal-50 px-2 py-0.5 font-semibold text-[#0F766E] ring-1 ring-teal-200">
                                {ev.event_category}
                              </span>
                            </td>
                            <td className="whitespace-nowrap px-4 py-3 font-mono text-slate-700">
                              {ev.claim_id ?? ev.policy_id ?? ev.insurance_member_id ?? ev.source_record_id}
                            </td>
                            <td className="px-4 py-3">
                              <p className="font-semibold text-[#0B1B34]">{ev.title}</p>
                              {ev.description && (
                                <p className="mt-0.5 text-slate-500">{ev.description}</p>
                              )}
                            </td>
                            <td className="whitespace-nowrap px-4 py-3">
                              {ev.claim_status ? (
                                <span
                                  className={`pm-ins-badge inline-flex rounded-md px-2 py-0.5 font-semibold ring-1 ${claimStatusBadgeClass(
                                    ev.claim_status,
                                  )}`}
                                >
                                  {ev.claim_status}
                                </span>
                              ) : (
                                <span className="text-slate-400">—</span>
                              )}
                            </td>
                            <td className="tabular-nums whitespace-nowrap px-4 py-3 text-right font-semibold text-[#0B1B34]">
                              {formatCurrencyAmount(ev.bill_amount, ev.currency)}
                            </td>
                            <td className="tabular-nums whitespace-nowrap px-4 py-3 text-right font-semibold text-[#0F766E]">
                              {formatCurrencyAmount(ev.approved_amount, ev.currency)}
                            </td>
                            <td className="tabular-nums whitespace-nowrap px-4 py-3 text-right text-slate-600">
                              {formatCurrencyAmount(ev.rejected_amount, ev.currency)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  {totalPages > 1 && (
                    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 bg-slate-50/60 px-5 py-3 text-xs">
                      <p className="tabular-nums text-slate-600">
                        Showing {(safePage - 1) * TABLE_PAGE_SIZE + 1}–
                        {Math.min(safePage * TABLE_PAGE_SIZE, allEvents.length)} of{' '}
                        {allEvents.length} events
                      </p>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          disabled={safePage <= 1}
                          onClick={() => setTablePage((p) => Math.max(1, p - 1))}
                          className="pm-ins-btn pm-focus-ring inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-semibold text-slate-700 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-45"
                        >
                          <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Previous</span>
                        </button>
                        <span className="tabular-nums px-1 font-semibold text-slate-700">
                          Page {safePage} of {totalPages}
                        </span>
                        <button
                          type="button"
                          disabled={safePage >= totalPages}
                          onClick={() => setTablePage((p) => Math.min(totalPages, p + 1))}
                          className="pm-ins-btn pm-focus-ring inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-semibold text-slate-700 hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-45"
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
          </div>
        )}
      </div>
    </AppShell>
  )
}
