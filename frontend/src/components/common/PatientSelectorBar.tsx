import { Calendar, UserCheck } from 'lucide-react'
import { Link } from 'react-router-dom'

import type { PatientSummary } from '../../types/api'
import { formatDateOnly } from '../../utils/formatters'
import { SearchableMemberSelect } from './SearchableMemberSelect'

interface PatientSelectorBarProps {
  patients: PatientSummary[]
  selectedPatientId: string
  onSelectPatient: (patientId: string) => void
  activeSection: 'profile' | 'timeline' | 'kidney' | 'insurance'
  searchable?: boolean
  cleanPresentation?: boolean
}

export function PatientSelectorBar({
  patients,
  selectedPatientId,
  onSelectPatient,
  activeSection,
  searchable = false,
  cleanPresentation = false,
}: PatientSelectorBarProps) {
  const current = patients.find((p) => p.patient_id === selectedPatientId)

  const links = selectedPatientId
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

  return (
    <div className="pm-card flex min-w-0 flex-col justify-between gap-4 px-4 py-3.5 xl:flex-row xl:items-center">
      <div className="min-w-0 flex-1 space-y-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-2 text-xs font-bold tracking-tight text-[#0B1B34]">
            <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-teal-50 text-[#0F766E] ring-1 ring-teal-200">
              <UserCheck className="h-4 w-4" aria-hidden="true" />
            </span>
            <span>{cleanPresentation ? 'Selected Member' : 'Active Patient'}</span>
          </div>
          {patients.length > 0 && (
            <span className="tabular-nums rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-600">
              {patients.length} Members
            </span>
          )}
        </div>

        <div className="flex min-w-0 flex-col gap-2.5 sm:flex-row sm:flex-wrap sm:items-center">
          {searchable ? (
            <SearchableMemberSelect
              members={patients}
              selectedPatientId={selectedPatientId}
              onSelectPatient={onSelectPatient}
              selectId="patient-selector-member"
              selectAriaLabel="Select patient"
            />
          ) : (
            <select
              aria-label="Select patient"
              value={selectedPatientId}
              onChange={(e) => onSelectPatient(e.target.value)}
              className="rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5 text-sm font-medium text-slate-900 focus:border-[#0F766E] focus:ring-2 focus:ring-[#0F766E]/20 focus:outline-none"
            >
              {patients.map((p) => (
                <option key={p.patient_id} value={p.patient_id}>
                  {p.patient_id} — {p.patient_name}
                </option>
              ))}
            </select>
          )}

          {current && (
            <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-600">
              <span className="font-mono font-semibold text-slate-900">{current.patient_id}</span>
              <span className="text-slate-300" aria-hidden="true">
                •
              </span>
              <span className="font-semibold text-slate-900">{current.patient_name}</span>
              <span className="text-slate-300" aria-hidden="true">
                •
              </span>
              <span>{current.gender || 'Not available'}</span>
              <span className="text-slate-300" aria-hidden="true">
                •
              </span>
              <span className="tabular-nums inline-flex items-center gap-1">
                <Calendar className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                DOB {current.date_of_birth ? formatDateOnly(current.date_of_birth) : 'Not available'}
              </span>
            </div>
          )}
        </div>
      </div>

      {links.length > 0 && (
        <nav
          aria-label="Patient sub-navigation"
          className="flex shrink-0 flex-wrap items-center gap-1.5 sm:flex-nowrap"
        >
          {links.map((item) => {
            const isActive = item.key === activeSection
            return (
              <Link
                key={item.key}
                to={item.to}
                aria-current={isActive ? 'page' : undefined}
                className={`pm-focus-ring rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                  isActive
                    ? 'bg-[#0F766E] text-white shadow-2xs'
                    : 'bg-slate-100 text-slate-700 hover:bg-slate-200 hover:text-slate-900'
                }`}
              >
                {item.label}
              </Link>
            )
          })}
        </nav>
      )}
    </div>
  )
}
