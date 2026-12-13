import { Database, Menu } from 'lucide-react'

import type { HealthResponse } from '../../types/api'

interface TopbarProps {
  title: string
  subtitle: string
  health: HealthResponse | null
  healthLoading: boolean
  onOpenMenu: () => void
}

export function Topbar({
  title,
  subtitle,
  health,
  healthLoading,
  onOpenMenu,
}: TopbarProps) {
  const isOk = health?.status === 'ok' && health.catalog_reachable

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur-xs">
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3.5 sm:px-6 lg:px-8">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onOpenMenu}
            aria-label="Open navigation menu"
            className="rounded-lg border border-slate-200 p-2 text-slate-700 hover:bg-slate-100 lg:hidden"
          >
            <Menu className="h-5 w-5" />
          </button>
          <div>
            <h1 className="text-lg font-bold tracking-tight text-slate-900">{title}</h1>
            <p className="text-xs text-slate-500">{subtitle}</p>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <div
            className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium ${
              healthLoading
                ? 'border-slate-200 bg-slate-50 text-slate-600'
                : isOk
                  ? 'border-teal-200 bg-teal-50 text-teal-800'
                  : 'border-rose-200 bg-rose-50 text-rose-800'
            }`}
          >
            <Database className="h-3.5 w-3.5" />
            <span
              className={`h-2 w-2 rounded-full ${
                healthLoading ? 'bg-slate-400' : isOk ? 'bg-teal-500' : 'bg-rose-500'
              }`}
            />
            <span>
              {healthLoading
                ? 'Checking Catalog...'
                : isOk
                  ? `Iceberg Connected (${health.tables_available.length} tables)`
                  : 'Iceberg Catalog Degraded'}
            </span>
          </div>
        </div>
      </div>
    </header>
  )
}
