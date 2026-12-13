import { Info } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'

import { KidneySeriesChart } from '../components/charts/KidneySeriesChart'
import { PatientSelectorBar } from '../components/common/PatientSelectorBar'
import { EmptyState, ErrorState, LoadingState } from '../components/common/StatusBanner'
import { AppShell } from '../components/layout/AppShell'
import { useAsyncData } from '../hooks/useAsyncData'
import { useCohort } from '../hooks/cohortContext'
import { fetchKidneyObservations } from '../services/patientService'
import { formatDateTime } from '../utils/formatters'

const CORE_CODES = new Set(['EGFR', 'CREAT', 'UACR'])

export function KidneyMonitoring() {
  const { patientId } = useParams<{ patientId: string }>()
  const navigate = useNavigate()
  const { patients, selectedPatientId, setSelectedPatientId } = useCohort()
  const activeId = patientId || selectedPatientId

  const [selectedOtherTest, setSelectedOtherTest] = useState<string>('NA')
  const [tableTestFilter, setTableTestFilter] = useState<string>('ALL')

  const state = useAsyncData(
    async (signal) => {
      if (!activeId) {
        return null
      }
      return fetchKidneyObservations(activeId, { limit: 2000 }, signal)
    },
    [activeId],
  )

  const grouped = useMemo(() => {
    const observations = state.data?.observations ?? []
    const byCode = new Map<string, typeof observations>()
    for (const obs of observations) {
      const list = byCode.get(obs.test_code) ?? []
      list.push(obs)
      byCode.set(obs.test_code, list)
    }

    const otherNumericCodes = Array.from(byCode.entries())
      .filter(
        ([code, list]) =>
          !CORE_CODES.has(code) && list.some((item) => item.result_value !== null),
      )
      .map(([code]) => code)
      .sort()

    const qualitativeRows = observations.filter(
      (obs) => obs.result_value === null || obs.test_code === 'UPROT_DS',
    )

    return { byCode, otherNumericCodes, qualitativeRows }
  }, [state.data])

  const effectiveOtherTest =
    grouped.otherNumericCodes.length === 0
      ? selectedOtherTest
      : grouped.otherNumericCodes.includes(selectedOtherTest)
        ? selectedOtherTest
        : grouped.otherNumericCodes[0]

  const tableRows = useMemo(() => {
    const observations = state.data?.observations ?? []
    if (tableTestFilter === 'ALL') {
      return observations
    }
    return observations.filter((obs) => obs.test_code === tableTestFilter)
  }, [state.data, tableTestFilter])

  return (
    <AppShell
      title="Kidney Monitoring & Biomarker Trends"
      subtitle="Time-series charts using strictly measured values, verbatim units, and explicit qualitative/missing records"
    >
      <div className="space-y-6">
        {patients.length > 0 && (
          <PatientSelectorBar
            patients={patients}
            selectedPatientId={activeId}
            onSelectPatient={(id) => {
              setSelectedPatientId(id)
              navigate(`/patients/${id}/kidney`)
            }}
            activeSection="kidney"
          />
        )}

        <div className="flex items-start gap-2.5 rounded-xl border border-sky-200 bg-sky-50/70 px-4 py-3 text-xs text-sky-950">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-700" />
          <span>
            <strong>Clinical Integrity Policy:</strong> Graphs plot actual measured values only
            with zero interpolation across missing points. Single eGFR measurements never trigger
            automated CKD stage classification, and missing reference ranges/flags are shown verbatim
            as null.
          </span>
        </div>

        {!activeId ? (
          <LoadingState message="Resolving patient selection..." />
        ) : state.loading ? (
          <LoadingState message={`Loading kidney_observations for ${activeId}...`} />
        ) : state.error ? (
          <ErrorState error={state.error} onRetry={state.refetch} />
        ) : !state.data || state.data.observations.length === 0 ? (
          <EmptyState
            title="No kidney observations recorded"
            description={`No records exist in lakehouse.predictmed.kidney_observations for ${activeId}.`}
          />
        ) : (
          <div className="space-y-6">
            <div className="grid grid-cols-2 gap-3 rounded-xl border border-slate-200 bg-white p-4 text-xs shadow-xs sm:grid-cols-5">
              <div>
                <p className="font-semibold text-slate-500">Total Observations</p>
                <p className="tabular-nums mt-1 text-lg font-bold text-slate-900">
                  {state.data.summary.total_observations}
                </p>
              </div>
              <div>
                <p className="font-semibold text-slate-500">Distinct Tests</p>
                <p className="tabular-nums mt-1 text-lg font-bold text-slate-900">
                  {state.data.summary.distinct_test_codes.length}
                </p>
              </div>
              <div>
                <p className="font-semibold text-slate-500">Qualitative Results</p>
                <p className="tabular-nums mt-1 text-lg font-bold text-teal-700">
                  {state.data.summary.qualitative_count}
                </p>
              </div>
              <div>
                <p className="font-semibold text-slate-500">Null Reference Ranges</p>
                <p className="tabular-nums mt-1 text-lg font-bold text-amber-700">
                  {state.data.summary.missing_reference_range_count}
                </p>
              </div>
              <div>
                <p className="font-semibold text-slate-500">Null Result Flags</p>
                <p className="tabular-nums mt-1 text-lg font-bold text-amber-700">
                  {state.data.summary.missing_result_flag_count}
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              <KidneySeriesChart
                title="Estimated GFR (eGFR)"
                testCode="EGFR"
                observations={grouped.byCode.get('EGFR') ?? []}
                strokeColor="#0284c7"
              />
              <KidneySeriesChart
                title="Serum Creatinine"
                testCode="CREAT"
                observations={grouped.byCode.get('CREAT') ?? []}
                strokeColor="#0d9488"
              />
              <KidneySeriesChart
                title="Urine Albumin-to-Creatinine Ratio (UACR)"
                testCode="UACR"
                observations={grouped.byCode.get('UACR') ?? []}
                strokeColor="#4f46e5"
              />

              <div className="space-y-3">
                <div className="flex items-center justify-between rounded-xl border border-slate-200 bg-white px-4 py-2.5 shadow-xs">
                  <label
                    htmlFor="other-kidney-test"
                    className="text-xs font-bold text-slate-700"
                  >
                    Other Available Biomarker:
                  </label>
                  <select
                    id="other-kidney-test"
                    value={effectiveOtherTest}
                    onChange={(e) => setSelectedOtherTest(e.target.value)}
                    className="rounded-lg border border-slate-300 bg-slate-50 px-3 py-1 font-mono text-xs font-semibold text-slate-900 focus:border-sky-600 focus:outline-none"
                  >
                    {grouped.otherNumericCodes.map((code) => (
                      <option key={code} value={code}>
                        {code} — {grouped.byCode.get(code)?.[0]?.test_name ?? code}
                      </option>
                    ))}
                  </select>
                </div>
                <KidneySeriesChart
                  title={
                    grouped.byCode.get(effectiveOtherTest)?.[0]?.test_name ?? effectiveOtherTest
                  }
                  testCode={effectiveOtherTest}
                  observations={grouped.byCode.get(effectiveOtherTest) ?? []}
                  strokeColor="#0369a1"
                />
              </div>
            </div>

            <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
              <div className="border-b border-slate-200 px-5 py-4">
                <h2 className="text-sm font-bold text-slate-900">
                  Qualitative & Non-Numeric Observations (e.g. UPROT_DS)
                </h2>
                <p className="text-xs text-slate-500">
                  Qualitative dipstick values are preserved verbatim with null numeric values and null units
                </p>
              </div>
              {grouped.qualitativeRows.length === 0 ? (
                <div className="p-6 text-xs text-slate-500">
                  No qualitative or null-numeric observations for this patient.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                    <thead className="bg-slate-50 font-semibold text-slate-600 uppercase">
                      <tr>
                        <th className="px-4 py-2.5">Observed At</th>
                        <th className="px-4 py-2.5">Test Code</th>
                        <th className="px-4 py-2.5">Qualitative Result</th>
                        <th className="px-4 py-2.5">Numeric Value</th>
                        <th className="px-4 py-2.5">Unit</th>
                        <th className="px-4 py-2.5">Ref Range</th>
                        <th className="px-4 py-2.5">Method</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {grouped.qualitativeRows.map((obs) => (
                        <tr key={obs.result_id} className="hover:bg-slate-50/70">
                          <td className="tabular-nums px-4 py-2.5 text-slate-600">
                            {formatDateTime(obs.observed_at_raw ?? obs.observed_at)}
                          </td>
                          <td className="px-4 py-2.5 font-mono font-bold text-teal-800">
                            {obs.test_code}
                          </td>
                          <td className="px-4 py-2.5 font-semibold text-slate-900">
                            {obs.result_text ?? 'Null'}
                          </td>
                          <td className="px-4 py-2.5 font-mono text-slate-400">null</td>
                          <td className="px-4 py-2.5 font-mono text-slate-400">
                            {obs.unit ?? 'null'}
                          </td>
                          <td className="px-4 py-2.5 font-mono text-slate-400">
                            {obs.reference_range ?? 'null'}
                          </td>
                          <td className="px-4 py-2.5 text-slate-600">
                            {obs.test_method ?? '—'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-4">
                <div>
                  <h2 className="text-sm font-bold text-slate-900">
                    All Kidney Observations ({tableRows.length})
                  </h2>
                  <p className="text-xs text-slate-500">
                    Verbatim source records preserving literal &quot;NA&quot; Sodium code and original units
                  </p>
                </div>
                <select
                  aria-label="Filter kidney table by test_code"
                  value={tableTestFilter}
                  onChange={(e) => setTableTestFilter(e.target.value)}
                  className="rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5 font-mono text-xs font-semibold text-slate-800"
                >
                  <option value="ALL">ALL TEST CODES ({state.data.observations.length})</option>
                  {state.data.summary.distinct_test_codes.map((code) => (
                    <option key={code} value={code}>
                      {code} ({grouped.byCode.get(code)?.length ?? 0})
                    </option>
                  ))}
                </select>
              </div>
              <div className="max-h-96 overflow-auto">
                <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                  <thead className="sticky top-0 bg-slate-50 font-semibold text-slate-600 uppercase">
                    <tr>
                      <th className="px-4 py-2.5">Observed</th>
                      <th className="px-4 py-2.5">Code</th>
                      <th className="px-4 py-2.5">Test Name</th>
                      <th className="px-4 py-2.5">Value / Text</th>
                      <th className="px-4 py-2.5">Original Unit</th>
                      <th className="px-4 py-2.5">Ref Range</th>
                      <th className="px-4 py-2.5">Flag</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {tableRows.map((obs) => (
                      <tr key={obs.result_id} className="hover:bg-slate-50/70">
                        <td className="tabular-nums px-4 py-2 text-slate-600">
                          {formatDateTime(obs.observed_at_raw ?? obs.observed_at)}
                        </td>
                        <td className="px-4 py-2 font-mono font-bold text-sky-800">
                          {obs.test_code}
                        </td>
                        <td className="px-4 py-2 text-slate-900">{obs.test_name}</td>
                        <td className="tabular-nums px-4 py-2 font-semibold text-slate-900">
                          {obs.result_value !== null
                            ? obs.result_value
                            : (obs.result_text ?? 'null')}
                        </td>
                        <td className="px-4 py-2 text-slate-700">{obs.unit ?? 'null'}</td>
                        <td className="px-4 py-2 text-slate-600">
                          {obs.reference_range ?? 'null'}
                        </td>
                        <td className="px-4 py-2 text-slate-600">
                          {obs.result_flag ?? 'null'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        )}
      </div>
    </AppShell>
  )
}
