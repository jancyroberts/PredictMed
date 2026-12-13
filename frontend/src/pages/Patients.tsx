import { ChevronLeft, ChevronRight, Search } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { EmptyState, ErrorState, LoadingState } from '../components/common/StatusBanner'
import { AppShell } from '../components/layout/AppShell'
import { useAsyncData } from '../hooks/useAsyncData'
import { useCohort } from '../hooks/cohortContext'
import { fetchPatients } from '../services/patientService'
import { formatDateOnly } from '../utils/formatters'

const PAGE_SIZE = 10

export function Patients() {
  const { setSelectedPatientId } = useCohort()
  const [searchInput, setSearchInput] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [insuranceFilter, setInsuranceFilter] = useState<'all' | 'linked' | 'unlinked'>('all')
  const [offset, setOffset] = useState(0)

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(searchInput.trim())
      setOffset(0)
    }, 200)
    return () => window.clearTimeout(timer)
  }, [searchInput])

  const state = useAsyncData(
    (signal) =>
      fetchPatients(
        {
          search: debouncedSearch || undefined,
          has_insurance:
            insuranceFilter === 'all' ? undefined : insuranceFilter === 'linked',
          limit: PAGE_SIZE,
          offset,
        },
        signal,
      ),
    [debouncedSearch, insuranceFilter, offset],
  )

  const patients = state.data?.patients ?? []
  const pagination = state.data?.pagination

  return (
    <AppShell
      title="Patient Directory"
      subtitle="Live cohort search & pagination backed by GET /patients"
    >
      <div className="space-y-5">
        <div className="flex flex-col justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs sm:flex-row sm:items-center">
          <div className="relative flex-1 sm:max-w-md">
            <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="search"
              aria-label="Search patients by ID or name"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search by patient ID (e.g. HP00037) or patient name..."
              className="w-full rounded-lg border border-slate-300 bg-slate-50 py-2 pr-3 pl-9 text-sm text-slate-900 focus:border-sky-600 focus:bg-white focus:ring-2 focus:ring-sky-600/20 focus:outline-none"
            />
          </div>

          <div className="flex items-center gap-2">
            <label htmlFor="insurance-filter" className="text-xs font-semibold text-slate-600">
              Insurance Linkage:
            </label>
            <select
              id="insurance-filter"
              value={insuranceFilter}
              onChange={(e) => {
                setInsuranceFilter(e.target.value as 'all' | 'linked' | 'unlinked')
                setOffset(0)
              }}
              className="rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-800 focus:border-sky-600 focus:outline-none"
            >
              <option value="all">All Cohort Patients</option>
              <option value="linked">Linked Insurance Only</option>
              <option value="unlinked">Unlinked Insurance Only</option>
            </select>
          </div>
        </div>

        {state.loading ? (
          <LoadingState message="Querying Iceberg patient_timeline..." />
        ) : state.error ? (
          <ErrorState error={state.error} onRetry={state.refetch} />
        ) : patients.length === 0 ? (
          <EmptyState
            title="No matching patients found"
            description="Adjust the search query or insurance filter to view patient records."
          />
        ) : (
          <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                <thead className="bg-slate-50 font-semibold tracking-wide text-slate-600 uppercase">
                  <tr>
                    <th className="px-4 py-3">Patient ID</th>
                    <th className="px-4 py-3">Name</th>
                    <th className="px-4 py-3">Gender / DOB</th>
                    <th className="px-4 py-3">Phone</th>
                    <th className="px-4 py-3">Clinical</th>
                    <th className="px-4 py-3">Latest Event</th>
                    <th className="px-4 py-3">Quality Notices</th>
                    <th className="px-4 py-3">Insurance</th>
                    <th className="px-4 py-3 text-right">Navigation</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {patients.map((patient) => (
                    <tr key={patient.patient_id} className="hover:bg-slate-50/80">
                      <td className="px-4 py-3.5 font-mono font-semibold text-sky-700">
                        <Link
                          to={`/patients/${patient.patient_id}`}
                          onClick={() => setSelectedPatientId(patient.patient_id)}
                          className="hover:underline"
                        >
                          {patient.patient_id}
                        </Link>
                      </td>
                      <td className="px-4 py-3.5 font-medium text-slate-900">
                        {patient.patient_name}
                      </td>
                      <td className="px-4 py-3.5 text-slate-600">
                        {patient.gender} • {patient.date_of_birth}
                      </td>
                      <td className="tabular-nums px-4 py-3.5 font-mono text-slate-600">
                        {patient.phone_number}
                      </td>
                      <td className="tabular-nums px-4 py-3.5 font-semibold text-slate-900">
                        {patient.clinical_event_count}
                      </td>
                      <td className="tabular-nums px-4 py-3.5 text-slate-600">
                        {formatDateOnly(patient.last_event_date)}
                      </td>
                      <td className="px-4 py-3.5">
                        {patient.data_quality_warnings_count > 0 ? (
                          <span className="tabular-nums rounded-full bg-amber-50 px-2.5 py-0.5 font-semibold text-amber-800 ring-1 ring-amber-200">
                            {patient.data_quality_warnings_count}
                          </span>
                        ) : (
                          <span className="text-slate-400">0</span>
                        )}
                      </td>
                      <td className="px-4 py-3.5">
                        {patient.insurance_member_id ? (
                          <span className="rounded-full bg-teal-50 px-2.5 py-0.5 font-medium text-teal-800 ring-1 ring-teal-200">
                            Linked ({patient.insurance_event_count})
                          </span>
                        ) : (
                          <span className="rounded-full bg-slate-100 px-2.5 py-0.5 font-medium text-slate-600">
                            Unlinked
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3.5 text-right">
                        <div className="inline-flex flex-wrap justify-end gap-2">
                          <Link
                            to={`/patients/${patient.patient_id}`}
                            onClick={() => setSelectedPatientId(patient.patient_id)}
                            className="rounded bg-slate-100 px-2 py-1 font-semibold text-slate-800 hover:bg-slate-200"
                          >
                            Profile
                          </Link>
                          <Link
                            to={`/patients/${patient.patient_id}/timeline`}
                            onClick={() => setSelectedPatientId(patient.patient_id)}
                            className="rounded bg-sky-50 px-2 py-1 font-semibold text-sky-800 hover:bg-sky-100"
                          >
                            Timeline
                          </Link>
                          <Link
                            to={`/patients/${patient.patient_id}/kidney`}
                            onClick={() => setSelectedPatientId(patient.patient_id)}
                            className="rounded bg-teal-50 px-2 py-1 font-semibold text-teal-800 hover:bg-teal-100"
                          >
                            Kidney
                          </Link>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {pagination && (
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 bg-slate-50/70 px-4 py-3 text-xs text-slate-600">
                <span className="tabular-nums">
                  Showing {pagination.offset + 1}–{pagination.offset + pagination.returned} of{' '}
                  <strong className="text-slate-900">{pagination.total}</strong> patients
                </span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={offset === 0}
                    onClick={() => setOffset((prev) => Math.max(0, prev - PAGE_SIZE))}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-semibold text-slate-700 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <ChevronLeft className="h-3.5 w-3.5" />
                    Prev
                  </button>
                  <button
                    type="button"
                    disabled={pagination.offset + pagination.returned >= pagination.total}
                    onClick={() => setOffset((prev) => prev + PAGE_SIZE)}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-semibold text-slate-700 disabled:cursor-not-allowed disabled:opacity-40"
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
