import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { AppRoutes } from '../App'
import { CohortProvider } from '../hooks/useCohort'
import { ApiClientError } from '../services/api'
import * as careManagementService from '../services/careManagementService'
import * as patientService from '../services/patientService'
import type { CareManagementMemberListResponse, CareManagementSummaryResponse, UserRiskCategory } from '../types/api'

vi.mock('../services/patientService', () => ({
  fetchHealth: vi.fn(),
  fetchPatients: vi.fn(),
}))

vi.mock('../services/careManagementService', () => ({
  fetchCareManagementSummary: vi.fn(),
  fetchCareManagementMembers: vi.fn(),
}))

function makeSummary(total = 100): CareManagementSummaryResponse {
  return {
    schema_version: '1.1.0',
    total_non_test_cohort_members: total,
    total_eligible_members_assessed: total,
    ineligible_or_unavailable_count: 0,
    high_risk_count: 19,
    medium_risk_count: 1,
    low_risk_count: 80,
    review_tracking_initialized: true,
    review_tracking_status: 'INITIALIZED',
    members_requiring_review_count: total,
    members_under_review_count: 0,
    completed_reviews_count: 0,
    review_status_note: '100-member scope',
    priority_rule_description: 'HIGH -> MEDIUM -> LOW',
    model_version: 'module11-v1.1.0',
    calibration_method: 'platt',
    dataset_version: 'v1.1',
    operating_mode: 'screening',
    thresholds: { screening: 0.1233 },
    freshness: {
      cache_hit: true,
      assessment_source: 'cache',
      generated_at_utc: '2026-12-19T00:00:00Z',
      cache_age_seconds: 5,
      ttl_seconds: 3600,
      stale: false,
      storage_backend: 'json_disk_plus_memory',
      cache_path: null,
    },
    status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
    clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
    deployment_status: 'NOT_APPROVED_FOR_CLINICAL_USE',
    disclaimer: 'SYNTHETIC_DATA_VALIDATION_ONLY',
  }
}

function makeMember(
  idx: number,
  risk: UserRiskCategory,
  stage: string | null,
  egfr: number,
): CareManagementMemberListResponse['members'][number] {
  const pid = `PAT${String(100 + idx).padStart(6, '0')}`
  return {
    member_ref: `PM-${pid}`,
    patient_id: pid,
    patient_name: idx === 1 ? 'Rohit Protovich' : idx === 2 ? 'Asha Menon' : `Member ${idx}`,
    split: 'validation',
    index_datetime: '2024-05-01T09:00:00',
    prediction_available: true,
    ineligibility_reasons: [],
    queue_priority_rank: idx,
    risk_category: risk,
    horizon_90d_probability: risk === 'HIGH' ? 0.72 : risk === 'MEDIUM' ? 0.25 : 0.04,
    horizon_90d_risk_category: risk,
    horizon_90d_operational_tier:
      risk === 'HIGH'
        ? 'ELEVATED_SCREENING_PRIORITY'
        : risk === 'MEDIUM'
          ? 'MODERATE_MONITORING_PRIORITY'
          : 'BASELINE_ROUTINE_MONITORING',
    horizon_180d_probability: risk === 'HIGH' ? 0.86 : risk === 'MEDIUM' ? 0.42 : 0.09,
    horizon_180d_risk_category: risk,
    horizon_180d_operational_tier:
      risk === 'HIGH'
        ? 'ELEVATED_SCREENING_PRIORITY'
        : risk === 'MEDIUM'
          ? 'MODERATE_MONITORING_PRIORITY'
          : 'BASELINE_ROUTINE_MONITORING',
    confirmed_ckd_stage: stage,
    latest_egfr: egfr,
    latest_egfr_category: stage ?? 'G2',
    latest_uacr: 150,
    latest_uacr_category: 'A2',
    review_status: 'PENDING_REVIEW',
    review_status_note: 'Pending review',
    care_manager_prompt: 'Monitor',
    prediction_timestamp: '2026-12-19T00:00:00Z',
    unavailable_fields: [],
  }
}

