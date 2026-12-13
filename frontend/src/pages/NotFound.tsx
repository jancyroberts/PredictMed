import { Link } from 'react-router-dom'

import { AppShell } from '../components/layout/AppShell'

export function NotFound() {
  return (
    <AppShell title="Page Not Found" subtitle="The requested dashboard view does not exist">
      <div className="rounded-xl border border-slate-200 bg-white p-10 text-center shadow-xs">
        <p className="font-mono text-3xl font-bold text-sky-700">404</p>
        <h2 className="mt-2 text-lg font-bold text-slate-900">Route Not Found</h2>
        <p className="mt-1 text-xs text-slate-500">
          Use the sidebar navigation or return to the Clinical Cohort Overview.
        </p>
        <Link
          to="/"
          className="mt-5 inline-flex rounded-lg bg-sky-700 px-4 py-2 text-xs font-semibold text-white hover:bg-sky-800"
        >
          Back to Overview
        </Link>
      </div>
    </AppShell>
  )
}
