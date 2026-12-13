import { Database, Lock, RefreshCw, Server } from 'lucide-react'

import { AppShell } from '../components/layout/AppShell'
import { useCohort } from '../hooks/cohortContext'
import { API_BASE_URL } from '../services/api'

export function Settings() {
  const { health, healthLoading, refreshCohort } = useCohort()

  return (
    <AppShell
      title="Environment & Settings"
      subtitle="Runtime API configuration and read-only lakehouse connection status"
    >
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
          <div className="flex items-center justify-between border-b border-slate-100 pb-3">
            <div className="flex items-center gap-2">
              <Server className="h-4 w-4 text-sky-600" />
              <h2 className="text-sm font-bold text-slate-900">FastAPI Connection</h2>
            </div>
            <button
              type="button"
              onClick={refreshCohort}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Re-check Health
            </button>
          </div>

          <dl className="mt-4 space-y-3 text-xs">
            <div>
              <dt className="font-semibold text-slate-500">Configured API Base URL (`VITE_API_BASE_URL`)</dt>
              <dd className="mt-1 font-mono font-semibold text-slate-900">{API_BASE_URL}</dd>
            </div>
            <div>
              <dt className="font-semibold text-slate-500">Backend `/health` Status</dt>
              <dd className="mt-1 font-semibold text-slate-900">
                {healthLoading
                  ? 'Checking...'
                  : health?.catalog_reachable
                    ? 'ok (Iceberg catalog reachable)'
                    : 'degraded / unreachable'}
              </dd>
            </div>
            <div>
              <dt className="font-semibold text-slate-500">Iceberg Namespace</dt>
              <dd className="mt-1 font-mono text-slate-800">{health?.namespace ?? 'predictmed'}</dd>
            </div>
            <div>
              <dt className="font-semibold text-slate-500">Exposed Tables</dt>
              <dd className="mt-1 flex flex-wrap gap-1.5">
                {(health?.tables_available ?? []).length > 0 ? (
                  health?.tables_available.map((tbl) => (
                    <span
                      key={tbl}
                      className="rounded bg-teal-50 px-2 py-0.5 font-mono text-[11px] font-semibold text-teal-800 ring-1 ring-teal-200"
                    >
                      {tbl}
                    </span>
                  ))
                ) : (
                  <span className="text-slate-400">None reported</span>
                )}
              </dd>
            </div>
          </dl>
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
          <div className="flex items-center gap-2 border-b border-slate-100 pb-3">
            <Lock className="h-4 w-4 text-teal-600" />
            <h2 className="text-sm font-bold text-slate-900">Security &amp; Architecture Boundary</h2>
          </div>

          <ul className="mt-4 space-y-2.5 text-xs text-slate-600">
            <li className="flex items-start gap-2">
              <Database className="mt-0.5 h-4 w-4 shrink-0 text-sky-600" />
              <span>
                Frontend communicates only via FastAPI HTTP `GET` routes; zero MinIO/S3 keys or
                catalog secrets exist in client bundles.
              </span>
            </li>
            <li className="flex items-start gap-2">
              <Database className="mt-0.5 h-4 w-4 shrink-0 text-sky-600" />
              <span>
                CORS is explicitly restricted on FastAPI to configured Vite development origins
                (`http://localhost:5173`, `http://127.0.0.1:5173`).
              </span>
            </li>
            <li className="flex items-start gap-2">
              <Database className="mt-0.5 h-4 w-4 shrink-0 text-sky-600" />
              <span>
                All 20 patient records, clinical timelines, kidney results, and insurance events
                render directly from live Iceberg snapshots without synthetic client fallback rows.
              </span>
            </li>
          </ul>
        </section>
      </div>
    </AppShell>
  )
}
