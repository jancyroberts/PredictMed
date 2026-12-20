import type { PatientListResponse } from '../types/api'
import { apiClient, toApiClientError } from './api'

export interface OperationalCohortListParams {
  search?: string
  limit?: number
  offset?: number
}

export async function fetchOperationalCohortPatients(
  params: OperationalCohortListParams = {},
  signal?: AbortSignal,
): Promise<PatientListResponse> {
  try {
    const response = await apiClient.get<PatientListResponse>(
      '/api/v1/care-management/cohort-patients',
      {
        params: { limit: 100, offset: 0, ...params },
        signal,
      },
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}
