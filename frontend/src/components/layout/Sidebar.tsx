import {
  Activity,
  ClipboardCheck,
  Clock,
  FileCheck2,
  LayoutDashboard,
  Settings,
  ShieldAlert,
  Users,
  X,
} from 'lucide-react'
import { NavLink } from 'react-router-dom'

interface SidebarProps {
  open: boolean
  onClose: () => void
  selectedPatientId: string
}

export function Sidebar({ open, onClose, selectedPatientId }: SidebarProps) {
  const navItems = [
    { label: 'Overview', to: '/', icon: LayoutDashboard, end: true },
    { label: 'Patient Directory', to: '/patients', icon: Users, end: false },
    {
      label: 'Patient Timeline',
      to: selectedPatientId ? `/patients/${selectedPatientId}/timeline` : '/timeline',
      icon: Clock,
      end: false,
    },
    {
      label: 'Kidney Monitoring',
      to: selectedPatientId ? `/patients/${selectedPatientId}/kidney` : '/kidney',
      icon: Activity,
      end: false,
    },
    { label: 'Clinical Alerts', to: '/alerts', icon: ShieldAlert, end: false },
    {
      label: 'Insurance',
      to: selectedPatientId ? `/patients/${selectedPatientId}/insurance` : '/insurance',
      icon: FileCheck2,
      end: false,
    },
    { label: 'Care Manager Reviews', to: '/reviews', icon: ClipboardCheck, end: false },
    { label: 'Settings', to: '/settings', icon: Settings, end: false },
  ]

  const content = (
    <div className="flex h-full flex-col bg-[#0b1b34] text-slate-100">
      <div className="flex items-start justify-between border-b border-slate-800/80 px-5 py-5">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-gradient-to-br from-sky-500 to-teal-400 font-bold text-slate-950 shadow-sm">
            PM
          </div>
          <div>
            <p className="text-sm font-bold tracking-wider text-white">PREDICTMED</p>
            <p className="mt-0.5 text-[11px] leading-tight text-slate-400">
              Agentic AI for CKD Deterioration Detection
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close navigation menu"
          className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white lg:hidden"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      <nav aria-label="Primary Sidebar Navigation" className="flex-1 space-y-1 px-3 py-4">
        {navItems.map((item) => {
          const Icon = item.icon
          return (
            <NavLink
              key={item.label}
              to={item.to}
              end={item.end}
              onClick={onClose}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-lg px-3.5 py-2.5 text-sm font-medium transition ${
                  isActive
                    ? 'bg-sky-600/20 text-teal-300 ring-1 ring-sky-400/30'
                    : 'text-slate-300 hover:bg-slate-800/70 hover:text-white'
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span>{item.label}</span>
            </NavLink>
          )
        })}
      </nav>

      <div className="border-t border-slate-800/80 px-5 py-4">
        <p className="text-[11px] font-semibold tracking-wider text-slate-400 uppercase">
          Data Source
        </p>
        <p className="mt-1 text-xs text-slate-300">Apache Iceberg • MinIO Lakehouse</p>
        <p className="mt-0.5 text-[11px] text-teal-400/90">Read-Only Clinical Mode</p>
      </div>
    </div>
  )

  return (
    <>
      <aside className="hidden w-64 shrink-0 border-r border-slate-800 lg:block">
        <div className="sticky top-0 h-screen">{content}</div>
      </aside>

      {open && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-slate-950/60 backdrop-blur-xs"
            onClick={onClose}
            aria-hidden="true"
          />
          <aside className="relative z-10 w-72 max-w-[85vw] shadow-2xl">{content}</aside>
        </div>
      )}
    </>
  )
}
