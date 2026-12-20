import { apiClient, toApiClientError } from './api'
import type {
  AgentStrategiesResponse,
  CandidateExperimentResult,
  ExperimentListResponse,
  MlflowOverviewResponse,
  WorkflowEventsResponse,
  WorkflowHealthResponse,
  WorkflowHumanReviewActionPayload,
  WorkflowListResponse,
  WorkflowRunRequestPayload,
  WorkflowStatusResponse,
} from '../types/api'

export async function fetchAgentWorkflowHealth(
  signal?: AbortSignal,
): Promise<WorkflowHealthResponse> {
  try {
    const response = await apiClient.get<WorkflowHealthResponse>('/api/v1/agents/workflow/health', {
      signal,
    })
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function fetchAgentWorkflows(
  params?: {
    state?: string
    limit?: number
    offset?: number
  },
  signal?: AbortSignal,
): Promise<WorkflowListResponse> {
  try {
    const response = await apiClient.get<WorkflowListResponse>('/api/v1/agents/workflows', {
      params,
      signal,
    })
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function fetchAgentWorkflowEvents(
  workflowId: string,
  signal?: AbortSignal,
): Promise<WorkflowEventsResponse> {
  try {
    const response = await apiClient.get<WorkflowEventsResponse>(
      `/api/v1/agents/workflow/${encodeURIComponent(workflowId)}/events`,
      { signal },
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function fetchAgentExperiments(
  params?: {
    workflow_id?: string
    limit?: number
    offset?: number
  },
  signal?: AbortSignal,
): Promise<ExperimentListResponse> {
  try {
    const response = await apiClient.get<ExperimentListResponse>('/api/v1/agents/experiments', {
      params,
      signal,
    })
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function fetchAgentStrategies(
  signal?: AbortSignal,
): Promise<AgentStrategiesResponse> {
  try {
    const response = await apiClient.get<AgentStrategiesResponse>('/api/v1/agents/strategies', {
      signal,
    })
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function fetchMlflowOverview(
  signal?: AbortSignal,
): Promise<MlflowOverviewResponse> {
  try {
    const response = await apiClient.get<MlflowOverviewResponse>('/api/v1/agents/mlflow/overview', {
      signal,
    })
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function runAgentWorkflow(
  payload: WorkflowRunRequestPayload,
): Promise<WorkflowStatusResponse> {
  try {
    const response = await apiClient.post<WorkflowStatusResponse>(
      '/api/v1/agents/workflow/run',
      payload,
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function submitAgentWorkflowReview(
  workflowId: string,
  payload: WorkflowHumanReviewActionPayload,
): Promise<WorkflowStatusResponse> {
  try {
    const response = await apiClient.post<WorkflowStatusResponse>(
      `/api/v1/agents/workflow/${encodeURIComponent(workflowId)}/review`,
      payload,
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function runCandidateExperiment(payload: {
  workflow_id: string
  candidate_id: string
  track_mlflow?: boolean
}): Promise<CandidateExperimentResult> {
  try {
    const response = await apiClient.post<CandidateExperimentResult>(
      '/api/v1/agents/experiments/run',
      payload,
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}
