import { useCallback, useEffect, useReducer, useState, type ReactNode } from 'react'

import { toApiClientError, type ApiClientError } from '../services/api'
import { fetchOperationalCohortPatients } from '../services/operationalCohortService'
import { fetchHealth, fetchPatients } from '../services/patientService'
import type { HealthResponse, PatientSummary } from '../types/api'
import { CohortContext } from './cohortContext'

interface CohortFetchState {
  patients: PatientSummary[]
  patientsLoading: boolean
  patientsError: ApiClientError | null
  operationalPatients: PatientSummary[]
  operationalLoading: boolean
  operationalError: ApiClientError | null
  health: HealthResponse | null
  healthLoading: boolean
}

type CohortAction =
  | { type: 'start' }
  | { type: 'health_ok'; payload: HealthResponse }
  | { type: 'health_err' }
  | { type: 'patients_ok'; payload: PatientSummary[] }
  | { type: 'patients_err'; error: ApiClientError }
  | { type: 'operational_ok'; payload: PatientSummary[] }
  | { type: 'operational_err'; error: ApiClientError }

function cohortReducer(state: CohortFetchState, action: CohortAction): CohortFetchState {
  switch (action.type) {
    case 'start':
      return {
        ...state,
        patientsLoading: true,
        operationalLoading: true,
        healthLoading: true,
        patientsError: null,
        operationalError: null,
      }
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
    case 'operational_ok':
      return { ...state, operationalPatients: action.payload, operationalLoading: false }
    case 'operational_err':
      return { ...state, operationalError: action.error, operationalLoading: false }
  }
}

export function CohortProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(cohortReducer, {
    patients: [],
    patientsLoading: true,
    patientsError: null,
    operationalPatients: [],
    operationalLoading: true,
    operationalError: null,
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
        if (!controller.signal.aborted && res?.patients) {
          dispatch({ type: 'patients_ok', payload: res.patients })
          setSelectedPatientId((prev) => {
            if (prev) {
              return prev
            }
            const preferred = res.patients.find((p) => p.patient_id === 'HP00037')
            return preferred?.patient_id ?? res.patients[0]?.patient_id ?? ''
          })
        } else if (!controller.signal.aborted) {
          dispatch({ type: 'patients_ok', payload: [] })
        }
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          dispatch({ type: 'patients_err', error: toApiClientError(err) })
        }
      })

    const opFetcher =
      typeof fetchOperationalCohortPatients === 'function'
        ? fetchOperationalCohortPatients({ limit: 100, offset: 0 }, controller.signal)
        : null

    if (opFetcher) {
      opFetcher
        .then((res) => {
          if (!controller.signal.aborted && res?.patients) {
            dispatch({ type: 'operational_ok', payload: res.patients })
            setSelectedPatientId((prev) => {
              if (prev && res.patients.some((p) => p.patient_id === prev)) {
                return prev
              }
              return res.patients[0]?.patient_id ?? prev
            })
          } else if (!controller.signal.aborted) {
            dispatch({ type: 'operational_ok', payload: [] })
          }
        })
        .catch((err) => {
          if (!controller.signal.aborted) {
            dispatch({ type: 'operational_err', error: toApiClientError(err) })
          }
        })
    } else {
      dispatch({ type: 'operational_ok', payload: [] })
    }

    return () => controller.abort()
  }, [reloadTick])

  return (
    <CohortContext.Provider
      value={{
        patients: state.patients,
        patientsLoading: state.patientsLoading,
        patientsError: state.patientsError,
        operationalPatients: state.operationalPatients,
        operationalLoading: state.operationalLoading,
        operationalError: state.operationalError,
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
