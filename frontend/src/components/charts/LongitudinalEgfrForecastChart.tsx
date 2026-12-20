import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import type { ForecastResponse } from '../../types/api'
import { formatDateOnly } from '../../utils/formatters'

export interface HistoricalEgfrPoint {
  date: string
  egfr: number
  encounterType?: string | null
  unit?: string | null
}

interface LongitudinalEgfrForecastChartProps {
  forecast: ForecastResponse
  historicalPoints?: HistoricalEgfrPoint[]
  audience?: 'technical' | 'insurance'
  disableAnimation?: boolean
}

interface ChartDatum {
  label: string
  fullDate: string
  observedEgfr: number | null
  forecastEgfr: number | null
  intervalRange: [number, number] | null
  upperBound: number | null
  lowerBound: number | null
  pointRole: string
}

export function LongitudinalEgfrForecastChart({
  forecast,
  historicalPoints,
  audience = 'technical',
  disableAnimation = false,
}: LongitudinalEgfrForecastChartProps) {
  const isInsuranceAudience = audience === 'insurance'
  const hasPriorHistory = Boolean(historicalPoints && historicalPoints.length > 0)
  const sortedHistory = [...(historicalPoints ?? [])].sort((a, b) =>
    a.date.localeCompare(b.date),
  )

  const indexLabel = `Index (${formatDateOnly(forecast.index_date)})`
  const targetLabel = `${forecast.horizon === '180d' ? '180d' : '90d'} Target (${formatDateOnly(forecast.forecast_target_date)})`

  const lo = forecast.lower_prediction_bound
  const hi = forecast.upper_prediction_bound
  const hasInterval = lo !== null && hi !== null

  const data: ChartDatum[] = []
  for (const pt of sortedHistory) {
    // Avoid duplicating the index timestamp if caller included it in historicalPoints
    if (pt.date.slice(0, 10) === forecast.index_date.slice(0, 10)) {
      continue
    }
    data.push({
      label: formatDateOnly(pt.date),
      fullDate: formatDateOnly(pt.date),
      observedEgfr: Number(pt.egfr.toFixed(2)),
      forecastEgfr: null,
      intervalRange: null,
      upperBound: null,
      lowerBound: null,
      pointRole: pt.encounterType
        ? `Observed ${pt.encounterType} eGFR`
        : 'Prior observed eGFR',
    })
  }

  data.push({
    label: indexLabel,
    fullDate: formatDateOnly(forecast.index_date),
    observedEgfr: Number(forecast.latest_observed_egfr.toFixed(2)),
    forecastEgfr: Number(forecast.latest_observed_egfr.toFixed(2)),
    intervalRange: hasInterval
      ? [Number(forecast.latest_observed_egfr.toFixed(2)), Number(forecast.latest_observed_egfr.toFixed(2))]
      : null,
    upperBound: Number(forecast.latest_observed_egfr.toFixed(2)),
    lowerBound: Number(forecast.latest_observed_egfr.toFixed(2)),
    pointRole: 'Observed index anchor (latest pre-forecast eGFR)',
  })

  data.push({
    label: targetLabel,
    fullDate: formatDateOnly(forecast.forecast_target_date),
    observedEgfr: null,
    forecastEgfr: Number(forecast.predicted_future_egfr.toFixed(2)),
    intervalRange: hasInterval ? [Number(lo.toFixed(2)), Number(hi.toFixed(2))] : null,
    upperBound: hi !== null ? Number(hi.toFixed(2)) : null,
    lowerBound: lo !== null ? Number(lo.toFixed(2)) : null,
    pointRole: `Model-generated estimate (${forecast.horizon}, ${forecast.prediction_interval_nominal_level}% PI)`,
  })

  const allVals = [
    ...data.map((d) => d.observedEgfr).filter((v): v is number => v !== null),
    forecast.predicted_future_egfr,
    ...(lo !== null ? [lo] : []),
    ...(hi !== null ? [hi] : []),
  ]
  const yMin = Math.max(0, Math.floor((Math.min(...allVals) - 8) / 5) * 5)
  const yMax = Math.min(155, Math.ceil((Math.max(...allVals) + 10) / 5) * 5)

  return (
    <section
      aria-labelledby="longitudinal-egfr-chart-heading"
      className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h4
              id="longitudinal-egfr-chart-heading"
              className="text-sm font-bold text-[#0B1B34]"
            >
              {isInsuranceAudience
                ? `eGFR Trajectory & ${forecast.prediction_interval_nominal_level}% Prediction Interval`
                : `eGFR Trajectory & ${forecast.prediction_interval_nominal_level}% Conformal Uncertainty`}
            </h4>
            {!isInsuranceAudience ? (
              <span className="rounded-full bg-sky-50 px-2 py-0.5 text-[10px] font-semibold text-[#0369A1] ring-1 ring-sky-200">
                Model-Generated Forecast Estimate
              </span>
            ) : null}
          </div>
          <p className="mt-0.5 text-xs text-slate-600">
            {isInsuranceAudience
              ? `Units: mL/min/1.73 m² · Observed eGFR measurements and estimated ${forecast.horizon_days}-day future kidney function`
              : `Units: mL/min/1.73 m² · Observed historical eGFR vs. ${forecast.horizon} residual-delta forecast (not a confirmed CKD diagnosis)`}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-4 text-[11px] text-slate-600">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-4 bg-teal-700" />
            Observed eGFR (Solid)
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-4 border-t-2 border-dashed border-sky-600" />
            Forecast eGFR Estimate (Dashed)
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-3.5 w-0.5 border-l-2 border-dotted border-slate-500" />
            Forecast Start
          </span>
          {hasInterval ? (
            <span className="inline-flex items-center gap-1.5">
              <span className="h-3 w-3 rounded-xs bg-sky-200/80 ring-1 ring-sky-400" />
              {forecast.prediction_interval_nominal_level}% Prediction Interval
            </span>
          ) : null}
        </div>
      </div>

      {!hasPriorHistory ? (
        <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-[11px] text-slate-600">
          Only the verified index observation ({forecast.latest_observed_egfr.toFixed(1)} mL/min/1.73
          m² on {formatDateOnly(forecast.index_date)}) and the model forecast at target date are
          shown; multi-point prior labs are not fabricated or interpolated.
        </div>
      ) : null}

      <div className="mt-4 h-64 w-full min-w-0">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={data} margin={{ top: 28, right: 28, left: 8, bottom: 12 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
            <XAxis
              dataKey="label"
              tick={{ fill: '#334155', fontSize: 11 }}
              padding={{ left: 48, right: 48 }}
            />
            <YAxis
              domain={[yMin, yMax]}
              tick={{ fill: '#475569', fontSize: 11 }}
              width={44}
            />
            <Tooltip
              labelFormatter={(_label, payload) => {
                const datum = payload?.[0]?.payload as ChartDatum | undefined
                return datum ? `${datum.fullDate} — ${datum.pointRole}` : String(_label ?? '')
              }}
              formatter={(value: unknown, name: unknown) => {
                if (Array.isArray(value) && value.length === 2) {
                  return [
                    `${Number(value[0]).toFixed(2)} – ${Number(value[1]).toFixed(2)} mL/min/1.73 m²`,
                    `${forecast.prediction_interval_nominal_level}% Prediction Interval`,
                  ]
                }
                if (typeof value === 'number') {
                  return [`${value.toFixed(2)} mL/min/1.73 m²`, String(name)]
                }
                return [String(value ?? 'N/A'), String(name)]
              }}
              contentStyle={{
                borderRadius: '8px',
                borderColor: '#cbd5e1',
                fontSize: '12px',
              }}
            />
            <ReferenceLine
              x={indexLabel}
              stroke="#64748b"
              strokeDasharray="3 3"
              label={{
                value: 'Forecast Start',
                position: 'top',
                fill: '#475569',
                fontSize: 10,
              }}
            />
            {hasInterval ? (
              <Area
                type="monotone"
                dataKey="intervalRange"
                name={`${forecast.prediction_interval_nominal_level}% Interval Band`}
                stroke="none"
                fill="#bae6fd"
                fillOpacity={0.45}
                connectNulls
                isAnimationActive={!disableAnimation}
                animationDuration={500}
              />
            ) : null}
            {hasInterval ? (
              <Line
                type="monotone"
                dataKey="upperBound"
                name="Upper Bound"
                stroke="#0284c7"
                strokeWidth={1}
                strokeDasharray="2 3"
                dot={{ r: 3, fill: '#0284c7' }}
                connectNulls
                isAnimationActive={!disableAnimation}
                animationDuration={460}
              />
            ) : null}
            {hasInterval ? (
              <Line
                type="monotone"
                dataKey="lowerBound"
                name="Lower Bound"
                stroke="#0284c7"
                strokeWidth={1}
                strokeDasharray="2 3"
                dot={{ r: 3, fill: '#0284c7' }}
                connectNulls
                isAnimationActive={!disableAnimation}
                animationDuration={460}
              />
            ) : null}
            <Line
              type="monotone"
              dataKey="observedEgfr"
              name="Observed eGFR"
              stroke="#0f766e"
              strokeWidth={2.5}
              dot={{ r: 5, fill: '#0f766e', stroke: '#ffffff', strokeWidth: 1.5 }}
              connectNulls
              isAnimationActive={!disableAnimation}
              animationDuration={480}
            />
            <Line
              type="monotone"
              dataKey="forecastEgfr"
              name="Forecast eGFR"
              stroke="#0284c7"
              strokeWidth={2.5}
              strokeDasharray="6 4"
              dot={{ r: 5, fill: '#0284c7', stroke: '#ffffff', strokeWidth: 1.5 }}
              connectNulls
              isAnimationActive={!disableAnimation}
              animationDuration={520}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </section>
  )
}
