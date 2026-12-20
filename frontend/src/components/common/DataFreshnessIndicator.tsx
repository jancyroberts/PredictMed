import { RefreshCw } from 'lucide-react'

interface DataFreshnessIndicatorProps {
  lastUpdated: Date | null
  refreshing?: boolean
  onRefresh?: () => void
  sourceLabel?: string
}

export function DataFreshnessIndicator({
  lastUpdated,
  refreshing = false,
  onRefresh,
  sourceLabel = 'Live API snapshot',
}: DataFreshnessIndicatorProps) {
  const formattedTime = lastUpdated
    ? lastUpdated.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
    : 'Pending'

  return (
    <div className="inline-flex flex-wrap items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-600 shadow-2xs">
      <span className="font-medium text-slate-700">{sourceLabel}</span>
      <span className="text-slate-300" aria-hidden="true">
        •
      </span>
      <span className="tabular-nums text-slate-500">Updated {formattedTime}</span>
      {onRefresh && (
        <button
          type="button"
          onClick={onRefresh}
          disabled={refreshing}
          className="pm-focus-ring inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-xs font-medium text-[#0F766E] hover:bg-teal-50 disabled:opacity-50"
        >
          <RefreshCw className={`h-3 w-3 ${refreshing ? 'animate-spin' : ''}`} />
          <span>{refreshing ? 'Refreshing' : 'Refresh'}</span>
        </button>
      )}
    </div>
  )
}