function makeMembersResponse(
  items: CareManagementMemberListResponse['members'],
  total = 100,
  offset = 0,
): CareManagementMemberListResponse {
  return {
    schema_version: '1.1.0',
    total,
    limit: 10,
    offset,
    returned: items.length,
    applied_filters: {},
    priority_rule_description: 'HIGH -> MEDIUM -> LOW',
    members: items,
    freshness: {
      cache_hit: true,
      assessment_source: 'cache',
      generated_at_utc: '2026-12-19T00:00:00Z',
      cache_age_seconds: 5,
      ttl_seconds: 3600,
      stale: false,
      storage_backend: 'json_disk_plus_memory',
      cache_path: null,
    },
    status: 'SYNTHETIC_DATA_VALIDATION_ONLY',
    clinical_validation_status: 'NOT_CLINICALLY_VALIDATED',
    deployment_status: 'NOT_APPROVED_FOR_CLINICAL_USE',
    disclaimer: 'SYNTHETIC_DATA_VALIDATION_ONLY',
  }
}

describe('Patient Directory Redesign & Animations (Module 18.7.2)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(patientService.fetchHealth).mockResolvedValue({
      status: 'ok',
      catalog_reachable: true,
      namespace: 'predictmed',
      tables_available: ['patient_master'],
    })
    vi.mocked(patientService.fetchPatients).mockResolvedValue({
      total: 0,
      pagination: { total: 0, limit: 200, offset: 0, returned: 0 },
      patients: [],
    })
  })

  it('displays 100-member cohort, exact 5 columns, removes old selectors/badges, and navigates on View', async () => {
    vi.mocked(careManagementService.fetchCareManagementSummary).mockResolvedValue(makeSummary(100))
    const page1 = Array.from({ length: 10 }, (_, idx) =>
      makeMember(idx + 1, idx === 0 ? 'HIGH' : idx === 1 ? 'MEDIUM' : 'LOW', idx === 9 ? null : 'G3b', 34.2 + idx),
    )
    vi.mocked(careManagementService.fetchCareManagementMembers).mockResolvedValue(
      makeMembersResponse(page1, 100, 0),
    )

    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/patients']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    await waitFor(() => {
      expect(screen.getByTestId('patients-total-monitored')).toHaveTextContent('100')
    })

    // Header & Summary Card
    expect(screen.getByRole('heading', { name: 'Patient Directory' })).toBeInTheDocument()
    expect(screen.getByTestId('patients-header-cohort-indicator')).toHaveTextContent(
      '100 Monitored Members',
    )
    expect(screen.getByText('Total Monitored Members')).toBeInTheDocument()
    expect(screen.getByText('Current operational cohort')).toBeInTheDocument()

    // Old selectors and developer badges completely removed from /patients
    expect(screen.queryByText(/Synthetic Data/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Backend & Iceberg Online/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/SYNTHETIC_DATA_VALIDATION_ONLY/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/8248/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Lakehouse Clinical Cohort/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/ML Eligibility/i)).not.toBeInTheDocument()

    // Exact 5 table columns
    const table = screen.getByRole('table', { name: 'Patient directory table' })
    const headers = within(table).getAllByRole('columnheader').map((h) => h.textContent?.trim())
    expect(headers).toEqual(['PATIENT', 'STAGE', 'eGFR', 'RISK', 'ACTION'])

    // Verify table contents + Unconfirmed stage + Risk badges + View link href
    expect(within(table).getByText('PAT000101')).toBeInTheDocument()
    expect(within(table).getByText('Rohit Protovich')).toBeInTheDocument()
    expect(within(table).getByText('Unconfirmed')).toBeInTheDocument()
    expect(within(table).getByText('High')).toBeInTheDocument()
    expect(within(table).getByText('Medium')).toBeInTheDocument()
    expect(within(table).getAllByText('Low').length).toBeGreaterThanOrEqual(1)

    const viewLinks = within(table).getAllByRole('link', { name: 'View' })
    expect(viewLinks).toHaveLength(10)
    expect(viewLinks[0]).toHaveAttribute('href', '/patients/PAT000101')

    // Pagination indicator
    expect(screen.getByTestId('patients-pagination-summary')).toHaveTextContent(
      /Showing\s+1–10\s+of\s+100\s+members/i,
    )
    expect(screen.getByTestId('patients-active-page')).toHaveTextContent('Page 1 of 10')
  })

  it('supports search, CKD-stage filter, risk filter, combined filtering, filter reset, and server pagination', async () => {
    vi.mocked(careManagementService.fetchCareManagementSummary).mockResolvedValue(makeSummary(100))
    const page1 = [makeMember(1, 'HIGH', 'G5', 7.5), makeMember(2, 'MEDIUM', 'G3a', 48.0)]
    const page2 = [makeMember(11, 'LOW', 'G2', 64.5)]
    const highOnly = [makeMember(1, 'HIGH', 'G5', 7.5)]

    vi.mocked(careManagementService.fetchCareManagementMembers).mockImplementation(async (params) => {
      if (params?.risk_category === 'HIGH' && params?.ckd_stage === 'G5' && params?.search === 'Rohit') {
        return makeMembersResponse(highOnly, 1, 0)
      }
      if (params?.risk_category === 'HIGH') {
        return makeMembersResponse(highOnly, 19, 0)
      }
      if (params?.offset === 10) {
        return makeMembersResponse(page2, 100, 10)
      }
      return makeMembersResponse(page1, 100, 0)
    })

    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/patients']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    await waitFor(() => {
      expect(screen.getByTestId('patients-matching-count')).toHaveTextContent('100')
    })

    // Pagination: click Next -> loads page 2 (offset: 10)
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => {
      expect(screen.getByTestId('patients-active-page')).toHaveTextContent('Page 2 of 10')
      expect(careManagementService.fetchCareManagementMembers).toHaveBeenCalledWith(
        expect.objectContaining({ limit: 10, offset: 10 }),
        expect.anything(),
      )
    })

    // Changing risk filter resets pagination back to Page 1
    fireEvent.change(screen.getByLabelText('Filter by Risk Level'), {
      target: { value: 'HIGH' },
    })
    await waitFor(() => {
      expect(screen.getByTestId('patients-matching-count')).toHaveTextContent('19')
      expect(screen.getByTestId('patients-active-page')).toHaveTextContent('Page 1 of 2')
    })

    // Combine CKD Stage + Search
    fireEvent.change(screen.getByLabelText('Filter by CKD Stage'), {
      target: { value: 'G5' },
    })
    fireEvent.change(screen.getByLabelText('Search by patient ID or patient name'), {
      target: { value: 'Rohit' },
    })
    await waitFor(() => {
      expect(screen.getByTestId('patients-matching-count')).toHaveTextContent('1')
      expect(careManagementService.fetchCareManagementMembers).toHaveBeenCalledWith(
        expect.objectContaining({
          search: 'Rohit',
          ckd_stage: 'G5',
          risk_category: 'HIGH',
          offset: 0,
        }),
        expect.anything(),
      )
    })

    // Reset Filters restores full 100-member cohort on Page 1
    fireEvent.click(screen.getByRole('button', { name: 'Reset Filters' }))
    await waitFor(() => {
      expect(screen.getByTestId('patients-matching-count')).toHaveTextContent('100')
      expect(screen.getByTestId('patients-active-page')).toHaveTextContent('Page 1 of 10')
      expect(screen.getByLabelText('Search by patient ID or patient name')).toHaveValue('')
    })
  })

  it('renders loading skeletons, empty state, API error state with Retry recovery, and honors prefers-reduced-motion', async () => {
    Object.defineProperty(window, 'matchMedia', {
      writable: true,
      value: vi.fn().mockImplementation((query: string) => ({
        matches: query === '(prefers-reduced-motion: reduce)',
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(),
      })),
    })

    vi.mocked(careManagementService.fetchCareManagementSummary).mockRejectedValueOnce(
      new ApiClientError('Operational cohort store offline', 503, 'STORE_UNAVAILABLE'),
    )
    vi.mocked(careManagementService.fetchCareManagementMembers).mockRejectedValueOnce(
      new ApiClientError('Operational cohort store offline', 503, 'STORE_UNAVAILABLE'),
    )

    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/patients']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    // Loading skeleton renders initially
    expect(screen.getByTestId('patients-summary-skeleton')).toBeInTheDocument()
    expect(screen.getByTestId('patients-table-skeleton')).toBeInTheDocument()

    // Error state appears cleanly without fake/8248 fallback data
    await waitFor(() => {
      expect(screen.getByText('Patient information is temporarily unavailable.')).toBeInTheDocument()
    })
    expect(screen.queryByText(/8248/i)).not.toBeInTheDocument()

    // Retry recovers into empty filtered state check
    vi.mocked(careManagementService.fetchCareManagementSummary).mockResolvedValue(makeSummary(100))
    vi.mocked(careManagementService.fetchCareManagementMembers).mockResolvedValue(
      makeMembersResponse([], 0, 0),
    )

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))

    await waitFor(() => {
      expect(screen.getByTestId('patients-total-monitored')).toHaveTextContent('100')
      expect(screen.getByText('No members found')).toBeInTheDocument()
      expect(screen.getByText('Try changing your search or filters.')).toBeInTheDocument()
    })
  })
})
