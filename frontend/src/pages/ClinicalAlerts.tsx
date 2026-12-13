import { AlertTriangle, Bot, CheckCircle2, Cpu, ShieldAlert } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'

import { EmptyState, ErrorState, LoadingState } from '../components/common/StatusBanner'
import { AppShell } from '../components/layout/AppShell'
import { useAsyncData } from '../hooks/useAsyncData'
import { useCohort } from '../hooks/cohortContext'
import { fetchPatientDetail } from '../services/patientService'

export function ClinicalAlerts() {
  const { patients, patientsLoading, patientsError, selectedPatientId, setSelectedPatientId, refreshCohort } =
    useCohort()
  const [inspectId, setInspectId] = useState<string>(selectedPatientId || 'HP00048')

  const effectiveId = inspectId || selectedPatientId
  const detailState = useAsyncData(
    async (signal) => {
      if (!effectiveId) {
        return null
      }
      return fetchPatientDetail(effectiveId, signal)
    },
    [effectiveId],
  )

  const patientsWithNotices = patients.filter((p) => p.data_quality_warnings_count > 0)

  return (
    <AppShell
      title="Clinical Alerts & Agentic Monitoring"
      subtitle="Strict separation between validated backend data notices and unimplemented AI risk detection"
    >
      <div className="space-y-6">
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-4">
            <div className="flex items-start gap-3">
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-amber-50 text-amber-700 ring-1 ring-amber-200">
                <AlertTriangle className="h-5 w-5" />
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="text-sm font-bold text-slate-900">
                    Actual Validated Notices (Phase 3 Data Quality Rules)
                  </h2>
                  <span className="rounded-full bg-teal-50 px-2.5 py-0.5 text-[11px] font-semibold text-teal-800 ring-1 ring-teal-200">
                    Live Backend Data
                  </span>
                </div>
                <p className="mt-1 text-xs text-slate-500">
                  Validated structural and unit-integrity warnings emitted by the Phase 3 timeline engine. These are data-quality notices, not CKD diagnoses or risk predictions.
                </p>
              </div>
            </div>
          </div>

          {patientsLoading ? (
            <div className="mt-4">
              <LoadingState message="Checking patient_timeline quality notices..." />
            </div>
          ) : patientsError ? (
            <div className="mt-4">
              <ErrorState error={patientsError} onRetry={refreshCohort} />
            </div>
          ) : patientsWithNotices.length === 0 ? (
            <div className="mt-4">
              <EmptyState
                title="No backend data-quality notices"
                description="All cohort records reported zero data_quality_warnings."
              />
            </div>
          ) : (
            <div className="mt-4 grid grid-cols-1 gap-5 lg:grid-cols-2">
              <div className="max-h-80 overflow-y-auto rounded-lg border border-slate-200">
                <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                  <thead className="sticky top-0 bg-slate-50 font-semibold text-slate-600 uppercase">
                    <tr>
                      <th className="px-3 py-2.5">Patient</th>
                      <th className="px-3 py-2.5">Notices</th>
                      <th className="px-3 py-2.5 text-right">Inspect</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {patientsWithNotices.map((p) => (
                      <tr
                        key={p.patient_id}
                        className={effectiveId === p.patient_id ? 'bg-sky-50/70' : 'hover:bg-slate-50'}
                      >
                        <td className="px-3 py-2">
                          <span className="font-mono font-semibold text-sky-700">
                            {p.patient_id}
                          </span>{' '}
                          <span className="text-slate-700">{p.patient_name}</span>
                        </td>
                        <td className="tabular-nums px-3 py-2 font-semibold text-amber-800">
                          {p.data_quality_warnings_count} notice(s)
                        </td>
                        <td className="px-3 py-2 text-right">
                          <button
                            type="button"
                            onClick={() => {
                              setInspectId(p.patient_id)
                              setSelectedPatientId(p.patient_id)
                            }}
                            className="rounded bg-slate-100 px-2.5 py-1 font-semibold text-slate-800 hover:bg-slate-200"
                          >
                            View Notices
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-xs font-bold tracking-wide text-slate-700 uppercase">
                    Notices for {effectiveId || '—'}
                  </h3>
                  {effectiveId && (
                    <Link
                      to={`/patients/${effectiveId}`}
                      className="text-xs font-semibold text-sky-700 hover:underline"
                    >
                      Open Profile
                    </Link>
                  )}
                </div>

                {detailState.loading ? (
                  <p className="mt-3 text-xs text-slate-500">Loading patient notices...</p>
                ) : detailState.error ? (
                  <p className="mt-3 text-xs text-rose-700">{detailState.error.message}</p>
                ) : detailState.data && detailState.data.data_quality_warnings.length > 0 ? (
                  <ul className="mt-3 space-y-2 text-xs">
                    {detailState.data.data_quality_warnings.map((warning) => (
                      <li
                        key={warning}
                        className="flex items-start gap-2 rounded-lg border border-amber-200 bg-white p-2.5 text-slate-800"
                      >
                        <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                        <span>{warning}</span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="mt-3 text-xs text-slate-500">
                    Zero data-quality warnings recorded for {effectiveId}.
                  </p>
                )}
              </div>
            </div>
          )}
        </section>

        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <section className="rounded-xl border border-dashed border-sky-300 bg-white p-6 shadow-xs">
            <div className="flex items-start gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-sky-50 text-sky-700 ring-1 ring-sky-200">
                <Bot className="h-5 w-5" />
              </div>
              <div>
                <span className="inline-flex rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-bold tracking-wide text-slate-700 uppercase">
                  Future AI Functionality • Not Yet Implemented
                </span>
                <h2 className="mt-2 text-base font-bold text-slate-900">
                  Agentic CKD Deterioration Detection
                </h2>
                <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
                  Longitudinal eGFR decline trajectory analysis, persistent albuminuria confirmation,
                  and clinical reasoning agents are scheduled for upcoming backend/ML stages. Zero
                  synthetic risk scores or placeholder patient alerts are generated here.
                </p>
                <div className="mt-4 rounded-lg bg-slate-50 p-3 text-xs text-slate-500">
                  Current active alerts emitted by Agentic AI engine: <strong className="text-slate-800">0 (Disabled in Stage 1)</strong>
                </div>
              </div>
            </div>
          </section>

          <section className="rounded-xl border border-dashed border-slate-300 bg-white p-6 shadow-xs">
            <div className="flex items-start gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-700 ring-1 ring-slate-200">
                <Cpu className="h-5 w-5" />
              </div>
              <div>
                <span className="inline-flex rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-bold tracking-wide text-slate-700 uppercase">
                  Unimplemented Feature • Streaming Pipeline Pending
                </span>
                <h2 className="mt-2 text-base font-bold text-slate-900">
                  Real-Time Threshold &amp; Lab Anomaly Rules
                </h2>
                <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
                  Automated streaming evaluation of incoming Kafka lab events via Spark Structured
                  Streaming and Airflow scheduling is not yet enabled.
                </p>
                <div className="mt-4 flex items-center gap-2 rounded-lg bg-slate-50 p-3 text-xs text-slate-500">
                  <ShieldAlert className="h-4 w-4 text-slate-400" />
                  <span>No unvalidated clinical thresholds are evaluated client-side.</span>
                </div>
              </div>
            </div>
          </section>
        </div>
      </div>
    </AppShell>
  )
}
