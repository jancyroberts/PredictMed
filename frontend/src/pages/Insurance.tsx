import { FileCheck2, Shield } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'

import { PatientSelectorBar } from '../components/common/PatientSelectorBar'
import { EmptyState, ErrorState, LoadingState } from '../components/common/StatusBanner'
import { AppShell } from '../components/layout/AppShell'
import { useAsyncData } from '../hooks/useAsyncData'
import { useCohort } from '../hooks/cohortContext'
import { fetchInsurance } from '../services/patientService'
import { formatCurrencyAmount, formatDateOnly } from '../utils/formatters'

export function Insurance() {
  const { patientId } = useParams<{ patientId: string }>()
  const navigate = useNavigate()
  const { patients, selectedPatientId, setSelectedPatientId } = useCohort()
  const activeId = patientId || selectedPatientId

  const [categoryFilter, setCategoryFilter] = useState<string>('ALL')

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

  return (
    <AppShell
      title="Insurance Membership, Policies & Claims"
      subtitle="Dedicated financial & administrative insurance view isolated from clinical timelines"
    >
      <div className="space-y-5">
        {patients.length > 0 && (
          <PatientSelectorBar
            patients={patients}
            selectedPatientId={activeId}
            onSelectPatient={(id) => {
              setSelectedPatientId(id)
              navigate(`/patients/${id}/insurance`)
            }}
            activeSection="insurance"
          />
        )}

        <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-xs text-slate-600 shadow-xs">
          <Shield className="h-4 w-4 shrink-0 text-sky-700" />
          <span>
            <strong>Domain Separation Enforced:</strong> Queried strictly from{' '}
            <code>GET /patients/{'{patient_id}'}/insurance</code>. No claim-to-encounter joins are
            inferred (`encounter_id: null`).
          </span>
        </div>

        {!activeId ? (
          <LoadingState message="Resolving patient selection..." />
        ) : state.loading ? (
          <LoadingState message={`Loading insurance records for ${activeId}...`} />
        ) : state.error ? (
          <ErrorState error={state.error} onRetry={state.refetch} />
        ) : !state.data ? null : !state.data.has_insurance ? (
          <EmptyState
            title={`No Linked Insurance Coverage (${activeId})`}
            description="This patient has no linked insurance_member_id, policy, or claim rows in lakehouse.predictmed.insurance_events."
          />
        ) : (
          <div className="space-y-5">
            <section className="grid grid-cols-1 gap-4 rounded-xl border border-slate-200 bg-white p-5 text-xs shadow-xs sm:grid-cols-4">
              <div>
                <p className="font-semibold text-slate-500 uppercase">Member ID</p>
                <p className="mt-1 font-mono text-sm font-bold text-slate-900">
                  {state.data.insurance_member_id ?? '—'}
                </p>
              </div>
              <div>
                <p className="font-semibold text-slate-500 uppercase">Insurance Provider</p>
                <p className="mt-1 text-sm font-semibold text-slate-900">
                  {state.data.insurance_provider ?? '—'}
                </p>
              </div>
              <div>
                <p className="font-semibold text-slate-500 uppercase">Latest Policy Number</p>
                <p className="mt-1 font-mono text-sm font-semibold text-slate-900">
                  {state.data.policy_number ?? '—'}
                </p>
              </div>
              <div>
                <p className="font-semibold text-slate-500 uppercase">Total Insurance Events</p>
                <p className="tabular-nums mt-1 text-sm font-bold text-teal-700">
                  {state.data.pagination.total}
                </p>
              </div>
            </section>

            <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-4">
                <div className="flex items-center gap-2">
                  <FileCheck2 className="h-4 w-4 text-teal-600" />
                  <h2 className="text-sm font-bold text-slate-900">
                    Chronological Insurance History ({state.data.events.length})
                  </h2>
                </div>
                <select
                  aria-label="Filter insurance events by category"
                  value={categoryFilter}
                  onChange={(e) => setCategoryFilter(e.target.value)}
                  className="rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-800"
                >
                  <option value="ALL">All Categories</option>
                  <option value="Insurance Membership">Insurance Membership</option>
                  <option value="Policy">Policy</option>
                  <option value="Claim">Claim</option>
                </select>
              </div>

              {state.data.events.length === 0 ? (
                <div className="p-6">
                  <EmptyState
                    title="No insurance events match selected category"
                    description="Switch category filter to inspect membership or policy rows."
                  />
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                    <thead className="bg-slate-50 font-semibold text-slate-600 uppercase">
                      <tr>
                        <th className="px-4 py-3">Date</th>
                        <th className="px-4 py-3">Category</th>
                        <th className="px-4 py-3">Record / Policy / Claim</th>
                        <th className="px-4 py-3">Summary</th>
                        <th className="px-4 py-3">Claim Status</th>
                        <th className="px-4 py-3 text-right">Billed</th>
                        <th className="px-4 py-3 text-right">Approved</th>
                        <th className="px-4 py-3 text-right">Rejected</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {state.data.events.map((ev) => (
                        <tr key={ev.event_id} className="hover:bg-slate-50/70">
                          <td className="tabular-nums px-4 py-3 text-slate-600">
                            {formatDateOnly(ev.event_date)}
                          </td>
                          <td className="px-4 py-3">
                            <span className="rounded bg-teal-50 px-2 py-0.5 font-semibold text-teal-800 ring-1 ring-teal-200">
                              {ev.event_category}
                            </span>
                          </td>
                          <td className="px-4 py-3 font-mono text-slate-700">
                            {ev.claim_id ?? ev.policy_id ?? ev.insurance_member_id ?? ev.source_record_id}
                          </td>
                          <td className="px-4 py-3">
                            <p className="font-semibold text-slate-900">{ev.title}</p>
                            {ev.description && (
                              <p className="text-slate-500">{ev.description}</p>
                            )}
                          </td>
                          <td className="px-4 py-3 text-slate-700">
                            {ev.claim_status ?? '—'}
                          </td>
                          <td className="tabular-nums px-4 py-3 text-right font-semibold text-slate-900">
                            {formatCurrencyAmount(ev.bill_amount, ev.currency)}
                          </td>
                          <td className="tabular-nums px-4 py-3 text-right font-semibold text-teal-700">
                            {formatCurrencyAmount(ev.approved_amount, ev.currency)}
                          </td>
                          <td className="tabular-nums px-4 py-3 text-right text-slate-600">
                            {formatCurrencyAmount(ev.rejected_amount, ev.currency)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </div>
        )}
      </div>
    </AppShell>
  )
}
