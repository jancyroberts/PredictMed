import { AlertTriangle, Inbox, RefreshCw } from 'lucide-react'

import type { ApiClientError } from '../../services/api'

export function LoadingState({ message = 'Loading live Iceberg lakehouse records...' }: { message?: string }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-8 shadow-xs">
      <div className="flex items-center gap-3 text-slate-600">
        <div className="h-5 w-5 animate-spin rounded-full border-2 border-sky-600 border-t-transparent" />
        <span className="text-sm font-medium">{message}</span>
      </div>
      <div className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="h-16 animate-pulse rounded-lg bg-slate-100" />
        <div className="h-16 animate-pulse rounded-lg bg-slate-100" />
        <div className="h-16 animate-pulse rounded-lg bg-slate-100" />
      </div>
    </div>
  )
}

export function ErrorState({
  error,
  onRetry,
}: {
  error: ApiClientError
  onRetry?: () => void
}) {
  const isNotFound = error.status === 404
  return (
    <div
      role="alert"
      className={`rounded-xl border p-6 shadow-xs ${
        isNotFound
          ? 'border-amber-200 bg-amber-50/70 text-amber-950'
          : 'border-rose-200 bg-rose-50/70 text-rose-950'
      }`}
    >
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div className="flex items-start gap-3">
          <AlertTriangle
            className={`mt-0.5 h-5 w-5 shrink-0 ${
              isNotFound ? 'text-amber-600' : 'text-rose-600'
            }`}
          />
          <div>
            <p className="text-sm font-semibold">
              {isNotFound ? 'Record Not Found (404)' : `API Request Failed (${error.code})`}
            </p>
            <p className="mt-1 text-sm opacity-90">{error.message}</p>
          </div>
        </div>
        {onRetry && !isNotFound && (
          <button
            type="button"
            onClick={onRetry}
            className="inline-flex shrink-0 items-center gap-2 rounded-lg border border-rose-300 bg-white px-3.5 py-2 text-xs font-semibold text-rose-800 shadow-2xs transition hover:bg-rose-50"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Retry Query
          </button>
        )}
      </div>
    </div>
  )
}

export function EmptyState({
  title,
  description,
}: {
  title: string
  description: string
}) {
  return (
    <div className="rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center">
      <Inbox className="mx-auto h-8 w-8 text-slate-400" />
      <h3 className="mt-3 text-sm font-semibold text-slate-800">{title}</h3>
      <p className="mx-auto mt-1 max-w-md text-xs text-slate-500">{description}</p>
    </div>
  )
}
