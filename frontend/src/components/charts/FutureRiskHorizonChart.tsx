import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import { formatProbabilityPercent } from '../../utils/riskMapping'

interface FutureRiskHorizonChartProps {
  prob90d: number
  prob180d: number
  screeningThreshold90d: number
  screeningThreshold180d: number
}

interface HorizonBarPoint {
  horizon: string
  probabilityPct: number | null
  labelText: string
  fillColor: string
  modelLabel: string
}

export function FutureRiskHorizonChart({
  prob90d,
  prob180d,
  screeningThreshold90d,
  screeningThreshold180d,
}: FutureRiskHorizonChartProps) {
  const pct90 = Number((prob90d * 100).toFixed(2))
  const pct180 = Number((prob180d * 100).toFixed(2))

  const data: HorizonBarPoint[] = [
    {
      horizon: 'Today (Index)',
      probabilityPct: null,
      labelText: '',
      fillColor: '#94a3b8',
      modelLabel: 'Index date baseline (no future horizon score)',
    },
    {
      horizon: '90 Days',
      probabilityPct: pct90,
      labelText: formatProbabilityPercent(prob90d),
      fillColor: '#0284c7',
      modelLabel: '90-Day Model (XGBoost + Platt)',
    },
    {
      horizon: '180 Days',
      probabilityPct: pct180,
      labelText: formatProbabilityPercent(prob180d),
      fillColor: '#0d9488',
      modelLabel: '180-Day Model (XGBoost + Platt)',
    },
  ]

  const maxObserved = Math.max(pct90, pct180, screeningThreshold180d * 100)
  const yDomainMax = Math.min(100, Math.max(20, Math.ceil((maxObserved + 12) / 10) * 10))

  return (
    <section
      aria-labelledby="future-risk-chart-heading"
      className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-3">
        <div>
          <h3 id="future-risk-chart-heading" className="text-sm font-bold text-slate-900">
            Future CKD Deterioration Risk
          </h3>
          <p className="mt-0.5 text-xs text-slate-500">
            Discrete model-predicted risk at two independent horizons (Today → 90 Days → 180 Days)
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-4 text-[11px] text-slate-600">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-xs bg-slate-400" />
            Today (Index Date)
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-xs bg-sky-600" />
            90-Day Model ({formatProbabilityPercent(prob90d)})
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-xs bg-teal-600" />
            180-Day Model ({formatProbabilityPercent(prob180d)})
          </span>
        </div>
      </div>

      <div className="mt-4 h-64 w-full min-w-0">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 24, right: 24, left: 4, bottom: 8 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
            <XAxis
              dataKey="horizon"
              tick={{ fill: '#334155', fontSize: 12, fontWeight: 600 }}
              axisLine={{ stroke: '#cbd5e1' }}
              tickLine={false}
            />
            <YAxis
              domain={[0, yDomainMax]}
              unit="%"
              tick={{ fill: '#64748b', fontSize: 11 }}
              axisLine={false}
              tickLine={false}
            />
            <Tooltip
              cursor={{ fill: '#f8fafc' }}
              formatter={(value: unknown) => {
                if (typeof value === 'number') {
                  return [`${value.toFixed(2)}%`, 'Predicted Risk']
                }
                return ['Index Baseline', 'Status']
              }}
              contentStyle={{
                borderRadius: '0.5rem',
                borderColor: '#cbd5e1',
                fontSize: '12px',
              }}
            />
            <ReferenceLine
              y={Number((screeningThreshold90d * 100).toFixed(2))}
              stroke="#0284c7"
              strokeDasharray="4 4"
              strokeOpacity={0.6}
            />
            <ReferenceLine
              y={Number((screeningThreshold180d * 100).toFixed(2))}
              stroke="#0d9488"
              strokeDasharray="4 4"
              strokeOpacity={0.6}
            />
            <Bar dataKey="probabilityPct" maxBarSize={72} radius={[6, 6, 0, 0]}>
              {data.map((entry) => (
                <Cell key={entry.horizon} fill={entry.fillColor} />
              ))}
              <LabelList
                dataKey="labelText"
                position="top"
                fill="#0f172a"
                fontSize={12}
                fontWeight={700}
              />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>

      <p className="mt-2 text-[11px] leading-relaxed text-slate-500">
        Horizon-specific predicted probabilities from independent 90-day and 180-day models. Dashed
        reference lines indicate frozen screening thresholds (90d:{' '}
        {formatProbabilityPercent(screeningThreshold90d)}, 180d:{' '}
        {formatProbabilityPercent(screeningThreshold180d)}). Values are not a continuous forecast
        trajectory or measured eGFR.
      </p>
    </section>
  )
}
