import type { ReactNode } from 'react'

export type StatusBadgeTone =
  | 'teal'
  | 'sky'
  | 'emerald'
  | 'amber'
  | 'rose'
  | 'slate'

interface StatusBadgeProps {
  label: string
  tone?: StatusBadgeTone
  dot?: boolean
  icon?: ReactNode
  className?: string
}

const TONE_CLASSES: Record<StatusBadgeTone, string> = {
  teal: 'border-teal-200 bg-teal-50 text-teal-800',
  sky: 'border-sky-200 bg-sky-50 text-sky-800',
  emerald: 'border-emerald-200 bg-emerald-50 text-emerald-800',
  amber: 'border-amber-200 bg-amber-50 text-amber-800',
  rose: 'border-rose-200 bg-rose-50 text-rose-800',
  slate: 'border-slate-200 bg-slate-100 text-slate-700',
}

const DOT_CLASSES: Record<StatusBadgeTone, string> = {
  teal: 'bg-teal-600',
  sky: 'bg-sky-600',
  emerald: 'bg-emerald-600',
  amber: 'bg-amber-600',
  rose: 'bg-rose-600',
  slate: 'bg-slate-500',
}

export function StatusBadge({
  label,
  tone = 'slate',
  dot = false,
  icon,
  className = '',
}: StatusBadgeProps) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${TONE_CLASSES[tone]} ${className}`}
    >
      {dot && <span className={`h-1.5 w-1.5 rounded-full ${DOT_CLASSES[tone]}`} aria-hidden="true" />}
      {icon}
      <span>{label}</span>
    </span>
  )
}
