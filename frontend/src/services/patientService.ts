import type {
  ClinicalTimelineResponse,
  HealthResponse,
  InsuranceResponse,
  KidneyObservationsResponse,
  PatientDetailResponse,
  PatientListResponse,
} from '../types/api'
import { apiClient, toApiClientError } from './api'
import { fetchOperationalCohortPatients } from './operationalCohortService'

export { fetchOperationalCohortPatients }

export interface PatientListParams {
  has_insurance?: boolean
  gender?: string
  search?: string
  limit?: number
  offset?: number
}

export interface ClinicalTimelineParams {
  event_type?: string
  event_category?: string
  source_table?: string
  encounter_id?: string
  standalone_only?: boolean
  from_date?: string
  to_date?: string
  include_undated?: boolean
  limit?: number
  offset?: number
}

export interface KidneyObservationsParams {
  test_code?: string
  lab_report_id?: string
  encounter_id?: string
  result_flag?: string
  from_date?: string
  to_date?: string
  limit?: number
  offset?: number
}

export interface InsuranceParams {
  event_type?: string
  event_category?: string
  source_table?: string
  claim_status?: string
  from_date?: string
  to_date?: string
  limit?: number
  offset?: number
}

export async function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  try {
    const response = await apiClient.get<HealthResponse>('/health', { signal })
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function fetchPatients(
  params: PatientListParams = {},
  signal?: AbortSignal,
): Promise<PatientListResponse> {
  try {
    const response = await apiClient.get<PatientListResponse>('/patients', {
      params,
      signal,
    })
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function fetchPatientDetail(
  patientId: string,
  signal?: AbortSignal,
): Promise<PatientDetailResponse> {
  try {
    const response = await apiClient.get<PatientDetailResponse>(
      `/patients/${encodeURIComponent(patientId)}`,
      { signal },
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function fetchClinicalTimeline(
  patientId: string,
  params: ClinicalTimelineParams = {},
  signal?: AbortSignal,
): Promise<ClinicalTimelineResponse> {
  try {
    const response = await apiClient.get<ClinicalTimelineResponse>(
      `/patients/${encodeURIComponent(patientId)}/timeline/clinical`,
      { params, signal },
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function fetchKidneyObservations(
  patientId: string,
  params: KidneyObservationsParams = {},
  signal?: AbortSignal,
): Promise<KidneyObservationsResponse> {
  try {
    const response = await apiClient.get<KidneyObservationsResponse>(
      `/patients/${encodeURIComponent(patientId)}/kidney-observations`,
      { params, signal },
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function fetchInsurance(
  patientId: string,
  params: InsuranceParams = {},
  signal?: AbortSignal,
): Promise<InsuranceResponse> {
  try {
    const response = await apiClient.get<InsuranceResponse>(
      `/patients/${encodeURIComponent(patientId)}/insurance`,
      { params, signal },
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}
