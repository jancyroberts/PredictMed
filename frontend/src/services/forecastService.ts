import type {
  EgfrForecastApiRequestPayload,
  ForecastHealthResponse,
  ForecastModelsResponse,
  ForecastPatientHistoryResponse,
  ForecastResponse,
} from '../types/api'
import { apiClient, toApiClientError } from './api'

export async function fetchForecastHealth(
  signal?: AbortSignal,
): Promise<ForecastHealthResponse> {
  try {
    const response = await apiClient.get<ForecastHealthResponse>('/api/v1/forecast/health', {
      signal,
    })
    return response.data
  } catch (error) {
    throw toApiClientError(error)
  }
}

export async function fetchForecastModels(
  signal?: AbortSignal,
): Promise<ForecastModelsResponse> {
  try {
    const response = await apiClient.get<ForecastModelsResponse>('/api/v1/forecast/models', {
      signal,
    })
    return response.data
  } catch (error) {
    throw toApiClientError(error)
  }
}

export async function fetchEgfrForecast(
  payload: EgfrForecastApiRequestPayload,
  signal?: AbortSignal,
): Promise<ForecastResponse> {
  try {
    const response = await apiClient.post<ForecastResponse>('/api/v1/forecast/egfr', payload, {
      signal,
    })
    return response.data
  } catch (error) {
    throw toApiClientError(error)
  }
}

export async function fetchForecastPatientHistory(
  patientRef: string,
  indexDatetime?: string | null,
  signal?: AbortSignal,
): Promise<ForecastPatientHistoryResponse> {
  try {
    const response = await apiClient.get<ForecastPatientHistoryResponse>(
      `/api/v1/forecast/patients/${encodeURIComponent(patientRef)}/history`,
      {
        params: indexDatetime ? { index_datetime: indexDatetime } : undefined,
        signal,
      },
    )
    return response.data
  } catch (error) {
    throw toApiClientError(error)
  }
}
