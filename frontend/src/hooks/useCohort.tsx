import { useCallback, useEffect, useReducer, useState, type ReactNode } from 'react'

import { toApiClientError, type ApiClientError } from '../services/api'
import { fetchHealth, fetchPatients } from '../services/patientService'
import type { HealthResponse, PatientSummary } from '../types/api'
import { CohortContext } from './cohortContext'

interface CohortFetchState {
  patients: PatientSummary[]
  patientsLoading: boolean
  patientsError: ApiClientError | null
  health: HealthResponse | null
  healthLoading: boolean
}

type CohortAction =
  | { type: 'start' }
  | { type: 'health_ok'; payload: HealthResponse }
  | { type: 'health_err' }
  | { type: 'patients_ok'; payload: PatientSummary[] }
  | { type: 'patients_err'; error: ApiClientError }

function cohortReducer(state: CohortFetchState, action: CohortAction): CohortFetchState {
  switch (action.type) {
    case 'start':
      return { ...state, patientsLoading: true, healthLoading: true, patientsError: null }
    case 'health_ok':
      return { ...state, health: action.payload, healthLoading: false }
    case 'health_err':
      return {
        ...state,
        health: {
          status: 'degraded',
          catalog_reachable: false,
          namespace: 'predictmed',
          tables_available: [],
        },
        healthLoading: false,
      }
    case 'patients_ok':
      return { ...state, patients: action.payload, patientsLoading: false }
    case 'patients_err':
      return { ...state, patientsError: action.error, patientsLoading: false }
  }
}

export function CohortProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(cohortReducer, {
    patients: [],
    patientsLoading: true,
    patientsError: null,
    health: null,
    healthLoading: true,
  })
  const [selectedPatientId, setSelectedPatientId] = useState<string>('')
  const [reloadTick, setReloadTick] = useState<number>(0)

  const refreshCohort = useCallback(() => {
    setReloadTick((prev) => prev + 1)
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    dispatch({ type: 'start' })

    fetchHealth(controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) {
          dispatch({ type: 'health_ok', payload: res })
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          dispatch({ type: 'health_err' })
        }
      })

    fetchPatients({ limit: 200, offset: 0 }, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) {
          dispatch({ type: 'patients_ok', payload: res.patients })
          setSelectedPatientId((prev) => {
            if (prev && res.patients.some((p) => p.patient_id === prev)) {
              return prev
            }
            const preferred = res.patients.find((p) => p.patient_id === 'HP00037')
            return preferred?.patient_id ?? res.patients[0]?.patient_id ?? ''
          })
        }
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          dispatch({ type: 'patients_err', error: toApiClientError(err) })
        }
      })

    return () => controller.abort()
  }, [reloadTick])

  return (
    <CohortContext.Provider
      value={{
        patients: state.patients,
        patientsLoading: state.patientsLoading,
        patientsError: state.patientsError,
        health: state.health,
        healthLoading: state.healthLoading,
        selectedPatientId,
        setSelectedPatientId,
        refreshCohort,
      }}
    >
      {children}
    </CohortContext.Provider>
  )
}
