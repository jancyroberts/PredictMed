import {
  Activity,
  AlertTriangle,
  FileCheck2,
  FlaskConical,
  HeartPulse,
  Pill,
  Stethoscope,
} from 'lucide-react'
import { useEffect, useMemo } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'

import { PatientSelectorBar } from '../components/common/PatientSelectorBar'
import { EmptyState, ErrorState, LoadingState } from '../components/common/StatusBanner'
import { AppShell } from '../components/layout/AppShell'
import { useAsyncData } from '../hooks/useAsyncData'
import { useCohort } from '../hooks/cohortContext'
import {
  fetchClinicalTimeline,
  fetchInsurance,
  fetchKidneyObservations,
  fetchPatientDetail,
} from '../services/patientService'
import { formatDateOnly, formatDateTime } from '../utils/formatters'

export function PatientDetails() {
  const { patientId } = useParams<{ patientId: string }>()
  const navigate = useNavigate()
  const { patients, selectedPatientId, setSelectedPatientId } = useCohort()
  const activeId = patientId || selectedPatientId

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
      const [detail, timeline, kidney, insurance] = await Promise.all([
        fetchPatientDetail(activeId, signal),
        fetchClinicalTimeline(activeId, { limit: 1000 }, signal),
        fetchKidneyObservations(activeId, { limit: 2000 }, signal),
        fetchInsurance(activeId, { limit: 200 }, signal),
      ])
      return { detail, timeline, kidney, insurance }
    },
    [activeId],
  )

  const derived = useMemo(() => {
    if (!state.data) {
      return null
    }
    const events = state.data.timeline.events
    const diagnoses = events.filter((ev) => ev.event_category === 'Diagnosis')
    const vitals = events.filter((ev) => ev.event_category === 'Vital')
    const prescriptions = events.filter((ev) => ev.event_category === 'Prescription')
    const latestVital = vitals.length > 0 ? vitals[vitals.length - 1] : null
    const latestLabs = [...state.data.kidney.observations].reverse().slice(0, 8)
    return { diagnoses, vitals, latestVital, prescriptions, latestLabs }
  }, [state.data])

  return (
    <AppShell
      title={activeId ? `Patient Profile — ${activeId}` : 'Patient Profile'}
      subtitle="Comprehensive clinical profile preserving source nulls, units, and insurance separation"
    >
      <div className="space-y-6">
        {patients.length > 0 && (
          <PatientSelectorBar
            patients={patients}
            selectedPatientId={activeId}
            onSelectPatient={(id) => {
              setSelectedPatientId(id)
              navigate(`/patients/${id}`)
            }}
            activeSection="profile"
          />
        )}

        {!activeId ? (
          <LoadingState message="Resolving patient profile..." />
        ) : state.loading ? (
          <LoadingState message={`Loading clinical, laboratory, and insurance profile for ${activeId}...`} />
        ) : state.error ? (
          <ErrorState error={state.error} onRetry={state.refetch} />
        ) : state.data && derived ? (
          <div className="space-y-6">
            <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
              <div className="flex flex-col justify-between gap-4 border-b border-slate-100 pb-4 sm:flex-row sm:items-center">
                <div>
                  <div className="flex items-center gap-3">
                    <h2 className="text-xl font-bold text-slate-900">
                      {state.data.detail.patient_name}
                    </h2>
                    <span className="rounded-md bg-sky-50 px-2.5 py-0.5 font-mono text-xs font-bold text-sky-800 ring-1 ring-sky-200">
                      {state.data.detail.patient_id}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-slate-500">{state.data.detail.address}</p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Link
                    to={`/patients/${activeId}/timeline`}
                    className="rounded-lg bg-sky-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-sky-800"
                  >
                    Open Clinical Timeline ({state.data.detail.clinical_event_count})
                  </Link>
                  <Link
                    to={`/patients/${activeId}/kidney`}
                    className="rounded-lg border border-teal-300 bg-teal-50 px-3.5 py-2 text-xs font-semibold text-teal-800 hover:bg-teal-100"
                  >
                    Kidney Monitoring ({state.data.kidney.summary.total_observations})
                  </Link>
                </div>
              </div>

              <dl className="mt-4 grid grid-cols-2 gap-4 text-xs sm:grid-cols-3 lg:grid-cols-6">
                <div>
                  <dt className="font-semibold text-slate-500">Gender</dt>
                  <dd className="mt-1 font-medium text-slate-900">{state.data.detail.gender}</dd>
                </div>
                <div>
                  <dt className="font-semibold text-slate-500">Date of Birth</dt>
                  <dd className="tabular-nums mt-1 font-medium text-slate-900">
                    {state.data.detail.date_of_birth}
                  </dd>
                </div>
                <div>
                  <dt className="font-semibold text-slate-500">Phone Number</dt>
                  <dd className="tabular-nums mt-1 font-mono font-medium text-slate-900">
                    {state.data.detail.phone_number}
                  </dd>
                </div>
                <div>
                  <dt className="font-semibold text-slate-500">Blood Group</dt>
                  <dd className="mt-1 font-medium text-slate-900">
                    {state.data.detail.blood_group ?? 'Not recorded'}
                  </dd>
                </div>
                <div>
                  <dt className="font-semibold text-slate-500">Registered</dt>
                  <dd className="tabular-nums mt-1 font-medium text-slate-900">
                    {state.data.detail.registration_date}
                  </dd>
                </div>
                <div>
                  <dt className="font-semibold text-slate-500">Event Span</dt>
                  <dd className="tabular-nums mt-1 font-medium text-slate-900">
                    {formatDateOnly(state.data.detail.first_event_date)} →{' '}
                    {formatDateOnly(state.data.detail.last_event_date)}
                  </dd>
                </div>
              </dl>

              {state.data.detail.data_quality_warnings.length > 0 && (
                <div className="mt-5 rounded-lg border border-amber-200 bg-amber-50/70 p-4">
                  <div className="flex items-center gap-2 text-xs font-bold text-amber-900">
                    <AlertTriangle className="h-4 w-4 text-amber-600" />
                    <span>Validated Phase 3 Data-Quality Notices</span>
                  </div>
                  <ul className="mt-2 list-disc space-y-1 pl-5 text-xs text-amber-900">
                    {state.data.detail.data_quality_warnings.map((w) => (
                      <li key={w}>{w}</li>
                    ))}
                  </ul>
                </div>
              )}
            </section>

            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
                <div className="mb-3 flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Stethoscope className="h-4 w-4 text-sky-600" />
                    <h3 className="text-sm font-bold text-slate-900">
                      Available Diagnoses ({derived.diagnoses.length})
                    </h3>
                  </div>
                </div>
                {derived.diagnoses.length === 0 ? (
                  <EmptyState
                    title="No diagnosis records present"
                    description={`No diagnosis events exist in clinical_events for ${activeId}. Missing clinical data is preserved explicitly without assumption.`}
                  />
                ) : (
                  <div className="space-y-2.5">
                    {derived.diagnoses.map((dx) => (
                      <div
                        key={dx.event_id}
                        className="rounded-lg border border-slate-100 bg-slate-50/70 p-3 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-slate-900">{dx.title}</span>
                          <span className="tabular-nums text-slate-500">
                            {formatDateOnly(dx.event_date)}
                          </span>
                        </div>
                        <p className="mt-1 text-slate-600">
                          Status: {String(dx.structured_data.diagnosis_status ?? 'Recorded')} • Code:{' '}
                          {String(dx.structured_data.diagnosis_code ?? '—')}
                        </p>
                      </div>
                    ))}
                  </div>
                )}
              </section>

              <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
                <div className="mb-3 flex items-center gap-2">
                  <HeartPulse className="h-4 w-4 text-rose-600" />
                  <h3 className="text-sm font-bold text-slate-900">
                    Latest Available Vitals ({derived.vitals.length} total)
                  </h3>
                </div>
                {!derived.latestVital ? (
                  <EmptyState
                    title="No vital signs recorded"
                    description={`No vital sign measurements exist for ${activeId}.`}
                  />
                ) : (
                  <div className="space-y-3">
                    <p className="text-xs text-slate-500">
                      Recorded {formatDateTime(derived.latestVital.event_date, derived.latestVital.date_precision)} ({derived.latestVital.source_record_id})
                    </p>
                    <p className="rounded-lg border border-slate-100 bg-slate-50 p-3 text-xs font-medium text-slate-800">
                      {derived.latestVital.description || derived.latestVital.title}
                    </p>
                    <dl className="grid grid-cols-2 gap-2 text-xs">
                      {Object.entries(derived.latestVital.structured_data)
                        .filter(([key]) => key !== 'date_precision')
                        .map(([key, val]) => (
                          <div key={key} className="rounded bg-slate-50 px-2.5 py-1.5">
                            <dt className="text-[11px] text-slate-500">{key}</dt>
                            <dd className="tabular-nums font-semibold text-slate-900">
                              {val === null || val === undefined ? 'Null' : String(val)}
                            </dd>
                          </div>
                        ))}
                    </dl>
                  </div>
                )}
              </section>

              <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
                <div className="mb-3 flex items-center gap-2">
                  <Pill className="h-4 w-4 text-indigo-600" />
                  <h3 className="text-sm font-bold text-slate-900">
                    Prescription History ({derived.prescriptions.length})
                  </h3>
                </div>
                {derived.prescriptions.length === 0 ? (
                  <EmptyState
                    title="No prescription records present"
                    description={`No prescription events exist in clinical_events for ${activeId}.`}
                  />
                ) : (
                  <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
                    {derived.prescriptions.slice(-10).reverse().map((rx) => (
                      <div
                        key={rx.event_id}
                        className="flex items-start justify-between gap-2 rounded-lg border border-slate-100 bg-slate-50/70 p-2.5 text-xs"
                      >
                        <div>
                          <p className="font-semibold text-slate-900">{rx.title}</p>
                          <p className="mt-0.5 text-slate-600">{rx.description}</p>
                        </div>
                        <span className="tabular-nums shrink-0 text-slate-500">
                          {formatDateOnly(rx.event_date)}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </section>

              <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
                <div className="mb-3 flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <FileCheck2 className="h-4 w-4 text-teal-600" />
                    <h3 className="text-sm font-bold text-slate-900">
                      Insurance Status (Separate Endpoint)
                    </h3>
                  </div>
                  <Link
                    to={`/patients/${activeId}/insurance`}
                    className="text-xs font-semibold text-teal-700 hover:underline"
                  >
                    Insurance details
                  </Link>
                </div>
                {!state.data.insurance.has_insurance ? (
                  <EmptyState
                    title="No linked insurance coverage"
                    description="This patient has no linked insurance_member_id, policy, or claim records."
                  />
                ) : (
                  <div className="space-y-3 text-xs">
                    <div className="grid grid-cols-2 gap-3 rounded-lg border border-teal-100 bg-teal-50/50 p-3">
                      <div>
                        <p className="text-slate-500">Member ID</p>
                        <p className="font-mono font-bold text-slate-900">
                          {state.data.insurance.insurance_member_id}
                        </p>
                      </div>
                      <div>
                        <p className="text-slate-500">Provider</p>
                        <p className="font-semibold text-slate-900">
                          {state.data.insurance.insurance_provider ?? '—'}
                        </p>
                      </div>
                      <div>
                        <p className="text-slate-500">Active Policy</p>
                        <p className="font-mono font-semibold text-slate-900">
                          {state.data.insurance.policy_number ?? '—'}
                        </p>
                      </div>
                      <div>
                        <p className="text-slate-500">Insurance Events</p>
                        <p className="tabular-nums font-semibold text-slate-900">
                          {state.data.insurance.pagination.total}
                        </p>
                      </div>
                    </div>
                    <p className="text-[11px] text-slate-500">
                      Served strictly from GET /patients/{activeId}/insurance (never mixed into clinical_events).
                    </p>
                  </div>
                )}
              </section>
            </div>

            <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
              <div className="mb-3 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <FlaskConical className="h-4 w-4 text-teal-600" />
                  <h3 className="text-sm font-bold text-slate-900">
                    Latest Kidney Laboratory Results ({state.data.kidney.summary.total_observations} total)
                  </h3>
                </div>
                <Link
                  to={`/patients/${activeId}/kidney`}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-teal-700 hover:underline"
                >
                  <Activity className="h-3.5 w-3.5" />
                  Inspect All Kidney Charts
                </Link>
              </div>
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                  <thead className="bg-slate-50 font-semibold text-slate-600 uppercase">
                    <tr>
                      <th className="px-3 py-2.5">Observed</th>
                      <th className="px-3 py-2.5">Test Code</th>
                      <th className="px-3 py-2.5">Test Name</th>
                      <th className="px-3 py-2.5">Value</th>
                      <th className="px-3 py-2.5">Unit</th>
                      <th className="px-3 py-2.5">Ref Range</th>
                      <th className="px-3 py-2.5">Flag</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {derived.latestLabs.map((obs) => (
                      <tr key={obs.result_id}>
                        <td className="tabular-nums px-3 py-2 text-slate-600">
                          {formatDateTime(obs.observed_at_raw ?? obs.observed_at)}
                        </td>
                        <td className="px-3 py-2 font-mono font-semibold text-teal-800">
                          {obs.test_code}
                        </td>
                        <td className="px-3 py-2 text-slate-900">{obs.test_name}</td>
                        <td className="tabular-nums px-3 py-2 font-bold text-slate-900">
                          {obs.result_value !== null
                            ? obs.result_value
                            : (obs.result_text ?? 'Null')}
                        </td>
                        <td className="px-3 py-2 text-slate-600">{obs.unit ?? 'Null'}</td>
                        <td className="px-3 py-2 text-slate-600">
                          {obs.reference_range ?? 'Null'}
                        </td>
                        <td className="px-3 py-2 text-slate-600">
                          {obs.result_flag ?? 'Null'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        ) : null}
      </div>
    </AppShell>
  )
}
