import {
  Activity,
  AlertCircle,
  Clock,
  FileWarning,
  FlaskConical,
  Users,
} from 'lucide-react'
import { useMemo } from 'react'
import { Link } from 'react-router-dom'

import { MetricCard } from '../components/common/MetricCard'
import { EmptyState, ErrorState, LoadingState } from '../components/common/StatusBanner'
import { AppShell } from '../components/layout/AppShell'
import { useAsyncData } from '../hooks/useAsyncData'
import { useCohort } from '../hooks/cohortContext'
import {
  fetchClinicalTimeline,
  fetchKidneyObservations,
} from '../services/patientService'
import { formatDateOnly, formatDateTime } from '../utils/formatters'

export function Overview() {
  const {
    patients,
    patientsLoading,
    patientsError,
    selectedPatientId,
    setSelectedPatientId,
    refreshCohort,
  } = useCohort()

  const detailState = useAsyncData(
    async (signal) => {
      if (!selectedPatientId) {
        return null
      }
      const [timeline, kidney] = await Promise.all([
        fetchClinicalTimeline(selectedPatientId, { limit: 1000 }, signal),
        fetchKidneyObservations(selectedPatientId, { limit: 2000 }, signal),
      ])
      return { timeline, kidney }
    },
    [selectedPatientId],
  )

  const cohortStats = useMemo(() => {
    const totalPatients = patients.length
    const patientsWithQualityNotices = patients.filter(
      (p) => p.data_quality_warnings_count > 0,
    ).length
    const undatedPatients = patients.filter((p) => p.undated_event_count > 0).length
    const totalClinicalEvents = patients.reduce(
      (sum, p) => sum + p.clinical_event_count,
      0,
    )
    const missingDatesCount = patients.reduce(
      (sum, p) => sum + p.undated_event_count,
      0,
    )
    const unlinkedInsuranceCount = patients.filter(
      (p) => p.insurance_member_id === null,
    ).length
    return {
      totalPatients,
      patientsWithQualityNotices,
      undatedPatients,
      totalClinicalEvents,
      missingDatesCount,
      unlinkedInsuranceCount,
    }
  }, [patients])

  const recentClinicalEvents = useMemo(() => {
    if (!detailState.data) {
      return []
    }
    return [...detailState.data.timeline.events]
      .filter((ev) => ev.event_date !== null)
      .reverse()
      .slice(0, 8)
  }, [detailState.data])

  const recentLabObservations = useMemo(() => {
    if (!detailState.data) {
      return []
    }
    return [...detailState.data.kidney.observations].reverse().slice(0, 8)
  }, [detailState.data])

  return (
    <AppShell
      title="Clinical Cohort Overview"
      subtitle="Read-only clinical telemetry hydrated live from Apache Iceberg & MinIO"
    >
      {patientsLoading ? (
        <LoadingState message="Loading 20-patient clinical summary from lakehouse.predictmed..." />
      ) : patientsError ? (
        <ErrorState error={patientsError} onRetry={refreshCohort} />
      ) : (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCard
              label="Total Cohort Patients"
              value={cohortStats.totalPatients}
              subtitle={`${cohortStats.totalClinicalEvents.toLocaleString()} cumulative clinical events across Iceberg patient_timeline`}
              icon={Users}
              accent="blue"
            />
            <MetricCard
              label="Patients Requiring Review"
              value={cohortStats.patientsWithQualityNotices}
              subtitle="Count of patients with Phase 3 validated data_quality_warnings (> 0). No ML risk inference applied."
              icon={AlertCircle}
              accent="amber"
            />
            <MetricCard
              label={`Kidney Obs (${selectedPatientId || 'Selected'})`}
              value={
                detailState.data
                  ? detailState.data.kidney.summary.total_observations
                  : '...'
              }
              subtitle={
                detailState.data
                  ? `${detailState.data.kidney.summary.distinct_test_codes.length} distinct test codes • ${detailState.data.kidney.summary.qualitative_count} qualitative`
                  : 'Fetching patient kidney observations...'
              }
              icon={Activity}
              accent="teal"
            />
            <MetricCard
              label="Missing Follow-Up / Dates"
              value={`${cohortStats.missingDatesCount} undated / ${cohortStats.unlinkedInsuranceCount} unlinked`}
              subtitle="Undated clinical records & patients lacking insurance linkage. Missing diagnoses/Rx are shown on Patient Profile."
              icon={FileWarning}
              accent="slate"
            />
          </div>

          <div className="rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-xs">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <p className="text-xs font-semibold tracking-wide text-slate-500 uppercase">
                  Focused Patient Telemetry Stream
                </p>
                <p className="text-xs text-slate-500">
                  Switch active patient to inspect live recent clinical events and kidney labs
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <select
                  aria-label="Focused patient on overview"
                  value={selectedPatientId}
                  onChange={(e) => setSelectedPatientId(e.target.value)}
                  className="rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5 text-sm font-medium text-slate-900 focus:border-sky-600 focus:outline-none"
                >
                  {patients.map((p) => (
                    <option key={p.patient_id} value={p.patient_id}>
                      {p.patient_id} — {p.patient_name}
                    </option>
                  ))}
                </select>
                {selectedPatientId && (
                  <Link
                    to={`/patients/${selectedPatientId}/timeline`}
                    className="rounded-lg bg-sky-700 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-sky-800"
                  >
                    Open Full Timeline
                  </Link>
                )}
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
            <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
              <div className="mb-4 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Clock className="h-4 w-4 text-sky-600" />
                  <h2 className="text-sm font-bold text-slate-900">
                    Recent Clinical Events ({selectedPatientId})
                  </h2>
                </div>
                {selectedPatientId && (
                  <Link
                    to={`/patients/${selectedPatientId}/timeline`}
                    className="text-xs font-semibold text-sky-700 hover:underline"
                  >
                    View all
                  </Link>
                )}
              </div>

              {detailState.loading ? (
                <LoadingState message="Scanning clinical_events partition files..." />
              ) : detailState.error ? (
                <ErrorState error={detailState.error} onRetry={detailState.refetch} />
              ) : recentClinicalEvents.length === 0 ? (
                <EmptyState
                  title="No dated clinical events"
                  description="This patient has no dated records in clinical_events."
                />
              ) : (
                <div className="divide-y divide-slate-100">
                  {recentClinicalEvents.map((ev) => (
                    <div key={ev.event_id} className="flex items-start justify-between gap-3 py-3">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="rounded bg-sky-50 px-2 py-0.5 text-[11px] font-semibold text-sky-800 ring-1 ring-sky-200">
                            {ev.event_category}
                          </span>
                          <span className="truncate text-sm font-medium text-slate-900">
                            {ev.title}
                          </span>
                        </div>
                        <p className="mt-1 truncate text-xs text-slate-500">
                          {ev.description || `${ev.source_table} • ${ev.source_record_id}`}
                        </p>
                      </div>
                      <span className="tabular-nums shrink-0 text-xs font-medium text-slate-500">
                        {formatDateTime(ev.event_date, ev.date_precision)}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
              <div className="mb-4 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <FlaskConical className="h-4 w-4 text-teal-600" />
                  <h2 className="text-sm font-bold text-slate-900">
                    Recent Laboratory Activity ({selectedPatientId})
                  </h2>
                </div>
                {selectedPatientId && (
                  <Link
                    to={`/patients/${selectedPatientId}/kidney`}
                    className="text-xs font-semibold text-teal-700 hover:underline"
                  >
                    Kidney charts
                  </Link>
                )}
              </div>

              {detailState.loading ? (
                <LoadingState message="Loading recent kidney_observations..." />
              ) : detailState.error ? (
                <ErrorState error={detailState.error} onRetry={detailState.refetch} />
              ) : recentLabObservations.length === 0 ? (
                <EmptyState
                  title="No laboratory observations"
                  description="No kidney observation rows recorded for this patient."
                />
              ) : (
                <div className="divide-y divide-slate-100">
                  {recentLabObservations.map((obs) => (
                    <div
                      key={obs.result_id}
                      className="flex items-center justify-between gap-3 py-2.5"
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="rounded bg-teal-50 px-2 py-0.5 font-mono text-[11px] font-semibold text-teal-800 ring-1 ring-teal-200">
                            {obs.test_code}
                          </span>
                          <span className="truncate text-sm font-medium text-slate-900">
                            {obs.test_name}
                          </span>
                        </div>
                        <p className="mt-0.5 text-xs text-slate-500">
                          {formatDateTime(obs.observed_at_raw ?? obs.observed_at)} • Ref:{' '}
                          {obs.reference_range ?? 'Not provided'}
                        </p>
                      </div>
                      <div className="text-right">
                        <p className="tabular-nums text-sm font-bold text-slate-900">
                          {obs.result_value !== null
                            ? `${obs.result_value}${obs.unit ? ` ${obs.unit}` : ''}`
                            : (obs.result_text ?? 'Null')}
                        </p>
                        <p className="text-[11px] text-slate-500">
                          {obs.result_flag ?? 'No flag'}
                        </p>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>

          <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-4">
              <div>
                <h2 className="text-sm font-bold text-slate-900">
                  Patient Overview Table ({patients.length} Cohort Records)
                </h2>
                <p className="text-xs text-slate-500">
                  Direct clinical vs. insurance record counts; click any patient to inspect full history
                </p>
              </div>
              <Link
                to="/patients"
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                Open Searchable Directory
              </Link>
            </div>
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                <thead className="bg-slate-50 font-semibold tracking-wide text-slate-600 uppercase">
                  <tr>
                    <th className="px-4 py-3">Patient</th>
                    <th className="px-4 py-3">Gender / DOB</th>
                    <th className="px-4 py-3">Clinical Events</th>
                    <th className="px-4 py-3">Latest Event</th>
                    <th className="px-4 py-3">Quality Notices</th>
                    <th className="px-4 py-3">Insurance</th>
                    <th className="px-4 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {patients.map((patient) => (
                    <tr key={patient.patient_id} className="hover:bg-slate-50/80">
                      <td className="px-4 py-3">
                        <Link
                          to={`/patients/${patient.patient_id}`}
                          onClick={() => setSelectedPatientId(patient.patient_id)}
                          className="font-semibold text-sky-700 hover:underline"
                        >
                          {patient.patient_id}
                        </Link>
                        <p className="text-slate-700">{patient.patient_name}</p>
                      </td>
                      <td className="px-4 py-3 text-slate-600">
                        {patient.gender} • {patient.date_of_birth}
                      </td>
                      <td className="tabular-nums px-4 py-3 font-medium text-slate-900">
                        {patient.clinical_event_count}
                      </td>
                      <td className="tabular-nums px-4 py-3 text-slate-600">
                        {formatDateOnly(patient.last_event_date)}
                      </td>
                      <td className="px-4 py-3">
                        {patient.data_quality_warnings_count > 0 ? (
                          <span className="tabular-nums inline-flex rounded-full bg-amber-50 px-2.5 py-0.5 font-semibold text-amber-800 ring-1 ring-amber-200">
                            {patient.data_quality_warnings_count} notice(s)
                          </span>
                        ) : (
                          <span className="text-slate-400">None</span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        {patient.insurance_member_id ? (
                          <span className="inline-flex rounded-full bg-teal-50 px-2.5 py-0.5 font-medium text-teal-800 ring-1 ring-teal-200">
                            {patient.insurance_member_id}
                          </span>
                        ) : (
                          <span className="inline-flex rounded-full bg-slate-100 px-2.5 py-0.5 font-medium text-slate-600">
                            Unlinked
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex gap-2">
                          <Link
                            to={`/patients/${patient.patient_id}`}
                            onClick={() => setSelectedPatientId(patient.patient_id)}
                            className="font-semibold text-sky-700 hover:underline"
                          >
                            Profile
                          </Link>
                          <Link
                            to={`/patients/${patient.patient_id}/timeline`}
                            onClick={() => setSelectedPatientId(patient.patient_id)}
                            className="font-semibold text-teal-700 hover:underline"
                          >
                            Timeline
                          </Link>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}
    </AppShell>
  )
}
