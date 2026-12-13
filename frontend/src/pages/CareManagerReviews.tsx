import { ClipboardCheck, Info, Lock } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'

import { EmptyState, ErrorState, LoadingState } from '../components/common/StatusBanner'
import { AppShell } from '../components/layout/AppShell'
import { useCohort } from '../hooks/cohortContext'

export function CareManagerReviews() {
  const { patients, patientsLoading, patientsError, selectedPatientId, setSelectedPatientId, refreshCohort } =
    useCohort()
  const [inspectPatientId, setInspectPatientId] = useState<string>(selectedPatientId)
  const effectiveId = inspectPatientId || selectedPatientId || patients[0]?.patient_id || ''
  const selectedPatient = patients.find((p) => p.patient_id === effectiveId)

  return (
    <AppShell
      title="Care Manager Reviews"
      subtitle="Structured care-coordination interface (workflow persistence not yet implemented)"
    >
      <div className="space-y-6">
        <div className="flex items-start gap-3 rounded-xl border border-sky-200 bg-sky-50/70 px-4 py-3 text-xs text-sky-950">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-700" />
          <div>
            <strong>Interface Structure Only:</strong> Care manager assignments, clinical review
            notes, and audit history require write-enabled backend persistence scheduled for a
            future stage. Zero completed reviews or manager assignments are fabricated below.
          </div>
        </div>

        {patientsLoading ? (
          <LoadingState message="Loading cohort list..." />
        ) : patientsError ? (
          <ErrorState error={patientsError} onRetry={refreshCohort} />
        ) : (
          <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
            <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs xl:col-span-2">
              <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
                <div className="flex items-center gap-2">
                  <ClipboardCheck className="h-4 w-4 text-sky-600" />
                  <h2 className="text-sm font-bold text-slate-900">
                    Cohort Review Queue ({patients.length} Patients)
                  </h2>
                </div>
                <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold text-slate-700">
                  Workflow Backend Pending
                </span>
              </div>
              <div className="max-h-[460px] overflow-auto">
                <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                  <thead className="sticky top-0 bg-slate-50 font-semibold text-slate-600 uppercase">
                    <tr>
                      <th className="px-4 py-3">Patient</th>
                      <th className="px-4 py-3">Patient Review Status</th>
                      <th className="px-4 py-3">Assigned Care Manager</th>
                      <th className="px-4 py-3">Quality Notices</th>
                      <th className="px-4 py-3 text-right">Select</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {patients.map((p) => (
                      <tr
                        key={p.patient_id}
                        className={effectiveId === p.patient_id ? 'bg-sky-50/70' : 'hover:bg-slate-50'}
                      >
                        <td className="px-4 py-2.5">
                          <Link
                            to={`/patients/${p.patient_id}`}
                            className="font-mono font-semibold text-sky-700 hover:underline"
                          >
                            {p.patient_id}
                          </Link>
                          <p className="text-slate-700">{p.patient_name}</p>
                        </td>
                        <td className="px-4 py-2.5">
                          <span className="rounded-full bg-slate-100 px-2.5 py-0.5 font-medium text-slate-600">
                            Not Implemented
                          </span>
                        </td>
                        <td className="px-4 py-2.5 text-slate-400">Unassigned</td>
                        <td className="tabular-nums px-4 py-2.5 text-slate-600">
                          {p.data_quality_warnings_count}
                        </td>
                        <td className="px-4 py-2.5 text-right">
                          <button
                            type="button"
                            onClick={() => {
                              setInspectPatientId(p.patient_id)
                              setSelectedPatientId(p.patient_id)
                            }}
                            className="rounded bg-slate-100 px-2.5 py-1 font-semibold text-slate-800 hover:bg-slate-200"
                          >
                            Inspect
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <div className="space-y-5">
              <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
                <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                  <h3 className="text-sm font-bold text-slate-900">
                    Review Workspace ({selectedPatient?.patient_id ?? '—'})
                  </h3>
                  <Lock className="h-4 w-4 text-slate-400" />
                </div>

                <dl className="mt-4 space-y-3 text-xs">
                  <div>
                    <dt className="font-semibold text-slate-500">Patient Review Status</dt>
                    <dd className="mt-1 font-medium text-slate-800">
                      Awaiting workflow API integration (no status saved)
                    </dd>
                  </div>
                  <div>
                    <dt className="font-semibold text-slate-500">Assigned Care Manager</dt>
                    <dd className="mt-1 text-slate-500">Unassigned</dd>
                  </div>
                  <div>
                    <dt className="font-semibold text-slate-500">Review Notes</dt>
                    <dd className="mt-1">
                      <textarea
                        readOnly
                        rows={3}
                        value=""
                        placeholder="Review note submission disabled in Read-Only Stage 1..."
                        className="w-full cursor-not-allowed rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs text-slate-500"
                      />
                    </dd>
                  </div>
                </dl>
              </section>

              <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
                <h3 className="mb-3 text-sm font-bold text-slate-900">Review History</h3>
                <EmptyState
                  title="No Review History Available"
                  description="Completed care-manager sign-offs will appear here once review persistence is implemented."
                />
              </section>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  )
}
