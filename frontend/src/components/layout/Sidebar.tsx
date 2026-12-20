import {
  Activity,
  AlertTriangle,
  Clock,
  FileCheck2,
  HeartPulse,
  LayoutDashboard,
  ShieldCheck,
  Users,
  X,
} from 'lucide-react'
import { NavLink, useLocation } from 'react-router-dom'

import { useCohort } from '../../hooks/cohortContext'

interface SidebarProps {
  open: boolean
  onClose: () => void
}

interface NavDestination {
  to: string
  label: string
  icon: typeof LayoutDashboard
  matchPrefixes?: string[]
  section: 'clinical' | 'ai' | 'platform'
}

const NAV_DESTINATIONS: NavDestination[] = [
  { to: '/', label: 'Overview', icon: LayoutDashboard, section: 'clinical' },
  {
    to: '/patients',
    label: 'Patients',
    icon: Users,
    matchPrefixes: ['/patients'],
    section: 'clinical',
  },
  {
    to: '/kidney-health',
    label: 'Kidney Health',
    icon: HeartPulse,
    matchPrefixes: ['/kidney-health', '/kidney'],
    section: 'clinical',
  },
  {
    to: '/timeline',
    label: 'Timeline',
    icon: Clock,
    matchPrefixes: ['/timeline'],
    section: 'clinical',
  },
  {
    to: '/insurance',
    label: 'Insurance',
    icon: FileCheck2,
    matchPrefixes: ['/insurance'],
    section: 'clinical',
  },
  {
    to: '/ckd-risk-insights',
    label: 'CKD Risk & Insights',
    icon: ShieldCheck,
    matchPrefixes: ['/ckd-risk-insights', '/risk-assessment', '/ai-insights'],
    section: 'ai',
  },
  {
    to: '/alerts',
    label: 'Alerts',
    icon: AlertTriangle,
    matchPrefixes: ['/alerts'],
    section: 'platform',
  },
]

const SECTION_LABELS: Record<NavDestination['section'], string> = {
  clinical: 'Clinical Monitoring',
  ai: 'AI Risk & Intelligence',
  platform: 'Governance & Operations',
}

function isRouteActive(pathname: string, item: NavDestination): boolean {
  if (item.to === '/') {
    return pathname === '/'
  }
  if (item.to === '/patients') {
    return (
      pathname === '/patients' ||
      (pathname.startsWith('/patients/') &&
        !pathname.endsWith('/timeline') &&
        !pathname.endsWith('/insurance') &&
        !pathname.endsWith('/kidney'))
    )
  }
  if (pathname === item.to || pathname.startsWith(`${item.to}/`)) {
    return true
  }
  if (item.matchPrefixes) {
    return item.matchPrefixes.some(
      (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`) || pathname.endsWith(prefix),
    )
  }
  return false
}

export function Sidebar({ open, onClose }: SidebarProps) {
  const location = useLocation()
  const { selectedPatientId } = useCohort()
  const sections: NavDestination['section'][] = ['clinical', 'ai', 'platform']

  function resolveDestinationPath(item: NavDestination): string {
    if (selectedPatientId && item.to === '/timeline') {
      return `/patients/${encodeURIComponent(selectedPatientId)}/timeline`
    }
    if (selectedPatientId && item.to === '/insurance') {
      return `/patients/${encodeURIComponent(selectedPatientId)}/insurance`
    }
    return item.to
  }

  return (
    <>
      {open && (
        <div
          className="fixed inset-0 z-30 bg-slate-900/50 backdrop-blur-[1px] lg:hidden"
          onClick={onClose}
          aria-hidden="true"
        />
      )}
      <aside
        aria-label="Primary navigation"
        className={`fixed inset-y-0 left-0 z-40 flex h-dvh w-64 shrink-0 flex-col bg-[#0B1B34] text-slate-100 transition-transform duration-200 motion-reduce:transition-none lg:translate-x-0 ${
          open ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex items-center justify-between border-b border-white/10 px-5 py-4">
          <NavLink
            to="/"
            onClick={onClose}
            className="pm-focus-ring flex items-center gap-2.5 rounded-md"
          >
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#0F766E] text-white shadow-xs">
              <Activity className="h-5 w-5" />
            </div>
            <div>
              <div className="text-sm font-semibold tracking-tight text-white">PredictMed</div>
              <div className="text-[11px] font-medium text-teal-200/90">
                CKD Decision Support
              </div>
            </div>
          </NavLink>
          <button
            type="button"
            onClick={onClose}
            className="pm-focus-ring rounded-md p-1.5 text-slate-300 hover:bg-white/10 hover:text-white lg:hidden"
            aria-label="Close navigation menu"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-4">
          {sections.map((section) => {
            const items = NAV_DESTINATIONS.filter((item) => item.section === section)
            return (
              <div key={section} className="space-y-1">
                <div className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                  {SECTION_LABELS[section]}
                </div>
                {items.map((item) => {
                  const Icon = item.icon
                  const active = isRouteActive(location.pathname, item)
                  const targetTo = resolveDestinationPath(item)
                  return (
                    <NavLink
                      key={item.to}
                      to={targetTo}
                      end={item.to === '/'}
                      onClick={onClose}
                      className={() =>
                        `pm-focus-ring flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-all duration-200 motion-reduce:transition-none ${
                          active
                            ? 'bg-[#0F766E] text-white shadow-xs'
                            : 'text-slate-300 hover:bg-[#13294B] hover:text-white'
                        }`
                      }
                    >
                      <Icon
                        className={`h-4 w-4 shrink-0 ${active ? 'text-teal-100' : 'text-slate-400'}`}
                      />
                      <span className="truncate">{item.label}</span>
                    </NavLink>
                  )
                })}
              </div>
            )
          })}
        </nav>

        <div className="border-t border-white/10 px-4 py-3.5 text-xs">
          <div className="rounded-lg border border-white/10 bg-white/5 px-3 py-2.5">
            <div className="flex items-center justify-between text-[11px] font-semibold text-teal-200">
              <span>Virtusa Season 6</span>
              <span className="rounded bg-white/10 px-1.5 py-0.5 text-[10px] text-slate-200">
                v1.1
              </span>
            </div>
            <div className="mt-1 text-[11px] text-slate-300">
              Synthetic CKD validation telemetry
            </div>
          </div>
        </div>
      </aside>
    </>
  )
}
