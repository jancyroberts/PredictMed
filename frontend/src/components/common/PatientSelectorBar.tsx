import { Link } from 'react-router-dom'
import { UserCheck } from 'lucide-react'

import type { PatientSummary } from '../../types/api'

interface PatientSelectorBarProps {
  patients: PatientSummary[]
  selectedPatientId: string
  onSelectPatient: (patientId: string) => void
  activeSection: 'profile' | 'timeline' | 'kidney' | 'insurance'
}

export function PatientSelectorBar({
  patients,
  selectedPatientId,
  onSelectPatient,
  activeSection,
}: PatientSelectorBarProps) {
  const current = patients.find((p) => p.patient_id === selectedPatientId)

  const links = selectedPatientId
    ? [
        { key: 'profile', label: 'Profile', to: `/patients/${selectedPatientId}` },
        { key: 'timeline', label: 'Timeline', to: `/patients/${selectedPatientId}/timeline` },
        { key: 'kidney', label: 'Kidney Labs', to: `/patients/${selectedPatientId}/kidney` },
        { key: 'insurance', label: 'Insurance', to: `/patients/${selectedPatientId}/insurance` },
      ]
    : []

  return (
    <div className="flex flex-col justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-xs lg:flex-row lg:items-center">
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex items-center gap-2 text-xs font-semibold tracking-wide text-slate-500 uppercase">
          <UserCheck className="h-4 w-4 text-teal-600" />
          <span>Active Patient</span>
        </div>
        <select
          aria-label="Select patient"
          value={selectedPatientId}
          onChange={(e) => onSelectPatient(e.target.value)}
          className="rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5 text-sm font-medium text-slate-900 focus:border-sky-600 focus:ring-2 focus:ring-sky-600/20 focus:outline-none"
        >
          {patients.map((p) => (
            <option key={p.patient_id} value={p.patient_id}>
              {p.patient_id} — {p.patient_name}
            </option>
          ))}
        </select>
        {current && (
          <span className="text-xs text-slate-500">
            {current.gender} • DOB {current.date_of_birth} •{' '}
            <span className="tabular-nums font-medium text-slate-700">
              {current.clinical_event_count} clinical
            </span>{' '}
            /{' '}
            <span className="tabular-nums font-medium text-slate-700">
              {current.insurance_event_count} insurance
            </span>
          </span>
        )}
      </div>

      {links.length > 0 && (
        <nav aria-label="Patient sub-navigation" className="flex flex-wrap gap-1.5">
          {links.map((item) => {
            const isActive = item.key === activeSection
            return (
              <Link
                key={item.key}
                to={item.to}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                  isActive
                    ? 'bg-sky-700 text-white shadow-2xs'
                    : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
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
