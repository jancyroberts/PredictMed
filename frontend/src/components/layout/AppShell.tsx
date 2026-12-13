import { useState, type ReactNode } from 'react'

import { useCohort } from '../../hooks/cohortContext'
import { Sidebar } from './Sidebar'
import { Topbar } from './Topbar'

interface AppShellProps {
  title: string
  subtitle: string
  children: ReactNode
}

export function AppShell({ title, subtitle, children }: AppShellProps) {
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const { health, healthLoading, selectedPatientId } = useCohort()

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900">
      <Sidebar
        open={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
        selectedPatientId={selectedPatientId}
      />
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar
          title={title}
          subtitle={subtitle}
          health={health}
          healthLoading={healthLoading}
          onOpenMenu={() => setSidebarOpen(true)}
        />
        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:px-8">
          {children}
        </main>
      </div>
    </div>
  )
}
