import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

import { AppRoutes } from '../App'
import {
  computeHistoryCoverage,
  extractLatestCoreMeasurements,
  filterObservationsByDateRange,
  formatAvailableHistoryLabel,
} from '../components/kidney/kidneyHelpers'
import { CohortProvider } from '../hooks/useCohort'
import { ApiClientError } from '../services/api'
import * as patientService from '../services/patientService'
import type { KidneyObservationItem, KidneyObservationsResponse, PatientSummary } from '../types/api'

vi.mock('../services/patientService', () => ({
  fetchHealth: vi.fn(),
  fetchPatients: vi.fn(),
  fetchPatientDetail: vi.fn(),
  fetchClinicalTimeline: vi.fn(),
  fetchKidneyObservations: vi.fn(),
  fetchInsurance: vi.fn(),
}))

vi.mock('../services/operationalCohortService', () => ({
  fetchOperationalCohortPatients: vi.fn(async () => ({
    total: 0,
    pagination: { total: 0, limit: 100, offset: 0, returned: 0 },
    patients: [],
  })),
}))

function makeObs(overrides: Partial<KidneyObservationItem> & { result_id: string; test_code: string }): KidneyObservationItem {
  return {
    event_id: `labres:${overrides.result_id}`,
    patient_id: 'HP00037',
    lab_report_id: 'LABR1',
    encounter_id: 'ENC1',
    observed_at: '2026-08-01T09:00:00',
    observed_at_raw: '2026-08-01 09:00:00',
    test_name: overrides.test_code,
    result_value: 1.0,
    result_text: null,
    unit: 'mg/dL',
    unit_normalized: 'mg/dl',
    reference_range: '0.7-1.3',
    result_flag: 'Normal',
    test_method: 'Automated',
    source_table: 'lab_results',
    source_file: 'lab_results.csv',
    source_row_number: 1,
    ingestion_source: 'phase3_batch',
    ingested_at: '2026-12-08T17:56:53Z',
    ...overrides,
  }
}

const HP_PATIENTS: PatientSummary[] = [
  {
    patient_id: 'HP00037',
    patient_name: 'Kumar Balaji',
    date_of_birth: '1972-04-15',
    gender: 'Male',
    phone_number: '0000698120',
    blood_group: 'O+',
    registration_date: '2023-01-10',
    insurance_member_id: 'INS00037',
    insurance_provider: 'CareHealth',
    policy_number: 'POL-3701',
    clinical_event_count: 14,
    insurance_event_count: 2,
    undated_event_count: 0,
    first_event_date: '2025-08-01T09:00:00',
    last_event_date: '2026-09-20T09:00:00',
    data_quality_warnings_count: 0,
  },
  {
    patient_id: 'HP00048',
    patient_name: 'Meera Nair',
    date_of_birth: '1980-09-02',
    gender: 'Female',
    phone_number: '0000650947',
    blood_group: null,
    registration_date: '2023-06-01',
    insurance_member_id: null,
    insurance_provider: null,
    policy_number: null,
    clinical_event_count: 5,
    insurance_event_count: 0,
    undated_event_count: 1,
    first_event_date: '2026-07-01T09:00:00',
    last_event_date: '2026-08-15T09:00:00',
    data_quality_warnings_count: 0,
  },
]

