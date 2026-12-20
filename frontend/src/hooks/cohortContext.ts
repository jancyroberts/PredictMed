import { createContext, useContext } from 'react'

import type { ApiClientError } from '../services/api'
import type { HealthResponse, PatientSummary } from '../types/api'

export interface CohortContextValue {
  patients: PatientSummary[]
  patientsLoading: boolean
  patientsError: ApiClientError | null
  operationalPatients: PatientSummary[]
  operationalLoading: boolean
  operationalError: ApiClientError | null
  health: HealthResponse | null
  healthLoading: boolean
  selectedPatientId: string
  setSelectedPatientId: (id: string) => void
  refreshCohort: () => void
}

export const CohortContext = createContext<CohortContextValue | null>(null)

export function useCohort(): CohortContextValue {
  const ctx = useContext(CohortContext)
  if (!ctx) {
    throw new Error('useCohort must be used within a CohortProvider')
  }
  return ctx
}
