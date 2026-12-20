import type { ReactNode } from 'react'

interface SectionHeaderProps {
  title: string
  description?: string
  badge?: ReactNode
  action?: ReactNode
}

export function SectionHeader({ title, description, badge, action }: SectionHeaderProps) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-200 px-5 py-4">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-base font-semibold text-slate-900">{title}</h2>
          {badge}
        </div>
        {description && <p className="mt-0.5 text-xs text-slate-600">{description}</p>}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  )
}
