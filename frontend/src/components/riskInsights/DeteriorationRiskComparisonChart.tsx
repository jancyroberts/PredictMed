import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import type { UserRiskCategory } from '../../types/api'
import { formatProbabilityPercent } from '../../utils/riskMapping'
import { usePrefersReducedMotion } from './useRiskInsightsAnimations'

interface DeteriorationRiskComparisonChartProps {
  prob90d: number
  prob180d: number
  category90d: UserRiskCategory
  category180d: UserRiskCategory
}

interface ComparisonBarDatum {
  horizon: string
  probabilityPct: number
  labelText: string
  fillColor: string
  riskCategory: UserRiskCategory
  summary: string
}

function formatCategoryLabel(category: UserRiskCategory): string {
  switch (category) {
    case 'HIGH':
      return 'High'
    case 'MEDIUM':
      return 'Medium'
    case 'LOW':
    default:
      return 'Low'
  }
}

export function DeteriorationRiskComparisonChart({
  prob90d,
  prob180d,
  category90d,
  category180d,
}: DeteriorationRiskComparisonChartProps) {
  const prefersReduced = usePrefersReducedMotion()
  const pct90 = Number((prob90d * 100).toFixed(2))
  const pct180 = Number((prob180d * 100).toFixed(2))

  const data: ComparisonBarDatum[] = [
    {
      horizon: '90-Day Horizon',
      probabilityPct: pct90,
      labelText: formatProbabilityPercent(prob90d),
      fillColor: '#0369A1',
      riskCategory: category90d,
      summary: 'Independent 90-day deterioration risk estimate',
    },
    {
      horizon: '180-Day Horizon',
      probabilityPct: pct180,
      labelText: formatProbabilityPercent(prob180d),
      fillColor: '#0F766E',
      riskCategory: category180d,
      summary: 'Independent 180-day deterioration risk estimate',
    },
  ]

  const maxObserved = Math.max(pct90, pct180)
  const yDomainMax = Math.min(100, Math.max(25, Math.ceil((maxObserved + 14) / 10) * 10))

  return (
    <div className="pm-cri-card-hover rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-3.5">
        <div>
          <h3 className="text-sm font-bold text-[#0B1B34]">CKD Deterioration Risk Comparison</h3>
          <p className="mt-0.5 text-xs text-slate-600">
            Estimated probability across two separate 90-day and 180-day outlook windows
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-4 text-xs text-slate-700">
          <span className="inline-flex items-center gap-1.5 font-medium">
            <span className="h-2.5 w-2.5 rounded-xs bg-[#0369A1]" aria-hidden="true" />
            90-Day Risk ({formatProbabilityPercent(prob90d)})
          </span>
          <span className="inline-flex items-center gap-1.5 font-medium">
            <span className="h-2.5 w-2.5 rounded-xs bg-[#0F766E]" aria-hidden="true" />
            180-Day Risk ({formatProbabilityPercent(prob180d)})
          </span>
        </div>
      </div>

      <div className="mt-4 h-64 w-full min-w-0">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 24, right: 24, left: 4, bottom: 8 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
            <XAxis
              dataKey="horizon"
              tick={{ fill: '#0B1B34', fontSize: 12, fontWeight: 600 }}
              axisLine={{ stroke: '#CBD5E1' }}
              tickLine={false}
            />
            <YAxis
              domain={[0, yDomainMax]}
              unit="%"
              tick={{ fill: '#64748B', fontSize: 11 }}
              axisLine={false}
              tickLine={false}
            />
            <Tooltip
              cursor={{ fill: '#F8FAFC' }}
              formatter={(value: unknown, _name: unknown, item: { payload?: ComparisonBarDatum }) => {
                const datum = item?.payload
                const numText =
                  typeof value === 'number' ? `${value.toFixed(2)}%` : String(value ?? 'N/A')
                const catText = datum ? ` (${formatCategoryLabel(datum.riskCategory)} risk)` : ''
                return [`${numText}${catText}`, 'Estimated Risk']
              }}
              labelFormatter={(_label: unknown, payload) => {
                const datum = payload?.[0]?.payload as ComparisonBarDatum | undefined
                return datum ? `${datum.horizon} — ${datum.summary}` : String(_label ?? '')
              }}
              contentStyle={{
                borderRadius: '0.75rem',
                borderColor: '#CBD5E1',
                fontSize: '12px',
              }}
            />
            <Bar
              dataKey="probabilityPct"
              maxBarSize={84}
              radius={[8, 8, 0, 0]}
              isAnimationActive={!prefersReduced}
              animationDuration={460}
            >
              {data.map((entry) => (
                <Cell key={entry.horizon} fill={entry.fillColor} />
              ))}
              <LabelList
                dataKey="labelText"
                position="top"
                fill="#0B1B34"
                fontSize={12}
                fontWeight={700}
              />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>

      <p className="mt-2.5 text-[11px] leading-relaxed text-slate-500">
        These values are produced by separate 90-day and 180-day risk models and do not represent a
        continuous measured progression curve over time.
      </p>
    </div>
  )
}
