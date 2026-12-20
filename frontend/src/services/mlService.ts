import type {
  MlHealthResponse,
  MlModelsResponse,
  PatientMlFeaturesResponse,
  PredictionRequestPayload,
  PredictionResponse,
  V11PatientListResponse,
} from '../types/api'
import { apiClient, toApiClientError } from './api'

export async function fetchMlHealth(): Promise<MlHealthResponse> {
  try {
    const response = await apiClient.get<MlHealthResponse>('/api/v1/ml/health')
    return response.data
  } catch (error) {
    throw toApiClientError(error)
  }
}

export async function fetchMlModels(): Promise<MlModelsResponse> {
  try {
    const response = await apiClient.get<MlModelsResponse>('/api/v1/ml/models')
    return response.data
  } catch (error) {
    throw toApiClientError(error)
  }
}

export async function fetchPatientMlFeatures(
  patientId: string,
  signal?: AbortSignal,
): Promise<PatientMlFeaturesResponse> {
  try {
    const response = await apiClient.get<PatientMlFeaturesResponse>(
      `/api/v1/ml/patients/${encodeURIComponent(patientId)}/features`,
      { signal },
    )
    return response.data
  } catch (error) {
    throw toApiClientError(error)
  }
}

export async function fetchV11Patients(
  params: {
    limit?: number
    offset?: number
    search?: string
    stage?: string
    eligibility?: 'all' | 'eligible' | 'ineligible'
  } = {},
  signal?: AbortSignal,
): Promise<V11PatientListResponse> {
  try {
    const response = await apiClient.get<V11PatientListResponse>('/api/v1/ml/v1_1/patients', {
      params,
      signal,
    })
    return response.data
  } catch (error) {
    throw toApiClientError(error)
  }
}

export async function fetchV11PatientFeatures(
  patientId: string,
  signal?: AbortSignal,
): Promise<PatientMlFeaturesResponse> {
  try {
    const response = await apiClient.get<PatientMlFeaturesResponse>(
      `/api/v1/ml/v1_1/patients/${encodeURIComponent(patientId)}/features`,
      { signal },
    )
    return response.data
  } catch (error) {
    throw toApiClientError(error)
  }
}

export async function runSyntheticPrediction(
  payload: PredictionRequestPayload,
): Promise<PredictionResponse> {
  try {
    const response = await apiClient.post<PredictionResponse>('/api/v1/ml/predict', payload)
    return response.data
  } catch (error) {
    throw toApiClientError(error)
  }
}
