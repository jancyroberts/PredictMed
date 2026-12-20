import { type ReactNode, useState } from 'react'

import { Sidebar } from './Sidebar'
import { Topbar, type BreadcrumbItem } from './Topbar'

interface AppShellProps {
  title: string
  subtitle?: string
  breadcrumbs?: BreadcrumbItem[]
  headerActions?: ReactNode
  hideSystemTelemetry?: boolean
  children: ReactNode
}

export function AppShell({
  title,
  subtitle,
  breadcrumbs,
  headerActions,
  hideSystemTelemetry = false,
  children,
}: AppShellProps) {
  const [menuOpen, setMenuOpen] = useState(false)

  return (
    <div className="flex min-h-screen overflow-x-clip bg-[#F8FAFC] text-slate-900">
      <Sidebar open={menuOpen} onClose={() => setMenuOpen(false)} />
      <div className="flex min-w-0 flex-1 flex-col lg:pl-64">
        <Topbar
          title={title}
          subtitle={subtitle}
          breadcrumbs={breadcrumbs}
          headerActions={headerActions}
          hideSystemTelemetry={hideSystemTelemetry}
          onOpenMenu={() => setMenuOpen(true)}
        />
        <main className="min-w-0 flex-1 px-4 py-6 sm:px-6 lg:px-8">
          <div className="mx-auto w-full min-w-0 max-w-7xl">{children}</div>
        </main>
      </div>
    </div>
  )
}
