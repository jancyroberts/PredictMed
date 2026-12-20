import type { LucideIcon } from 'lucide-react'

import { StatusBadge, type StatusBadgeTone } from './StatusBadge'

interface SummaryCardProps {
  title: string
  value: string | number
  subtitle: string
  icon: LucideIcon
  accent?: 'teal' | 'sky' | 'amber' | 'rose' | 'slate'
  badge?: {
    label: string
    tone?: StatusBadgeTone
  }
  footnote?: string
}

const ACCENT_ICON_BG: Record<NonNullable<SummaryCardProps['accent']>, string> = {
  teal: 'bg-teal-50 text-[#0F766E] border-teal-200/70',
  sky: 'bg-sky-50 text-[#0369A1] border-sky-200/70',
  amber: 'bg-amber-50 text-amber-700 border-amber-200/70',
  rose: 'bg-rose-50 text-rose-700 border-rose-200/70',
  slate: 'bg-slate-100 text-slate-700 border-slate-200',
}

export function SummaryCard({
  title,
  value,
  subtitle,
  icon: Icon,
  accent = 'teal',
  badge,
  footnote,
}: SummaryCardProps) {
  return (
    <div className="pm-card flex flex-col justify-between p-5 transition-colors hover:border-slate-300">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{title}</p>
          <p className="tabular-nums mt-2 text-2xl font-bold tracking-tight text-slate-900">
            {value}
          </p>
        </div>
        <div
          className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border ${ACCENT_ICON_BG[accent]}`}
          aria-hidden="true"
        >
          <Icon className="h-5 w-5" />
        </div>
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2.5">
        <p className="text-xs text-slate-600">{subtitle}</p>
        {badge && <StatusBadge label={badge.label} tone={badge.tone ?? 'slate'} />}
      </div>
      {footnote && <p className="mt-1.5 text-[11px] text-slate-500">{footnote}</p>}
    </div>
  )
}
