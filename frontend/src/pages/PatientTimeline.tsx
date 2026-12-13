import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Clock,
  ShieldCheck,
} from 'lucide-react'
import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'

import { PatientSelectorBar } from '../components/common/PatientSelectorBar'
import { EmptyState, ErrorState, LoadingState } from '../components/common/StatusBanner'
import { AppShell } from '../components/layout/AppShell'
import { useAsyncData } from '../hooks/useAsyncData'
import { useCohort } from '../hooks/cohortContext'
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

export function PatientTimeline() {
  const { patientId } = useParams<{ patientId: string }>()
  const navigate = useNavigate()
  const { patients, selectedPatientId, setSelectedPatientId } = useCohort()
  const activeId = patientId || selectedPatientId

  const [category, setCategory] = useState<string>('All')
  const [fromDate, setFromDate] = useState<string>('')
  const [toDate, setToDate] = useState<string>('')
  const [standaloneOnly, setStandaloneOnly] = useState<boolean>(false)
  const [includeUndated, setIncludeUndated] = useState<boolean>(true)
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
          standalone_only: standaloneOnly || undefined,
          from_date: fromDate ? `${fromDate}T00:00:00` : undefined,
          to_date: toDate ? `${toDate}T23:59:59` : undefined,
          include_undated: includeUndated,
          limit: PAGE_LIMIT,
          offset,
        },
        signal,
      )
    },
    [activeId, category, standaloneOnly, fromDate, toDate, includeUndated, offset],
  )

  const toggleExpand = (eventId: string) => {
    setExpandedIds((prev) => ({ ...prev, [eventId]: !prev[eventId] }))
  }

  const events = state.data?.events ?? []
  const pagination = state.data?.pagination

  return (
    <AppShell
      title="Longitudinal Clinical Timeline"
      subtitle="Chronological medical events strictly separated from insurance records"
    >
      <div className="space-y-5">
        {patients.length > 0 && (
          <PatientSelectorBar
            patients={patients}
            selectedPatientId={activeId}
            onSelectPatient={(id) => {
              setSelectedPatientId(id)
              setExpandedIds({})
              navigate(`/patients/${id}/timeline`)
            }}
            activeSection="timeline"
          />
        )}

        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-teal-200 bg-teal-50/70 px-4 py-2.5 text-xs text-teal-900">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-teal-700" />
            <span>
              <strong>Clinical Domain Only:</strong> Reading exclusively from{' '}
              <code>GET /patients/{'{patient_id}'}/timeline/clinical</code>. Insurance claims and
              policies are isolated on the Insurance screen.
            </span>
          </div>
        </div>

        <div className="space-y-4 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
          <div className="flex flex-wrap gap-1.5">
            {EVENT_CATEGORIES.map((cat) => (
              <button
                key={cat}
                type="button"
                onClick={() => {
                  setCategory(cat)
                  setOffset(0)
                }}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                  category === cat
                    ? 'bg-sky-700 text-white shadow-2xs'
                    : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
                }`}
              >
                {cat}
              </button>
            ))}
          </div>

          <div className="grid grid-cols-1 gap-3 border-t border-slate-100 pt-3 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <label htmlFor="timeline-from" className="block text-[11px] font-semibold text-slate-500 uppercase">
                From Date
              </label>
              <input
                id="timeline-from"
                type="date"
                value={fromDate}
                onChange={(e) => {
                  setFromDate(e.target.value)
                  setOffset(0)
                }}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5 text-xs text-slate-900 focus:border-sky-600 focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="timeline-to" className="block text-[11px] font-semibold text-slate-500 uppercase">
                To Date
              </label>
              <input
                id="timeline-to"
                type="date"
                value={toDate}
                onChange={(e) => {
                  setToDate(e.target.value)
                  setOffset(0)
                }}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5 text-xs text-slate-900 focus:border-sky-600 focus:outline-none"
              />
            </div>

            <label className="flex items-center gap-2 pt-4 text-xs font-medium text-slate-700">
              <input
                type="checkbox"
                checked={standaloneOnly}
                onChange={(e) => {
                  setStandaloneOnly(e.target.checked)
                  setOffset(0)
                }}
                className="h-4 w-4 rounded border-slate-300 text-sky-600"
              />
              Standalone lab reports only (null encounter_id)
            </label>

            <label className="flex items-center gap-2 pt-4 text-xs font-medium text-slate-700">
              <input
                type="checkbox"
                checked={includeUndated}
                onChange={(e) => {
                  setIncludeUndated(e.target.checked)
                  setOffset(0)
                }}
                className="h-4 w-4 rounded border-slate-300 text-sky-600"
              />
              Include undated records cleanly
            </label>
          </div>
        </div>

        {!activeId ? (
          <LoadingState message="Resolving patient selection..." />
        ) : state.loading ? (
          <LoadingState message={`Loading chronological timeline for ${activeId}...`} />
        ) : state.error ? (
          <ErrorState error={state.error} onRetry={state.refetch} />
        ) : events.length === 0 ? (
          <EmptyState
            title="No clinical events match current filters"
            description={`No events found in clinical_events for ${activeId} with the selected filters.`}
          />
        ) : (
          <div className="space-y-4">
            <div className="relative space-y-3 border-l-2 border-slate-200 pl-5">
              {events.map((ev) => {
                const expanded = Boolean(expandedIds[ev.event_id])
                const badgeClass =
                  CATEGORY_BADGE[ev.event_category] ??
                  'bg-slate-100 text-slate-700 ring-slate-200'
                const isUndated = ev.event_date === null

                return (
                  <article
                    key={ev.event_id}
                    className="relative rounded-xl border border-slate-200 bg-white p-4 shadow-xs transition hover:border-slate-300"
                  >
                    <span
                      className={`absolute top-5 -left-[27px] h-3 w-3 rounded-full border-2 border-white ${
                        isUndated ? 'bg-amber-500' : 'bg-sky-600'
                      }`}
                    />
                    <div className="flex flex-col justify-between gap-2 sm:flex-row sm:items-start">
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span
                            className={`rounded-md px-2 py-0.5 text-[11px] font-semibold ring-1 ${badgeClass}`}
                          >
                            {ev.event_category}
                          </span>
                          {ev.encounter_id === null && (
                            <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                              Standalone (encounter_id: null)
                            </span>
                          )}
                          {isUndated && (
                            <span className="rounded-md bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-800 ring-1 ring-amber-200">
                              Missing Date
                            </span>
                          )}
                          <span className="font-mono text-[11px] text-slate-400">
                            {ev.source_record_id}
                          </span>
                        </div>
                        <h3 className="text-sm font-bold text-slate-900">{ev.title}</h3>
                        {ev.description && (
                          <p className="text-xs text-slate-600">{ev.description}</p>
                        )}
                      </div>

                      <div className="flex shrink-0 items-center gap-3">
                        <div className="text-right">
                          <p className="tabular-nums flex items-center gap-1 text-xs font-semibold text-slate-700">
                            <Clock className="h-3.5 w-3.5 text-slate-400" />
                            {formatDateTime(ev.event_date, ev.date_precision)}
                          </p>
                          <p className="font-mono text-[11px] text-slate-400">
                            Raw: {ev.event_date_raw ?? 'null'}
                          </p>
                        </div>
                        <button
                          type="button"
                          onClick={() => toggleExpand(ev.event_id)}
                          aria-expanded={expanded}
                          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                        >
                          Details
                          {expanded ? (
                            <ChevronUp className="h-3.5 w-3.5" />
                          ) : (
                            <ChevronDown className="h-3.5 w-3.5" />
                          )}
                        </button>
                      </div>
                    </div>

                    {expanded && (
                      <div className="mt-4 grid grid-cols-1 gap-4 border-t border-slate-100 pt-4 text-xs lg:grid-cols-2">
                        <div>
                          <p className="mb-1.5 font-semibold text-slate-600 uppercase">
                            Structured Attributes
                          </p>
                          <pre className="max-h-56 overflow-auto rounded-lg bg-slate-900 p-3 font-mono text-[11px] text-slate-100">
                            {JSON.stringify(ev.structured_data, null, 2)}
                          </pre>
                        </div>
                        <div>
                          <p className="mb-1.5 font-semibold text-slate-600 uppercase">
                            Original Source Traceability ({ev.source_file} row #{ev.source_row_number ?? '—'})
                          </p>
                          <pre className="max-h-56 overflow-auto rounded-lg bg-slate-50 p-3 font-mono text-[11px] text-slate-800 ring-1 ring-slate-200">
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
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-semibold text-slate-700 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <ChevronLeft className="h-3.5 w-3.5" />
                    Prev
                  </button>
                  <button
                    type="button"
                    disabled={pagination.offset + pagination.returned >= pagination.total}
                    onClick={() => setOffset((prev) => prev + PAGE_LIMIT)}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-semibold text-slate-700 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    Next
                    <ChevronRight className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </AppShell>
  )
}