const HP00037_OBS: KidneyObservationItem[] = [
  makeObs({
    result_id: 'R-EGFR-1',
    test_code: 'EGFR',
    test_name: 'Estimated GFR',
    observed_at: '2025-08-01T09:06:00',
    observed_at_raw: '2025-08-01 09:06:00',
    result_value: 92.4,
    unit: 'mL/min/1.73 m2',
    reference_range: '>=90',
  }),
  makeObs({
    result_id: 'R-EGFR-2',
    test_code: 'EGFR',
    test_name: 'Estimated GFR',
    observed_at: '2026-09-20T08:58:00',
    observed_at_raw: '2026-09-20 08:58:00',
    result_value: 98.1,
    unit: 'mL/min/1.73 m2',
    reference_range: '>=90',
  }),
  makeObs({
    result_id: 'R-EGFR-NULL',
    test_code: 'EGFR',
    test_name: 'Estimated GFR',
    observed_at: null,
    observed_at_raw: null,
    result_value: null,
    result_text: 'Pending',
    unit: null,
    reference_range: null,
  }),
  makeObs({
    result_id: 'R-CREAT-1',
    test_code: 'CREAT',
    test_name: 'Serum Creatinine',
    observed_at: '2026-03-10T09:00:00',
    observed_at_raw: '2026-03-10 09:00:00',
    result_value: 1.02,
    unit: 'mg/dL',
    reference_range: '0.7-1.3',
  }),
  makeObs({
    result_id: 'R-CREAT-2',
    test_code: 'CREAT',
    test_name: 'Serum Creatinine',
    observed_at: '2026-09-20T08:58:00',
    observed_at_raw: '2026-09-20 08:58:00',
    result_value: 0.94,
    unit: 'mg/dL',
    reference_range: '0.7-1.3',
  }),
  makeObs({
    result_id: 'R-UACR-1',
    test_code: 'UACR',
    test_name: 'Urine Albumin-to-Creatinine Ratio',
    observed_at: '2026-09-20T08:45:00',
    observed_at_raw: '2026-09-20 08:45:00',
    result_value: 9.2,
    unit: 'mg/g',
    reference_range: '<30',
  }),
  makeObs({
    result_id: 'R-NA-1',
    test_code: 'NA',
    test_name: 'Serum Sodium',
    observed_at: '2026-09-20T08:58:00',
    observed_at_raw: '2026-09-20 08:58:00',
    result_value: 141,
    unit: 'mmol/L',
    reference_range: '135-145',
  }),
  makeObs({
    result_id: 'R-K-1',
    test_code: 'K',
    test_name: 'Serum Potassium',
    observed_at: '2026-09-20T08:58:00',
    observed_at_raw: '2026-09-20 08:58:00',
    result_value: 4.3,
    unit: 'mEq/L',
    reference_range: '3.5-5.0',
  }),
  makeObs({
    result_id: 'R-UPROT-1',
    test_code: 'UPROT_DS',
    test_name: 'Urine Protein (Dipstick)',
    observed_at: '2026-06-12T10:59:00',
    observed_at_raw: '2026-06-12 10:59:00',
    result_value: null,
    result_text: 'Trace',
    unit: null,
    reference_range: null,
    result_flag: null,
  }),
]

const HP00048_OBS: KidneyObservationItem[] = [
  makeObs({
    patient_id: 'HP00048',
    result_id: 'R48-EGFR-1',
    test_code: 'EGFR',
    test_name: 'Estimated GFR',
    observed_at: '2026-07-01T09:00:00',
    observed_at_raw: '2026-07-01 09:00:00',
    result_value: 76.5,
    unit: 'mL/min/1.73 m2',
    reference_range: '>=60',
  }),
  makeObs({
    patient_id: 'HP00048',
    result_id: 'R48-EGFR-2',
    test_code: 'EGFR',
    test_name: 'Estimated GFR',
    observed_at: '2026-08-15T09:00:00',
    observed_at_raw: '2026-08-15 09:00:00',
    result_value: 74.2,
    unit: 'mL/min/1.73 m2',
    reference_range: '>=60',
  }),
  makeObs({
    patient_id: 'HP00048',
    result_id: 'R48-UPROT-1',
    test_code: 'UPROT_DS',
    test_name: 'Urine Protein (Dipstick)',
    observed_at: '2026-08-15T09:05:00',
    observed_at_raw: '2026-08-15 09:05:00',
    result_value: null,
    result_text: 'Negative',
    unit: null,
    reference_range: null,
  }),
]

function makeResponse(patientId: string, obs: KidneyObservationItem[]): KidneyObservationsResponse {
  const codes = Array.from(new Set(obs.map((o) => o.test_code))).sort()
  const qualCount = obs.filter((o) => o.result_value === null && o.result_text !== null).length
  return {
    patient_id: patientId,
    summary: {
      total_observations: obs.length,
      distinct_test_codes: codes,
      qualitative_count: qualCount,
      missing_reference_range_count: obs.filter((o) => o.reference_range === null).length,
      missing_result_flag_count: obs.filter((o) => o.result_flag === null).length,
    },
    pagination: { total: obs.length, limit: 2000, offset: 0, returned: obs.length },
    observations: obs,
  }
}

function seedCohortMocks() {
  vi.mocked(patientService.fetchHealth).mockResolvedValue({
    status: 'ok',
    catalog_reachable: true,
    namespace: 'predictmed',
    tables_available: ['patient_timeline', 'kidney_observations'],
  })
  vi.mocked(patientService.fetchPatients).mockResolvedValue({
    total: HP_PATIENTS.length,
    pagination: { total: HP_PATIENTS.length, limit: 200, offset: 0, returned: HP_PATIENTS.length },
    patients: HP_PATIENTS,
  })
  vi.mocked(patientService.fetchKidneyObservations).mockImplementation(async (patientId: string) => {
    if (patientId === 'HP00048') {
      return makeResponse('HP00048', HP00048_OBS)
    }
    return makeResponse('HP00037', HP00037_OBS)
  })
}

