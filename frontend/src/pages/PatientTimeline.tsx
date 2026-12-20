import {
  AlertCircle,
  Calendar,
  CalendarX2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Clock,
  RefreshCw,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'

import { PatientSelectorBar } from '../components/common/PatientSelectorBar'
import '../components/timeline/timeline.css'
import { AppShell } from '../components/layout/AppShell'
import { useCohort } from '../hooks/cohortContext'
import { useAsyncData } from '../hooks/useAsyncData'
import { fetchClinicalTimeline } from '../services/patientService'
import { formatDateTime } from '../utils/formatters'

const EVENT_CATEGORIES = [
  'All',
  'Encounter',
  'Diagnosis',
  'Vital',
  'Laboratory Report',
  'Laboratory Result',
  'Prescription',
] as const

const CATEGORY_BADGE: Record<string, string> = {
  Encounter: 'bg-sky-50 text-sky-800 ring-sky-200',
  Diagnosis: 'bg-indigo-50 text-indigo-800 ring-indigo-200',
  Vital: 'bg-rose-50 text-rose-800 ring-rose-200',
  'Laboratory Report': 'bg-teal-50 text-teal-800 ring-teal-200',
  'Laboratory Result': 'bg-cyan-50 text-cyan-800 ring-cyan-200',
  Prescription: 'bg-emerald-50 text-emerald-800 ring-emerald-200',
}

const PAGE_LIMIT = 50

function SelectedMemberSkeleton() {
  return (
    <div
      aria-busy="true"
      aria-label="Loading selected member"
      className="pm-card flex flex-col justify-between gap-3 p-4 lg:flex-row lg:items-center"
    >
      <div className="flex flex-wrap items-center gap-3">
        <div className="pm-tl-skeleton h-4 w-28 rounded" />
        <div className="pm-tl-skeleton h-8 w-56 rounded-lg" />
        <div className="pm-tl-skeleton h-4 w-40 rounded" />
      </div>
      <div className="flex gap-2">
        <div className="pm-tl-skeleton h-7 w-16 rounded-lg" />
        <div className="pm-tl-skeleton h-7 w-20 rounded-lg" />
        <div className="pm-tl-skeleton h-7 w-24 rounded-lg" />
        <div className="pm-tl-skeleton h-7 w-20 rounded-lg" />
      </div>
    </div>
  )
}

function TimelineListSkeleton() {
  return (
    <div
      aria-busy="true"
      aria-label="Loading timeline events"
      className="relative space-y-3 pl-5"
    >
      <span
        aria-hidden="true"
        className="absolute top-2 bottom-2 left-0 w-0.5 bg-slate-200"
      />
      {[0, 1, 2, 3].map((idx) => (
        <div
          key={idx}
          className="relative rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
        >
          <span
            aria-hidden="true"
            className="absolute top-5 -left-[25px] h-3 w-3 rounded-full border-2 border-white bg-slate-300"
          />
          <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-start">
            <div className="space-y-2">
              <div className="flex gap-2">
                <div className="pm-tl-skeleton h-5 w-24 rounded-md" />
                <div className="pm-tl-skeleton h-5 w-16 rounded-md" />
              </div>
              <div className="pm-tl-skeleton h-4 w-52 rounded" />
              <div className="pm-tl-skeleton h-3.5 w-72 max-w-full rounded" />
            </div>
            <div className="flex items-center gap-3">
              <div className="pm-tl-skeleton h-4 w-28 rounded" />
              <div className="pm-tl-skeleton h-7 w-20 rounded-lg" />
            </div>
          </div>
        </div>
      ))}
    </div>
  )
}

export function PatientTimeline() {
  const { patientId } = useParams<{ patientId: string }>()
  const navigate = useNavigate()
  const {
    patients,
    patientsLoading,
    operationalPatients,
    operationalLoading,
    selectedPatientId,
    setSelectedPatientId,
  } = useCohort()
  const selectorPatients = operationalPatients.length > 0 ? operationalPatients : patients
  const selectorLoading =
    operationalPatients.length > 0 ? false : operationalLoading || patientsLoading
  const activeId = patientId || selectedPatientId || selectorPatients[0]?.patient_id || ''

  useEffect(() => {
    if (patientId && patientId !== selectedPatientId) {
      setSelectedPatientId(patientId)
    }
  }, [patientId, selectedPatientId, setSelectedPatientId])

  const [category, setCategory] = useState<string>('All')
  const [fromDate, setFromDate] = useState<string>('')
  const [toDate, setToDate] = useState<string>('')
  const [offsetByPatient, setOffsetByPatient] = useState<{ patientId: string; offset: number }>({
    patientId: activeId,
    offset: 0,
  })
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({})

  const offset = offsetByPatient.patientId === activeId ? offsetByPatient.offset : 0
  const setOffset = (updater: number | ((prev: number) => number)) => {
    setOffsetByPatient((curr) => {
      const base = curr.patientId === activeId ? curr.offset : 0
      const next = typeof updater === 'function' ? updater(base) : updater
      return { patientId: activeId, offset: next }
    })
  }

  const state = useAsyncData(
    async (signal) => {
      if (!activeId) {
        return null
      }
      return fetchClinicalTimeline(
        activeId,
        {
          event_category: category === 'All' ? undefined : category,
          from_date: fromDate ? `${fromDate}T00:00:00` : undefined,
          to_date: toDate ? `${toDate}T23:59:59` : undefined,
          limit: PAGE_LIMIT,
          offset,
        },
        signal,
      )
    },
    [activeId, category, fromDate, toDate, offset],
  )

  const activeData =
    state.data && state.data.patient_id === activeId ? state.data : null

  const toggleExpand = (eventId: string) => {
    setExpandedIds((prev) => ({ ...prev, [eventId]: !prev[eventId] }))
  }

  const events = activeData?.events ?? []
  const pagination = activeData?.pagination

  const showMemberSkeleton = selectorLoading && selectorPatients.length === 0
  const showTimelineSkeleton = (!activeId && selectorLoading) || (state.loading && !activeData)

  return (
    <AppShell
      title="Patient Timeline"
      subtitle="View a chronological history of medical events and health records."
      breadcrumbs={[
        { label: 'Overview', to: '/' },
        { label: 'Patients', to: '/patients' },
        ...(activeId ? [{ label: activeId, to: `/patients/${encodeURIComponent(activeId)}` }] : []),
        { label: 'Timeline' },
      ]}
      hideSystemTelemetry
    >
      <div className="min-w-0 space-y-5">
        <div className="pm-tl-section pm-tl-stagger-1 min-w-0">
          {showMemberSkeleton ? (
            <SelectedMemberSkeleton />
          ) : selectorPatients.length > 0 ? (
            <PatientSelectorBar
              patients={selectorPatients}
              selectedPatientId={activeId}
              onSelectPatient={(id) => {
                setSelectedPatientId(id)
                setExpandedIds({})
                navigate(`/patients/${encodeURIComponent(id)}/timeline`)
              }}
              activeSection="timeline"
              searchable
              cleanPresentation
            />
          ) : null}
        </div>

        {/* Category + Date Range Filters */}
        <section
          aria-label="Timeline filters"
          className="pm-tl-section pm-tl-stagger-2 pm-card min-w-0 space-y-4 p-4 sm:p-5"
        >
          {showMemberSkeleton ? (
            <div className="space-y-4" aria-busy="true" aria-label="Loading timeline filters">
              <div className="flex flex-wrap gap-2">
                {[0, 1, 2, 3, 4, 5, 6].map((idx) => (
                  <div key={idx} className="pm-tl-skeleton h-7 w-24 rounded-lg" />
                ))}
              </div>
              <div className="grid grid-cols-1 gap-3 border-t border-slate-100 pt-3.5 sm:grid-cols-2">
                <div className="pm-tl-skeleton h-12 w-full rounded-lg" />
                <div className="pm-tl-skeleton h-12 w-full rounded-lg" />
              </div>
            </div>
          ) : (
            <>
              <div role="group" aria-label="Event category filters" className="flex flex-wrap gap-1.5">
                {EVENT_CATEGORIES.map((cat) => {
                  const isActive = category === cat
                  return (
                    <button
                      key={cat}
                      type="button"
                      aria-pressed={isActive}
                      onClick={() => {
                        setCategory(cat)
                        setOffset(0)
                      }}
                      className={`pm-tl-pill pm-focus-ring rounded-lg px-3 py-1.5 text-xs font-semibold ${
                        isActive
                          ? 'bg-[#0F766E] text-white shadow-2xs'
                          : 'bg-slate-100 text-slate-700 hover:bg-slate-200 hover:text-slate-900'
                      }`}
                    >
                      {cat}
                    </button>
                  )
                })}
              </div>

              <div className="grid grid-cols-1 gap-3.5 border-t border-slate-100 pt-3.5 sm:grid-cols-2">
                <div>
                  <label
                    htmlFor="timeline-from"
                    className="block text-[11px] font-semibold tracking-wide text-slate-500 uppercase"
                  >
                    From Date
                  </label>
                  <div className="pm-tl-date-wrap mt-1 flex items-center gap-2 rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5">
                    <Calendar
                      className="pm-tl-date-icon h-3.5 w-3.5 shrink-0 text-slate-400"
                      aria-hidden="true"
                    />
                    <input
                      id="timeline-from"
                      type="date"
                      value={fromDate}
                      onChange={(e) => {
                        setFromDate(e.target.value)
                        setOffset(0)
                      }}
                      className="w-full min-w-0 bg-transparent text-xs font-medium text-slate-900 focus:outline-none"
                    />
                  </div>
                </div>

                <div>
                  <label
                    htmlFor="timeline-to"
                    className="block text-[11px] font-semibold tracking-wide text-slate-500 uppercase"
                  >
                    To Date
                  </label>
                  <div className="pm-tl-date-wrap mt-1 flex items-center gap-2 rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5">
                    <Calendar
                      className="pm-tl-date-icon h-3.5 w-3.5 shrink-0 text-slate-400"
                      aria-hidden="true"
                    />
                    <input
                      id="timeline-to"
                      type="date"
                      value={toDate}
                      onChange={(e) => {
                        setToDate(e.target.value)
                        setOffset(0)
                      }}
                      className="w-full min-w-0 bg-transparent text-xs font-medium text-slate-900 focus:outline-none"
                    />
                  </div>
                </div>
              </div>
            </>
          )}
        </section>

        {/* Chronological Event Stream */}
        <section aria-label="Medical timeline events" className="pm-tl-section pm-tl-stagger-3 min-w-0">
          {showTimelineSkeleton ? (
            <TimelineListSkeleton />
          ) : state.error ? (
            <div
              role="alert"
              className="rounded-xl border border-rose-200 bg-rose-50/70 p-6 text-center shadow-xs"
            >
              <div className="pm-tl-empty-icon mx-auto flex h-11 w-11 items-center justify-center rounded-full bg-rose-100 text-rose-700">
                <AlertCircle className="h-5 w-5" aria-hidden="true" />
              </div>
              <p className="mt-3 text-sm font-semibold text-rose-950">
                Timeline information is temporarily unavailable.
              </p>
              <p className="mt-1 text-xs text-rose-800">{state.error.message}</p>
              <button
                type="button"
                onClick={state.refetch}
                className="pm-tl-pill pm-focus-ring mt-4 inline-flex items-center gap-1.5 rounded-lg border border-rose-300 bg-white px-3.5 py-1.5 text-xs font-semibold text-rose-900 shadow-2xs hover:bg-rose-100"
              >
                <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Retry</span>
              </button>
            </div>
          ) : events.length === 0 ? (
            <div className="rounded-xl border border-slate-200 bg-white p-10 text-center shadow-xs">
              <div className="pm-tl-empty-icon mx-auto flex h-11 w-11 items-center justify-center rounded-full bg-slate-100 text-slate-500">
                <CalendarX2 className="h-5 w-5" aria-hidden="true" />
              </div>
              <p className="mt-3 text-sm font-semibold text-[#0B1B34]">
                No timeline events found for the selected filters.
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Try choosing a different category or adjusting the date range.
              </p>
            </div>
          ) : (
            <div className="min-w-0 space-y-4">
              <div
                key={`${activeId}-${category}-${fromDate}-${toDate}-${offset}`}
                className="pm-tl-rail relative space-y-3 pl-5"
              >
                <span
                  aria-hidden="true"
                  className="pm-tl-connector absolute top-2 bottom-2 left-0 w-0.5 bg-slate-200"
                />

                {events.map((ev, idx) => {
                  const expanded = Boolean(expandedIds[ev.event_id])
                  const badgeClass =
                    CATEGORY_BADGE[ev.event_category] ??
                    'bg-slate-100 text-slate-700 ring-slate-200'
                  const isUndated = ev.event_date === null

                  return (
                    <article
                      key={ev.event_id}
                      style={{ animationDelay: `${Math.min(idx, 10) * 28}ms` }}
                      className="pm-tl-event relative min-w-0 rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
                    >
                      <span
                        aria-hidden="true"
                        style={{ animationDelay: `${Math.min(idx, 10) * 28}ms` }}
                        className={`pm-tl-marker absolute top-5 -left-[25px] h-3 w-3 rounded-full border-2 border-white ${
                          isUndated ? 'bg-amber-500' : 'bg-[#0F766E]'
                        }`}
                      />

                      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-start">
                        <div className="min-w-0 flex-1 space-y-1.5">
                          <div className="flex flex-wrap items-center gap-2">
                            <span
                              className={`pm-tl-badge rounded-md px-2 py-0.5 text-[11px] font-semibold ring-1 ${badgeClass}`}
                            >
                              {ev.event_category}
                            </span>
                            {ev.encounter_id === null && (
                              <span className="pm-tl-badge rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                                Standalone Report
                              </span>
                            )}
                            {isUndated && (
                              <span className="pm-tl-badge rounded-md bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-800 ring-1 ring-amber-200">
                                Date unavailable
                              </span>
                            )}
                            <span className="font-mono text-[11px] text-slate-400">
                              {ev.source_record_id}
                            </span>
                          </div>
                          <h3 className="break-words text-sm font-bold text-[#0B1B34]">
                            {ev.title}
                          </h3>
                          {ev.description && (
                            <p className="break-words text-xs leading-relaxed text-slate-600">
                              {ev.description}
                            </p>
                          )}
                        </div>

                        <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 sm:justify-end">
                          <p className="tabular-nums inline-flex items-center gap-1.5 text-xs font-semibold text-slate-700">
                            <Clock className="h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true" />
                            <span>
                              {isUndated
                                ? 'Date unavailable'
                                : formatDateTime(ev.event_date, ev.date_precision)}
                            </span>
                          </p>
                          <button
                            type="button"
                            onClick={() => toggleExpand(ev.event_id)}
                            aria-expanded={expanded}
                            className="pm-tl-pill pm-focus-ring inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:border-slate-300 hover:bg-slate-100"
                          >
                            <span>Details</span>
                            <ChevronDown
                              className={`pm-tl-chevron h-3.5 w-3.5 ${
                                expanded ? 'rotate-180 text-[#0F766E]' : ''
                              }`}
                              aria-hidden="true"
                            />
                          </button>
                        </div>
                      </div>

                      {expanded && (
                        <div className="pm-tl-details mt-4 grid min-w-0 grid-cols-1 gap-4 border-t border-slate-100 pt-4 text-xs lg:grid-cols-2">
                          <div className="min-w-0">
                            <p className="mb-1.5 font-semibold tracking-wide text-slate-600 uppercase">
                              Structured Attributes
                            </p>
                            <pre className="max-h-56 w-full max-w-full overflow-auto rounded-lg bg-slate-900 p-3 font-mono text-[11px] text-slate-100">
                              {JSON.stringify(ev.structured_data, null, 2)}
                            </pre>
                          </div>
                          <div className="min-w-0">
                            <p className="mb-1.5 font-semibold tracking-wide text-slate-600 uppercase">
                              Original Source Traceability ({ev.source_file} row #
                              {ev.source_row_number ?? '—'})
                            </p>
                            <pre className="max-h-56 w-full max-w-full overflow-auto rounded-lg bg-slate-50 p-3 font-mono text-[11px] text-slate-800 ring-1 ring-slate-200">
                              {JSON.stringify(ev.original_values, null, 2)}
                            </pre>
                          </div>
                        </div>
                      )}
                    </article>
                  )
                })}
              </div>

              {pagination && (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 text-xs text-slate-600 shadow-xs">
                  <span className="tabular-nums">
                    Showing {pagination.offset + 1}–{pagination.offset + pagination.returned} of{' '}
                    <strong className="text-slate-900">{pagination.total}</strong> clinical events
                  </span>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      disabled={offset === 0}
                      onClick={() => setOffset((prev) => Math.max(0, prev - PAGE_LIMIT))}
                      className="pm-tl-pill pm-focus-ring inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
                    >
                      <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Prev</span>
                    </button>
                    <button
                      type="button"
                      disabled={pagination.offset + pagination.returned >= pagination.total}
                      onClick={() => setOffset((prev) => prev + PAGE_LIMIT)}
                      className="pm-tl-pill pm-focus-ring inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
                    >
                      <span>Next</span>
                      <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </section>
      </div>
    </AppShell>
  )
}
