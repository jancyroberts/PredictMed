import { Calendar, UserCheck } from 'lucide-react'
import { Link } from 'react-router-dom'

import type { PatientSummary } from '../../types/api'
import { formatDateOnly } from '../../utils/formatters'
import { SearchableMemberSelect } from '../common/SearchableMemberSelect'

interface SelectedMemberCardProps {
  patients: PatientSummary[]
  selectedPatientId: string
  onSelectPatient: (patientId: string) => void
  loading?: boolean
}

export function SelectedMemberCard({
  patients,
  selectedPatientId,
  onSelectPatient,
  loading = false,
}: SelectedMemberCardProps) {
  const current = patients.find((p) => p.patient_id === selectedPatientId)

  const navItems = selectedPatientId
    ? [
        { key: 'profile', label: 'Profile', to: `/patients/${encodeURIComponent(selectedPatientId)}` },
        {
          key: 'timeline',
          label: 'Timeline',
          to: `/patients/${encodeURIComponent(selectedPatientId)}/timeline`,
        },
        {
          key: 'kidney',
          label: 'Kidney Health',
          to: `/patients/${encodeURIComponent(selectedPatientId)}/kidney`,
        },
        {
          key: 'insurance',
          label: 'Insurance',
          to: `/patients/${encodeURIComponent(selectedPatientId)}/insurance`,
        },
      ]
    : []

  if (loading && patients.length === 0) {
    return (
      <section
        aria-label="Selected Member loading"
        className="pm-card p-5"
        aria-busy="true"
      >
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div className="space-y-2.5">
            <div className="pm-kh-skeleton h-4 w-32 rounded" />
            <div className="pm-kh-skeleton h-9 w-64 rounded-lg" />
            <div className="pm-kh-skeleton h-3.5 w-72 rounded" />
          </div>
          <div className="flex gap-2">
            <div className="pm-kh-skeleton h-8 w-20 rounded-lg" />
            <div className="pm-kh-skeleton h-8 w-20 rounded-lg" />
            <div className="pm-kh-skeleton h-8 w-28 rounded-lg" />
            <div className="pm-kh-skeleton h-8 w-24 rounded-lg" />
          </div>
        </div>
      </section>
    )
  }

  return (
    <section
      aria-label="Selected Member"
      className="pm-kh-section pm-kh-stagger-1 pm-card min-w-0 p-5"
    >
      <div className="flex min-w-0 flex-col gap-4 xl:flex-row xl:items-center xl:justify-between">
        <div className="min-w-0 flex-1 space-y-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-teal-50 text-[#0F766E] ring-1 ring-teal-200">
              <UserCheck className="h-4 w-4" aria-hidden="true" />
            </span>
            <h2 className="text-sm font-bold tracking-tight text-[#0B1B34]">
              Selected Member
            </h2>
            {patients.length > 0 && (
              <span className="tabular-nums rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-600">
                {patients.length} Members
              </span>
            )}
          </div>

          <SearchableMemberSelect
            members={patients}
            selectedPatientId={selectedPatientId}
            onSelectPatient={onSelectPatient}
            selectId="kidney-member-select"
            selectAriaLabel="Select member"
            selectClassName="pm-kh-select"
          />

          {current ? (
            <dl className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1.5 text-xs text-slate-600">
              <div className="inline-flex items-center gap-1.5">
                <dt className="font-medium text-slate-500">ID:</dt>
                <dd className="font-mono font-semibold text-slate-900">{current.patient_id}</dd>
              </div>
              <span className="text-slate-300" aria-hidden="true">
                •
              </span>
              <div className="inline-flex items-center gap-1.5">
                <dt className="font-medium text-slate-500">Name:</dt>
                <dd className="font-semibold text-slate-900">{current.patient_name}</dd>
              </div>
              <span className="text-slate-300" aria-hidden="true">
                •
              </span>
              <div className="inline-flex items-center gap-1.5">
                <dt className="font-medium text-slate-500">Gender:</dt>
                <dd className="font-medium text-slate-800">{current.gender || 'Not available'}</dd>
              </div>
              <span className="text-slate-300" aria-hidden="true">
                •
              </span>
              <div className="inline-flex items-center gap-1.5">
                <Calendar className="h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true" />
                <dt className="font-medium text-slate-500">DOB:</dt>
                <dd className="tabular-nums font-medium text-slate-800">
                  {current.date_of_birth ? formatDateOnly(current.date_of_birth) : 'Not available'}
                </dd>
              </div>
            </dl>
          ) : selectedPatientId ? (
            <span className="font-mono text-xs font-semibold text-slate-700">
              Member ID: {selectedPatientId}
            </span>
          ) : null}
        </div>

        {navItems.length > 0 && (
          <nav
            aria-label="Member sections"
            className="flex shrink-0 flex-wrap items-center gap-1.5 sm:flex-nowrap"
          >
            {navItems.map((item) => {
              const isActive = item.key === 'kidney'
              if (isActive) {
                return (
                  <span
                    key={item.key}
                    aria-current="page"
                    className="pm-kh-nav-link rounded-lg bg-[#0F766E] px-3 py-1.5 text-xs font-semibold text-white shadow-2xs"
                  >
                    {item.label}
                  </span>
                )
              }
              return (
                <Link
                  key={item.key}
                  to={item.to}
                  className="pm-kh-nav-link pm-focus-ring rounded-lg bg-slate-100 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-200 hover:text-slate-900"
                >
                  {item.label}
                </Link>
              )
            })}
          </nav>
        )}
      </div>
    </section>
  )
}
