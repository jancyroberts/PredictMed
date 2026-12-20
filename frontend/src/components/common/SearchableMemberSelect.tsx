import { Search, X } from 'lucide-react'
import { type KeyboardEvent, useMemo, useState } from 'react'

import type { PatientSummary } from '../../types/api'

interface SearchableMemberSelectProps {
  members: PatientSummary[]
  selectedPatientId: string
  onSelectPatient: (patientId: string) => void
  disabled?: boolean
  selectId?: string
  selectAriaLabel?: string
  searchAriaLabel?: string
  selectClassName?: string
}

export function SearchableMemberSelect({
  members,
  selectedPatientId,
  onSelectPatient,
  disabled = false,
  selectId = 'operational-member-select',
  selectAriaLabel = 'Select member',
  searchAriaLabel = 'Search member by ID or name',
  selectClassName = '',
}: SearchableMemberSelectProps) {
  const [searchQuery, setSearchQuery] = useState<string>('')

  const filteredMembers = useMemo(() => {
    const q = searchQuery.trim().toLowerCase()
    if (!q) {
      return members
    }
    return members.filter(
      (m) =>
        m.patient_id.toLowerCase().includes(q) ||
        m.patient_name.toLowerCase().includes(q),
    )
  }, [members, searchQuery])

  const selectedInFiltered = filteredMembers.some(
    (m) => m.patient_id === selectedPatientId,
  )
  const selectValue = selectedInFiltered ? selectedPatientId : ''

  const handleSearchKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' && filteredMembers.length === 1) {
      e.preventDefault()
      onSelectPatient(filteredMembers[0].patient_id)
    }
  }

  return (
    <div className="flex min-w-0 flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center">
      <div className="relative min-w-0 sm:w-52">
        <Search
          className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-slate-400"
          aria-hidden="true"
        />
        <input
          type="text"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          onKeyDown={handleSearchKeyDown}
          disabled={disabled || members.length === 0}
          aria-label={searchAriaLabel}
          placeholder="Search ID or name..."
          className="pm-focus-ring w-full rounded-lg border border-slate-300 bg-white py-2 pr-14 pl-8 text-xs font-medium text-slate-900 placeholder:text-slate-400 focus:border-[#0F766E] focus:outline-none disabled:opacity-60"
        />
        <div className="absolute top-1/2 right-2 flex -translate-y-1/2 items-center gap-1">
          {searchQuery.trim() !== '' && (
            <span className="tabular-nums rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-600">
              {filteredMembers.length}
            </span>
          )}
          {searchQuery !== '' && (
            <button
              type="button"
              onClick={() => setSearchQuery('')}
              aria-label="Clear member search"
              className="rounded p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
            >
              <X className="h-3 w-3" aria-hidden="true" />
            </button>
          )}
        </div>
      </div>

      <div className="min-w-0 sm:shrink-0">
        <label htmlFor={selectId} className="sr-only">
          {selectAriaLabel}
        </label>
        <select
          id={selectId}
          aria-label={selectAriaLabel}
          value={selectValue}
          onChange={(e) => {
            if (e.target.value) {
              onSelectPatient(e.target.value)
            }
          }}
          disabled={disabled || members.length === 0}
          className={`pm-focus-ring w-full max-w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-2 text-sm font-semibold text-[#0B1B34] focus:border-[#0F766E] focus:bg-white focus:outline-none disabled:opacity-60 sm:w-auto sm:min-w-[240px] ${selectClassName}`}
        >
          {filteredMembers.length === 0 ? (
            <option value="">No matching members ({members.length} total)</option>
          ) : (
            <>
              {!selectedInFiltered && (
                <option value="" disabled>
                  Select match ({filteredMembers.length} of {members.length})...
                </option>
              )}
              {filteredMembers.map((p) => (
                <option key={p.patient_id} value={p.patient_id}>
                  {p.patient_id} — {p.patient_name}
                </option>
              ))}
            </>
          )}
        </select>
      </div>
    </div>
  )
}
