import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { AlertCircle } from 'lucide-react'

import type { KidneyObservationItem } from '../../types/api'
import { formatChartAxisDate, formatDateTime } from '../../utils/formatters'

interface KidneySeriesChartProps {
  title: string
  testCode: string
  observations: KidneyObservationItem[]
  strokeColor?: string
}

interface ChartPoint {
  indexLabel: string
  observedAtDisplay: string
  resultValue: number
  unit: string
  referenceRange: string
  resultFlag: string
  labReportId: string
  encounterLabel: string
}

export function KidneySeriesChart({
  title,
  testCode,
  observations,
  strokeColor = '#0284c7',
}: KidneySeriesChartProps) {
  const numericObs = observations.filter(
    (obs) => obs.result_value !== null && obs.observed_at !== null,
  )
  const qualitativeOrNullObs = observations.filter(
    (obs) => obs.result_value === null || obs.observed_at === null,
  )

  const distinctUnits = Array.from(
    new Set(observations.map((obs) => obs.unit).filter((u): u is string => Boolean(u))),
  )
  const primaryUnit = distinctUnits[0] ?? 'No unit recorded'
  const referenceRanges = Array.from(
    new Set(
      observations
        .map((obs) => obs.reference_range)
        .filter((r): r is string => Boolean(r)),
    ),
  )

  const data: ChartPoint[] = numericObs.map((obs) => ({
    indexLabel: formatChartAxisDate(obs.observed_at),
    observedAtDisplay: formatDateTime(obs.observed_at_raw ?? obs.observed_at),
    resultValue: obs.result_value as number,
    unit: obs.unit ?? 'No unit',
    referenceRange: obs.reference_range ?? 'Not provided',
    resultFlag: obs.result_flag ?? 'Not flagged',
    labReportId: obs.lab_report_id,
    encounterLabel: obs.encounter_id ?? 'Standalone report (null encounter_id)',
  }))

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-100 pb-3">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-bold text-slate-900">{title}</h3>
            <span className="rounded-md bg-sky-50 px-2 py-0.5 font-mono text-xs font-semibold text-sky-800 ring-1 ring-sky-200">
              {testCode}
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Unit: <span className="font-medium text-slate-700">{primaryUnit}</span> • Reference:{' '}
            <span className="font-medium text-slate-700">
              {referenceRanges.length > 0 ? referenceRanges.join(' / ') : 'Not provided'}
            </span>
          </p>
        </div>
        <span className="tabular-nums rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700">
          {numericObs.length} numeric point{numericObs.length === 1 ? '' : 's'}
        </span>
      </div>

      {distinctUnits.length > 1 && (
        <div className="mt-3 flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
          <AlertCircle className="h-4 w-4 shrink-0 text-amber-600" />
          <span>
            Multiple units reported for {testCode}: {distinctUnits.join(', ')}. Points are plotted
            strictly as recorded without automatic conversion.
          </span>
        </div>
      )}

      {data.length === 0 ? (
        <div className="flex h-56 items-center justify-center rounded-lg bg-slate-50/70 text-center">
          <div className="px-4">
            <p className="text-sm font-medium text-slate-700">
              No numeric time-series points available for {testCode}.
            </p>
            <p className="mt-1 text-xs text-slate-500">
              {qualitativeOrNullObs.length > 0
                ? `${qualitativeOrNullObs.length} qualitative or undated observation(s) listed in table below.`
                : 'No observations recorded for this patient.'}
            </p>
          </div>
        </div>
      ) : (
        <div className="mt-4 h-60 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data} margin={{ top: 8, right: 16, left: 0, bottom: 4 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis
                dataKey="indexLabel"
                tick={{ fontSize: 11, fill: '#64748b' }}
                tickLine={false}
              />
              <YAxis
                tick={{ fontSize: 11, fill: '#64748b' }}
                tickLine={false}
                width={48}
                domain={['auto', 'auto']}
              />
              <Tooltip
                content={({ active, payload }) => {
                  if (!active || !payload || payload.length === 0) {
                    return null
                  }
                  const pt = payload[0].payload as ChartPoint
                  return (
                    <div className="rounded-lg border border-slate-200 bg-white p-3 text-xs shadow-lg">
                      <p className="font-semibold text-slate-900">{pt.observedAtDisplay}</p>
                      <p className="tabular-nums mt-1 font-bold text-sky-700">
                        {pt.resultValue} {pt.unit}
                      </p>
                      <p className="mt-1 text-slate-600">Ref range: {pt.referenceRange}</p>
                      <p className="text-slate-600">Flag: {pt.resultFlag}</p>
                      <p className="mt-1 text-[11px] text-slate-400">
                        {pt.labReportId} • {pt.encounterLabel}
                      </p>
                    </div>
                  )
                }}
              />
              <Line
                type="monotone"
                dataKey="resultValue"
                stroke={strokeColor}
                strokeWidth={2.25}
                dot={{ r: 4, fill: strokeColor, strokeWidth: 1.5, stroke: '#ffffff' }}
                activeDot={{ r: 6 }}
                connectNulls={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </section>
  )
}