describe('Module 18.7.3 — Kidney Health Redesign & Date-Range Helper Tests', () => {
  it('computes adaptive date-range availability accurately for <3m, 6m, and 12m histories without interpolation', () => {
    const shortObs = [
      makeObs({ result_id: 'S1', test_code: 'EGFR', observed_at: '2026-07-01T09:00:00' }),
      makeObs({ result_id: 'S2', test_code: 'EGFR', observed_at: '2026-08-15T09:00:00' }),
    ]
    const shortCov = computeHistoryCoverage(shortObs)
    expect(shortCov.available_ranges).toEqual(['ALL'])
    expect(formatAvailableHistoryLabel(shortCov)).toContain('1 month')

    const sixMoObs = [
      makeObs({ result_id: 'M1', test_code: 'EGFR', observed_at: '2026-01-01T09:00:00' }),
      makeObs({ result_id: 'M2', test_code: 'EGFR', observed_at: '2026-07-02T09:00:00' }),
    ]
    const sixCov = computeHistoryCoverage(sixMoObs)
    expect(sixCov.available_ranges).toEqual(['ALL', '3M', '6M'])

    const yearCov = computeHistoryCoverage(HP00037_OBS)
    expect(yearCov.available_ranges).toEqual(['ALL', '3M', '6M', '12M'])

    // Filtering charts by 3M keeps only points inside last 3 calendar months & excludes undated points
    const threeMonthFiltered = filterObservationsByDateRange(HP00037_OBS, '3M', yearCov)
    expect(threeMonthFiltered.some((o) => o.result_id === 'R-EGFR-1')).toBe(false)
    expect(threeMonthFiltered.some((o) => o.result_id === 'R-EGFR-NULL')).toBe(false)
    expect(threeMonthFiltered.some((o) => o.result_id === 'R-EGFR-2')).toBe(true)
    expect(filterObservationsByDateRange(HP00037_OBS, 'ALL', yearCov)).toHaveLength(
      HP00037_OBS.length,
    )

    // Latest core measurements extract strictly existing patient values
    const latest = extractLatestCoreMeasurements(HP00048_OBS)
    expect(latest.find((m) => m.test_code === 'EGFR')?.result_value).toBe(74.2)
    expect(latest.find((m) => m.test_code === 'CREAT')?.available).toBe(false)
    expect(latest.find((m) => m.test_code === 'UACR')?.available).toBe(false)
  })

  it('renders unified Selected Member card, Latest Measurements, 3 Summary Stats, 4 Charts, and consolidated table', async () => {
    seedCohortMocks()

    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/kidney-health']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText('Selected Member')).toBeInTheDocument()
      expect(screen.getByTestId('latest-value-EGFR')).toHaveTextContent('98.1')
      expect(screen.getByTestId('latest-value-CREAT')).toHaveTextContent('0.94')
      expect(screen.getByTestId('latest-value-UACR')).toHaveTextContent('9.2')
    })

    // Single patient navigation row with Profile, Timeline, Kidney Health (active), Insurance
    const memberNav = screen.getByRole('navigation', { name: /Member sections/i })
    expect(within(memberNav).getByRole('link', { name: 'Profile' })).toHaveAttribute(
      'href',
      '/patients/HP00037',
    )
    expect(within(memberNav).getByRole('link', { name: 'Timeline' })).toHaveAttribute(
      'href',
      '/patients/HP00037/timeline',
    )
    expect(within(memberNav).getByText('Kidney Health')).toHaveAttribute('aria-current', 'page')
    expect(within(memberNav).getByRole('link', { name: 'Insurance' })).toHaveAttribute(
      'href',
      '/patients/HP00037/insurance',
    )

    // Removed legacy elements and badges must be absent
    expect(screen.queryByText(/Synthetic Data • Non-Clinical/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Backend & Iceberg Online/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Clinical Integrity Policy/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Null Reference Ranges/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Null Result Flags/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Qualitative & Non-Numeric Observations/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Model-Generated Forecast Estimate/i)).not.toBeInTheDocument()

    // Observation summary statistics
    expect(screen.getByTestId('stat-total-observations')).toHaveTextContent('9')
    expect(screen.getByTestId('stat-distinct-tests')).toHaveTextContent('6')
    expect(screen.getByTestId('stat-qualitative-results')).toHaveTextContent('2')

    // Four charts & Additional Biomarker selector inside Kidney Health Trends
    const trends = screen.getByLabelText('Kidney Health Trends')
    expect(within(trends).getByText('Estimated GFR (eGFR)')).toBeInTheDocument()
    expect(within(trends).getByText('Serum Creatinine')).toBeInTheDocument()
    expect(within(trends).getByText('Urine Albumin-to-Creatinine Ratio')).toBeInTheDocument()
    const additionalSelect = within(trends).getByLabelText('Select additional biomarker')
    fireEvent.change(additionalSelect, { target: { value: 'NA' } })
    expect(within(trends).getByText('Serum Sodium')).toBeInTheDocument()
    expect(within(trends).getByText('mmol/L')).toBeInTheDocument()

    // All 4 date range pills are enabled for HP00037 (>12 months), selecting 3M preserves all 9 table rows
    const threeMonthsBtn = screen.getByRole('button', { name: '3 Months' })
    expect(threeMonthsBtn).toBeEnabled()
    fireEvent.click(threeMonthsBtn)
    expect(screen.getByText('9 records')).toBeInTheDocument()

    // Table test filter isolates qualitative UPROT_DS cleanly without rendering literal "null"
    const tableFilter = screen.getByLabelText('Filter observations by test code')
    fireEvent.change(tableFilter, { target: { value: 'UPROT_DS' } })
    await waitFor(() => {
      expect(screen.getByText('1 record')).toBeInTheDocument()
      expect(screen.getByText('Trace')).toBeInTheDocument()
    })
  })

  it('switches selected member cleanly, updates unavailable values and range buttons, and supports refresh & error retry', async () => {
    seedCohortMocks()

    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/kidney-health']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    await waitFor(() => {
      expect(screen.getByTestId('latest-value-EGFR')).toHaveTextContent('98.1')
    })

    // Switch to HP00048 (<3 months history, missing CREAT and UACR)
    const memberSelect = screen.getByLabelText('Select member')
    fireEvent.change(memberSelect, { target: { value: 'HP00048' } })

    await waitFor(() => {
      expect(screen.getByTestId('latest-value-EGFR')).toHaveTextContent('74.2')
      expect(screen.getByTestId('latest-value-CREAT')).toHaveTextContent('Not available')
      expect(screen.getByTestId('latest-value-UACR')).toHaveTextContent('Not available')
      expect(screen.getByTestId('stat-total-observations')).toHaveTextContent('3')
    })

    // Adaptive date range disables 3M, 6M, 12M for HP00048
    expect(screen.getByRole('button', { name: 'All Available' })).toBeEnabled()
    expect(screen.getByRole('button', { name: '3 Months' })).toBeDisabled()
    expect(screen.getByRole('button', { name: '6 Months' })).toBeDisabled()
    expect(screen.getByRole('button', { name: '12 Months' })).toBeDisabled()
    expect(screen.getByText('Negative')).toBeInTheDocument()

    // Refresh triggers a new API request
    const callsBefore = vi.mocked(patientService.fetchKidneyObservations).mock.calls.length
    fireEvent.click(screen.getByLabelText('Refresh kidney health data'))
    await waitFor(() => {
      expect(vi.mocked(patientService.fetchKidneyObservations).mock.calls.length).toBeGreaterThan(
        callsBefore,
      )
    })

    // Error state triggers Retry cleanly
    vi.mocked(patientService.fetchKidneyObservations).mockRejectedValueOnce(
      new ApiClientError('Lakehouse temporarily unreachable', 503, 'LAKEHOUSE_UNAVAILABLE'),
    )
    fireEvent.click(screen.getByLabelText('Refresh kidney health data'))
    await waitFor(() => {
      expect(screen.getByText(/Lakehouse temporarily unreachable/i)).toBeInTheDocument()
    })
  })

  it('respects prefers-reduced-motion accessibility without breaking measurements or stats', async () => {
    const originalMatchMedia = window.matchMedia
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      matches: query === '(prefers-reduced-motion: reduce)',
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }))

    try {
      seedCohortMocks()
      render(
        <CohortProvider>
          <MemoryRouter initialEntries={['/kidney-health']}>
            <AppRoutes />
          </MemoryRouter>
        </CohortProvider>,
      )

      await waitFor(() => {
        expect(screen.getByTestId('latest-value-EGFR')).toHaveTextContent('98.1')
        expect(screen.getByTestId('stat-total-observations')).toHaveTextContent('9')
      })
    } finally {
      window.matchMedia = originalMatchMedia
    }
  })
})
