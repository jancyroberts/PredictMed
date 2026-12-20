import { ChevronRight, Database, Menu } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link, useLocation } from 'react-router-dom'

import { useCohort } from '../../hooks/cohortContext'
import { GovernanceNotice } from '../common/GovernanceNotice'
import { StatusBadge } from '../common/StatusBadge'

export interface BreadcrumbItem {
  label: string
  to?: string
}

interface TopbarProps {
  title: string
  subtitle?: string
  breadcrumbs?: BreadcrumbItem[]
  headerActions?: ReactNode
  hideSystemTelemetry?: boolean
  onOpenMenu: () => void
}

const ROUTE_BREADCRUMB_MAP: Record<string, string> = {
  patients: 'Patients',
  'kidney-health': 'Kidney Health',
  kidney: 'Kidney Health',
  'ckd-risk-insights': 'CKD Risk & Insights',
  'risk-assessment': 'CKD Risk & Insights',
  'ai-insights': 'CKD Risk & Insights',
  'agent-activity': 'Agent Activity',
  alerts: 'Alerts',
  about: 'About PredictMed',
  timeline: 'Patient Timeline',
  insurance: 'Insurance',
  reviews: 'Care Manager Reviews',
  settings: 'Settings',
}

function buildDefaultBreadcrumbs(pathname: string, title: string): BreadcrumbItem[] {
  if (pathname === '/') {
    return [{ label: 'Overview' }]
  }
  const segments = pathname.split('/').filter(Boolean)
  const items: BreadcrumbItem[] = [{ label: 'Overview', to: '/' }]
  segments.forEach((seg, index) => {
    const label = ROUTE_BREADCRUMB_MAP[seg] ?? seg
    const isLast = index === segments.length - 1
    const path = `/${segments.slice(0, index + 1).join('/')}`
    items.push({ label, to: isLast ? undefined : path })
  })
  if (items.length === 1) {
    items.push({ label: title })
  }
  return items
}

export function Topbar({
  title,
  subtitle,
  breadcrumbs,
  headerActions,
  hideSystemTelemetry = false,
  onOpenMenu,
}: TopbarProps) {
  const { health, healthLoading } = useCohort()
  const location = useLocation()
  const catalogOk = health?.status === 'ok' && health.catalog_reachable
  const resolvedBreadcrumbs =
    breadcrumbs ?? buildDefaultBreadcrumbs(location.pathname, title)

  return (
    <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/95 backdrop-blur-xs">
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6 lg:px-8">
        <div className="flex min-w-0 items-start gap-3">
          <button
            type="button"
            onClick={onOpenMenu}
            className="pm-focus-ring mt-0.5 rounded-lg border border-slate-200 p-2 text-slate-600 hover:bg-slate-50 lg:hidden"
            aria-label="Open navigation menu"
          >
            <Menu className="h-5 w-5" />
          </button>
          <div className="min-w-0">
            <nav aria-label="Breadcrumb" className="mb-0.5 flex items-center gap-1 text-xs text-slate-500">
              {resolvedBreadcrumbs.map((crumb, index) => (
                <span key={`${crumb.label}-${index}`} className="inline-flex items-center gap-1">
                  {index > 0 && <ChevronRight className="h-3 w-3 text-slate-400" aria-hidden="true" />}
                  {crumb.to ? (
                    <Link
                      to={crumb.to}
                      className="pm-focus-ring rounded font-medium text-slate-600 hover:text-[#0F766E]"
                    >
                      {crumb.label}
                    </Link>
                  ) : (
                    <span className="font-medium text-slate-700">{crumb.label}</span>
                  )}
                </span>
              ))}
            </nav>
            <h1 className="truncate text-lg font-semibold tracking-tight text-slate-900 sm:text-xl">
              {title}
            </h1>
            {subtitle && (
              <p className="truncate text-xs text-slate-600">{subtitle}</p>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {headerActions}
          {!hideSystemTelemetry && (
            <>
              <GovernanceNotice compact />
              {healthLoading ? (
                <StatusBadge label="Checking Backend" tone="slate" dot />
              ) : (
                <StatusBadge
                  label={catalogOk ? 'Backend & Iceberg Online' : 'Backend Degraded'}
                  tone={catalogOk ? 'emerald' : 'amber'}
                  dot
                  icon={<Database className="h-3 w-3" aria-hidden="true" />}
                />
              )}
            </>
          )}
        </div>
      </div>
    </header>
  )
}
