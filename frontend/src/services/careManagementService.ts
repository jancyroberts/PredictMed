import { apiClient, toApiClientError } from './api'
import type {
  AssignmentListResponse,
  CareManagementMemberListResponse,
  CareManagementSummaryResponse,
  FollowUpListResponse,
  FollowUpResponse,
  FollowUpType,
  MemberAssignmentResponse,
  MemberExplainabilityResponse,
  MemberReviewHistoryResponse,
  MemberReviewResponse,
  OperationalCohortResponse,
  UserRiskCategory,
} from '../types/api'

export async function fetchOperationalCohort(
  signal?: AbortSignal,
): Promise<OperationalCohortResponse> {
  try {
    const response = await apiClient.get<OperationalCohortResponse>(
      '/api/v1/care-management/cohort',
      { signal },
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function fetchCareManagementSummary(
  params?: {
    risk_category?: UserRiskCategory
    review_status?: string
  },
  signal?: AbortSignal,
): Promise<CareManagementSummaryResponse> {
  try {
    const response = await apiClient.get<CareManagementSummaryResponse>(
      '/api/v1/care-management/summary',
      { params, signal },
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function fetchCareManagementMembers(
  params?: {
    risk_category?: UserRiskCategory
    ckd_stage?: string
    review_status?: string
    assigned_care_manager?: string
    search?: string
    limit?: number
    offset?: number
  },
  signal?: AbortSignal,
): Promise<CareManagementMemberListResponse> {
  try {
    const response = await apiClient.get<CareManagementMemberListResponse>(
      '/api/v1/care-management/members',
      { params, signal },
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function fetchMemberExplainability(
  memberRef: string,
  signal?: AbortSignal,
): Promise<MemberExplainabilityResponse> {
  try {
    const response = await apiClient.get<MemberExplainabilityResponse>(
      `/api/v1/care-management/members/${encodeURIComponent(memberRef)}/explainability`,
      { signal },
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function fetchAssignments(
  params?: { care_manager?: string; status?: string },
  signal?: AbortSignal,
): Promise<AssignmentListResponse> {
  try {
    const response = await apiClient.get<AssignmentListResponse>(
      '/api/v1/care-management/assignments',
      { params, signal },
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function fetchMemberAssignment(
  memberRef: string,
  signal?: AbortSignal,
): Promise<MemberAssignmentResponse> {
  try {
    const response = await apiClient.get<MemberAssignmentResponse>(
      `/api/v1/care-management/members/${encodeURIComponent(memberRef)}/assignment`,
      { signal },
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function assignMemberCareManager(
  memberRef: string,
  payload: { care_manager_id: string; assigned_by: string; reason?: string },
): Promise<MemberAssignmentResponse> {
  try {
    const response = await apiClient.post<MemberAssignmentResponse>(
      `/api/v1/care-management/members/${encodeURIComponent(memberRef)}/assignment`,
      payload,
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function fetchMemberReview(
  memberRef: string,
  signal?: AbortSignal,
): Promise<MemberReviewResponse> {
  try {
    const response = await apiClient.get<MemberReviewResponse>(
      `/api/v1/care-management/members/${encodeURIComponent(memberRef)}/review`,
      { signal },
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function fetchMemberReviewHistory(
  memberRef: string,
  signal?: AbortSignal,
): Promise<MemberReviewHistoryResponse> {
  try {
    const response = await apiClient.get<MemberReviewHistoryResponse>(
      `/api/v1/care-management/members/${encodeURIComponent(memberRef)}/review/history`,
      { signal },
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function startMemberReview(
  memberRef: string,
  payload: { actor: string; review_notes?: string; follow_up_recommendation?: string; reason?: string },
): Promise<MemberReviewResponse> {
  try {
    const response = await apiClient.post<MemberReviewResponse>(
      `/api/v1/care-management/members/${encodeURIComponent(memberRef)}/review/start`,
      payload,
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function saveMemberReviewNotes(
  memberRef: string,
  payload: { actor: string; review_notes: string; follow_up_recommendation?: string },
): Promise<MemberReviewResponse> {
  try {
    const response = await apiClient.post<MemberReviewResponse>(
      `/api/v1/care-management/members/${encodeURIComponent(memberRef)}/review/notes`,
      payload,
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function completeMemberReview(
  memberRef: string,
  payload: { actor: string; review_notes?: string; follow_up_recommendation?: string; reason?: string },
): Promise<MemberReviewResponse> {
  try {
    const response = await apiClient.post<MemberReviewResponse>(
      `/api/v1/care-management/members/${encodeURIComponent(memberRef)}/review/complete`,
      payload,
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function reopenMemberReview(
  memberRef: string,
  payload: { actor: string; review_notes?: string; follow_up_recommendation?: string; reason?: string },
): Promise<MemberReviewResponse> {
  try {
    const response = await apiClient.post<MemberReviewResponse>(
      `/api/v1/care-management/members/${encodeURIComponent(memberRef)}/review/reopen`,
      payload,
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function fetchFollowUps(
  params?: {
    member_ref?: string
    care_manager?: string
    status?: string
    upcoming_only?: boolean
    limit?: number
    offset?: number
  },
  signal?: AbortSignal,
): Promise<FollowUpListResponse> {
  try {
    const response = await apiClient.get<FollowUpListResponse>(
      '/api/v1/care-management/follow-ups',
      { params, signal },
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function createFollowUp(payload: {
  member_ref: string
  assigned_care_manager: string
  scheduled_at: string
  timezone_name?: string
  follow_up_type: FollowUpType
  description: string
  created_by: string
}): Promise<FollowUpResponse> {
  try {
    const response = await apiClient.post<FollowUpResponse>(
      '/api/v1/care-management/follow-ups',
      payload,
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function updateFollowUp(
  followUpId: string,
  payload: {
    assigned_care_manager?: string
    scheduled_at?: string
    timezone_name?: string
    follow_up_type?: FollowUpType
    description?: string
    updated_by: string
  },
): Promise<FollowUpResponse> {
  try {
    const response = await apiClient.patch<FollowUpResponse>(
      `/api/v1/care-management/follow-ups/${encodeURIComponent(followUpId)}`,
      payload,
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function completeFollowUp(
  followUpId: string,
  payload: { actor: string; notes?: string },
): Promise<FollowUpResponse> {
  try {
    const response = await apiClient.post<FollowUpResponse>(
      `/api/v1/care-management/follow-ups/${encodeURIComponent(followUpId)}/complete`,
      payload,
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}

export async function cancelFollowUp(
  followUpId: string,
  payload: { actor: string; notes?: string },
): Promise<FollowUpResponse> {
  try {
    const response = await apiClient.post<FollowUpResponse>(
      `/api/v1/care-management/follow-ups/${encodeURIComponent(followUpId)}/cancel`,
      payload,
    )
    return response.data
  } catch (err) {
    throw toApiClientError(err)
  }
}
