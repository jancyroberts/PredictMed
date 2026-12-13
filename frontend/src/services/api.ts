import axios, { type AxiosError } from 'axios'

import type { ErrorResponse } from '../types/api'

export const API_BASE_URL =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || 'http://localhost:8000'

export class ApiClientError extends Error {
  status: number | null
  code: string
  patientId: string | null

  constructor(
    message: string,
    status: number | null = null,
    code = 'REQUEST_FAILED',
    patientId: string | null = null,
  ) {
    super(message)
    this.name = 'ApiClientError'
    this.status = status
    this.code = code
    this.patientId = patientId
  }
}

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 20000,
  headers: {
    Accept: 'application/json',
  },
})

export function toApiClientError(err: unknown): ApiClientError {
  if (err instanceof ApiClientError) {
    return err
  }

  if (axios.isAxiosError(err)) {
    const axiosErr = err as AxiosError<Partial<ErrorResponse>>
    const status = axiosErr.response?.status ?? null
    const detail = axiosErr.response?.data?.error

    if (detail && typeof detail.message === 'string') {
      return new ApiClientError(
        detail.message,
        status,
        detail.code ?? 'API_ERROR',
        detail.patient_id ?? null,
      )
    }

    if (axiosErr.code === 'ECONNABORTED') {
      return new ApiClientError(
        'Backend request timed out while reading Iceberg lakehouse tables.',
        status,
        'TIMEOUT',
      )
    }

    if (!axiosErr.response) {
      return new ApiClientError(
        `Unable to reach the FastAPI backend at ${API_BASE_URL}. Confirm uvicorn is running and CORS permits this origin.`,
        null,
        'NETWORK_ERROR',
      )
    }

    return new ApiClientError(
      `Backend returned HTTP ${axiosErr.response.status}.`,
      axiosErr.response.status,
      'HTTP_ERROR',
    )
  }

  if (err instanceof Error) {
    return new ApiClientError(err.message, null, 'UNKNOWN_ERROR')
  }

  return new ApiClientError('An unexpected error occurred.', null, 'UNKNOWN_ERROR')
}
