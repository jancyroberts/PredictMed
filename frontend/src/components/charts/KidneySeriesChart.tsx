import { AlertCircle } from 'lucide-react'
import type { ReactNode } from 'react'
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import type { KidneyObservationItem } from '../../types/api'
import { formatChartAxisDate, formatDateTime } from '../../utils/formatters'
import { sortObservationsChronological } from '../kidney/kidneyHelpers'

interface KidneySeriesChartProps {
  title: string
  testCode: string
  observations: KidneyObservationItem[]
  strokeColor?: string
  badgeToneClass?: string
  emptyMessage?: string
  headerAction?: ReactNode
  staggerClass?: string
}

interface ChartPoint {
  indexLabel: string
  observedAtDisplay: string
  resultValue: number
  unit: string
  referenceRange: string
}

function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return true
  }
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

export function KidneySeriesChart({
  title,
  testCode,
  observations,
  strokeColor = '#0284c7',
  badgeToneClass = 'bg-sky-50 text-sky-800 ring-sky-200',
  emptyMessage,
  headerAction,
  staggerClass = '',
}: KidneySeriesChartProps) {
  const chronological = sortObservationsChronological(observations)
  const numericObs = chronological.filter(
    (obs) => obs.result_value !== null && obs.observed_at !== null,
  )
  const qualitativeOrNullObs = chronological.filter(
    (obs) => obs.result_value === null || obs.observed_at === null,
  )

  const distinctUnits = Array.from(
    new Set(observations.map((obs) => obs.unit).filter((u): u is string => Boolean(u))),
  )
  const primaryUnit = distinctUnits[0] ?? '—'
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
    unit: obs.unit ?? '',
    referenceRange: obs.reference_range ?? '—',
  }))

  const reducedMotion = prefersReducedMotion()

  return (
    <section
      className={`pm-kh-chart-card min-w-0 w-full rounded-xl border border-slate-200 bg-white p-5 shadow-xs ${staggerClass}`}
    >
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-100 pb-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-bold text-[#0B1B34]">{title}</h3>
            <span
              className={`rounded-md px-2 py-0.5 font-mono text-xs font-semibold ring-1 ${badgeToneClass}`}
            >
              {testCode}
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Unit: <span className="font-medium text-slate-700">{primaryUnit}</span>
            {referenceRanges.length > 0 && (
              <>
                {' '}
                • Reference:{' '}
                <span className="font-medium text-slate-700">{referenceRanges.join(' / ')}</span>
              </>
            )}
          </p>
        </div>

        <div className="flex items-center gap-2">
          {headerAction}
          <span className="tabular-nums rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700">
            {numericObs.length} {numericObs.length === 1 ? 'point' : 'points'}
          </span>
        </div>
      </div>

      {distinctUnits.length > 1 && (
        <div className="mt-3 flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
          <AlertCircle className="h-4 w-4 shrink-0 text-amber-600" />
          <span>
            Multiple units reported for {testCode}: {distinctUnits.join(', ')}. Plotted as
            recorded.
          </span>
        </div>
      )}

      {data.length === 0 ? (
        <div className="mt-4 flex h-56 items-center justify-center rounded-lg border border-dashed border-slate-200 bg-slate-50/70 text-center">
          <div className="px-4">
            <p className="text-sm font-medium text-slate-700">
              {emptyMessage ?? `No numeric measurements available for ${testCode}.`}
            </p>
            <p className="mt-1 text-xs text-slate-500">
              {qualitativeOrNullObs.length > 0
                ? `${qualitativeOrNullObs.length} non-numeric or undated record(s) appear in All Kidney Observations below.`
                : 'No observations recorded for this biomarker in the selected period.'}
            </p>
          </div>
        </div>
      ) : (
        <div className="mt-4 h-60 w-full min-w-0">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data} margin={{ top: 10, right: 16, left: 0, bottom: 4 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis
                dataKey="indexLabel"
                tick={{ fontSize: 11, fill: '#64748b' }}
                tickLine={false}
                axisLine={{ stroke: '#e2e8f0' }}
              />
              <YAxis
                tick={{ fontSize: 11, fill: '#64748b' }}
                tickLine={false}
                axisLine={false}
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
                    <div className="pm-kh-tooltip rounded-lg border border-slate-200 bg-white p-3 text-xs shadow-lg">
                      <p className="font-semibold text-[#0B1B34]">{pt.observedAtDisplay}</p>
                      <p
                        className="tabular-nums mt-1 text-sm font-bold"
                        style={{ color: strokeColor }}
                      >
                        {pt.resultValue} {pt.unit}
                      </p>
                      {pt.referenceRange !== '—' && (
                        <p className="mt-1 text-slate-600">Reference: {pt.referenceRange}</p>
                      )}
                    </div>
                  )
                }}
              />
              <Line
                type="monotone"
                dataKey="resultValue"
                stroke={strokeColor}
                strokeWidth={2.5}
                dot={{ r: 4, fill: strokeColor, strokeWidth: 1.75, stroke: '#ffffff' }}
                activeDot={{ r: 6, strokeWidth: 2, stroke: '#ffffff' }}
                connectNulls={false}
                isAnimationActive={!reducedMotion}
                animationDuration={520}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </section>
  )
}
