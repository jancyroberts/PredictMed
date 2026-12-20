import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

import { AppRoutes } from '../App'
import { CohortProvider } from '../hooks/useCohort'
import { ApiClientError } from '../services/api'
import * as patientService from '../services/patientService'
import type { ClinicalEventItem, PatientSummary } from '../types/api'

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

const PATIENTS: PatientSummary[] = [
  {
    patient_id: 'HP00037',
    patient_name: 'Kumar Balaji',
    date_of_birth: '1973-08-24',
    gender: 'Male',
    phone_number: '0000698120',
    blood_group: 'O+',
    registration_date: '2023-01-10',
    insurance_member_id: 'INS00037',
    insurance_provider: 'CareHealth',
    policy_number: 'POL-3701',
    clinical_event_count: 3,
    insurance_event_count: 1,
    undated_event_count: 0,
    first_event_date: '2025-08-01T09:00:00',
    last_event_date: '2026-09-20T09:00:00',
    data_quality_warnings_count: 0,
  },
  {
    patient_id: 'HP00048',
    patient_name: 'Ravi Palani',
    date_of_birth: '1961-10-08',
    gender: 'Male',
    phone_number: '0000650947',
    blood_group: null,
    registration_date: '2023-06-01',
    insurance_member_id: null,
    insurance_provider: null,
    policy_number: null,
    clinical_event_count: 2,
    insurance_event_count: 0,
    undated_event_count: 1,
    first_event_date: '2025-09-01T09:00:00',
    last_event_date: '2026-11-29T09:00:00',
    data_quality_warnings_count: 0,
  },
]

const HP00037_EVENTS: ClinicalEventItem[] = [
  {
    event_id: 'enc:ENC001',
    patient_id: 'HP00037',
    event_type: 'clinical',
    event_category: 'Encounter',
    event_date: '2026-08-01T09:00:00',
    event_date_raw: '2026-08-01 09:00:00',
    date_precision: 'datetime',
    source_table: 'encounters',
    source_record_id: 'ENC001',
    source_file: 'encounters.csv',
    source_row_number: 10,
    encounter_id: 'ENC001',
    title: 'Outpatient Nephrology Visit',
    description: 'Routine CKD follow-up consultation',
    structured_data: { encounter_type: 'Outpatient' },
    original_values: { encounter_date: '2026-08-01 09:00:00' },
    ingestion_source: 'phase3_batch',
    ingested_at: '2026-12-08T17:56:50Z',
  },
  {
    event_id: 'labr:LABR001',
    patient_id: 'HP00037',
    event_type: 'clinical',
    event_category: 'Laboratory Report',
    event_date: '2026-08-15T10:30:00',
    event_date_raw: '2026-08-15 10:30:00',
    date_precision: 'datetime',
    source_table: 'lab_reports',
    source_record_id: 'LABR001',
    source_file: 'lab_reports.csv',
    source_row_number: 14,
    encounter_id: null,
    title: 'Renal Function Panel (Standalone)',
    description: 'Out-of-visit biochemistry panel',
    structured_data: { report_type: 'Renal Panel' },
    original_values: { encounter_id: null },
    ingestion_source: 'phase3_batch',
    ingested_at: '2026-12-08T17:56:50Z',
  },
]

const HP00048_EVENTS: ClinicalEventItem[] = [
  {
    event_id: 'enc:ENC048',
    patient_id: 'HP00048',
    event_type: 'clinical',
    event_category: 'Encounter',
    event_date: '2026-09-01T08:15:00',
    event_date_raw: '2026-09-01 08:15:00',
    date_precision: 'datetime',
    source_table: 'encounters',
    source_record_id: 'ENC048',
    source_file: 'encounters.csv',
    source_row_number: 22,
    encounter_id: 'ENC048',
    title: 'Initial Clinical Assessment',
    description: 'Baseline medical evaluation',
    structured_data: { encounter_type: 'Outpatient' },
    original_values: { encounter_date: '2026-09-01 08:15:00' },
    ingestion_source: 'phase3_batch',
    ingested_at: '2026-12-08T17:56:50Z',
  },
  {
    event_id: 'labr:LABR048_UNDATED',
    patient_id: 'HP00048',
    event_type: 'clinical',
    event_category: 'Laboratory Report',
    event_date: null,
    event_date_raw: null,
    date_precision: 'missing',
    source_table: 'lab_reports',
    source_record_id: 'LABR048_UNDATED',
    source_file: 'lab_reports.csv',
    source_row_number: 51,
    encounter_id: null,
    title: 'Historical Laboratory Report (Undated)',
    description: 'Original report timestamp missing in source archive',
    structured_data: { report_type: 'Renal Archive' },
    original_values: { collection_datetime: null },
    ingestion_source: 'phase3_batch',
    ingested_at: '2026-12-08T17:56:50Z',
  },
]

function seedMocks() {
  vi.mocked(patientService.fetchHealth).mockResolvedValue({
    status: 'ok',
    catalog_reachable: true,
    namespace: 'predictmed',
    tables_available: ['patient_timeline', 'clinical_events'],
  })
  vi.mocked(patientService.fetchPatients).mockResolvedValue({
    total: PATIENTS.length,
    pagination: { total: PATIENTS.length, limit: 200, offset: 0, returned: PATIENTS.length },
    patients: PATIENTS,
  })
  vi.mocked(patientService.fetchClinicalTimeline).mockImplementation(async (patientId, params = {}) => {
    const source = patientId === 'HP00048' ? HP00048_EVENTS : HP00037_EVENTS
    const filtered = source.filter((ev) => {
      if (params.event_category && ev.event_category !== params.event_category) {
        return false
      }
      return true
    })
    return {
      patient_id: patientId,
      pagination: { total: filtered.length, limit: 50, offset: 0, returned: filtered.length },
      events: filtered,
    }
  })
}

describe('Module 18.7.4 — Patient Timeline Refinement & Animations', () => {
  it('removes badges, domain banner, and both checkboxes while preserving category filters, dates, standalone & Details', async () => {
    seedMocks()

    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/patients/HP00037/timeline']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText('Patient Timeline')).toBeInTheDocument()
      expect(
        screen.getByText('View a chronological history of medical events and health records.'),
      ).toBeInTheDocument()
      expect(screen.getByText('Outpatient Nephrology Visit')).toBeInTheDocument()
      expect(screen.getByText('Renal Function Panel (Standalone)')).toBeInTheDocument()
    })

    // Telemetry badges and Clinical Domain Only notice must NOT appear on Timeline
    expect(screen.queryByText(/Synthetic Data · Non-Clinical/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Synthetic Data • Non-Clinical/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Backend & Iceberg Online/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Clinical Domain Only/i)).not.toBeInTheDocument()

    // Both checkboxes must be completely removed
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
    expect(screen.queryByText(/Standalone lab reports only/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Include undated records cleanly/i)).not.toBeInTheDocument()

    // Both From Date and To Date remain available
    expect(screen.getByLabelText('From Date')).toBeInTheDocument()
    expect(screen.getByLabelText('To Date')).toBeInTheDocument()

    // All 7 category filters present and API-driven without sending standalone_only or include_undated=false
    for (const cat of [
      'All',
      'Encounter',
      'Diagnosis',
      'Vital',
      'Laboratory Report',
      'Laboratory Result',
      'Prescription',
    ]) {
      expect(screen.getByRole('button', { name: cat })).toBeInTheDocument()
    }

    fireEvent.click(screen.getByRole('button', { name: 'Laboratory Report' }))
    await waitFor(() => {
      expect(patientService.fetchClinicalTimeline).toHaveBeenLastCalledWith(
        'HP00037',
        expect.objectContaining({ event_category: 'Laboratory Report' }),
        expect.any(AbortSignal),
      )
      expect(screen.queryByText('Outpatient Nephrology Visit')).not.toBeInTheDocument()
      expect(screen.getByText('Renal Function Panel (Standalone)')).toBeInTheDocument()
    })

    // Date range change calls API without forcing standalone_only
    fireEvent.click(screen.getByRole('button', { name: 'All' }))
    fireEvent.change(screen.getByLabelText('From Date'), { target: { value: '2026-08-01' } })
    fireEvent.change(screen.getByLabelText('To Date'), { target: { value: '2026-08-31' } })
    await waitFor(() => {
      expect(patientService.fetchClinicalTimeline).toHaveBeenLastCalledWith(
        'HP00037',
        expect.objectContaining({
          from_date: '2026-08-01T00:00:00',
          to_date: '2026-08-31T23:59:59',
        }),
        expect.any(AbortSignal),
      )
    })

    // Expandable Details works cleanly and shows structured_data & original_values
    const detailButtons = screen.getAllByRole('button', { name: /Details/i })
    expect(detailButtons[0]).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(detailButtons[0])
    expect(detailButtons[0]).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByText('Structured Attributes')).toBeInTheDocument()
    expect(screen.getByText(/Original Source Traceability/i)).toBeInTheDocument()
  })

  it('includes undated records by default on HP00048, updates on patient switch, and handles empty/error/retry', async () => {
    seedMocks()

    render(
      <CohortProvider>
        <MemoryRouter initialEntries={['/patients/HP00048/timeline']}>
          <AppRoutes />
        </MemoryRouter>
      </CohortProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText('Initial Clinical Assessment')).toBeInTheDocument()
      expect(screen.getByText('Historical Laboratory Report (Undated)')).toBeInTheDocument()
      expect(screen.getAllByText('Date unavailable').length).toBeGreaterThanOrEqual(2)
    })

    // Switching selected patient clears previous patient's records cleanly
    fireEvent.change(screen.getByLabelText('Select patient'), { target: { value: 'HP00037' } })
    await waitFor(() => {
      expect(screen.getByText('Outpatient Nephrology Visit')).toBeInTheDocument()
      expect(screen.queryByText('Initial Clinical Assessment')).not.toBeInTheDocument()
    })

    // Empty state
    vi.mocked(patientService.fetchClinicalTimeline).mockResolvedValueOnce({
      patient_id: 'HP00037',
      pagination: { total: 0, limit: 50, offset: 0, returned: 0 },
      events: [],
    })
    fireEvent.click(screen.getByRole('button', { name: 'Diagnosis' }))
    await waitFor(() => {
      expect(
        screen.getByText('No timeline events found for the selected filters.'),
      ).toBeInTheDocument()
    })

    // Error state + Retry button
    vi.mocked(patientService.fetchClinicalTimeline).mockRejectedValueOnce(
      new ApiClientError('Iceberg catalog timeout', 503, 'LAKEHOUSE_UNAVAILABLE'),
    )
    fireEvent.click(screen.getByRole('button', { name: 'All' }))
    await waitFor(() => {
      expect(
        screen.getByText('Timeline information is temporarily unavailable.'),
      ).toBeInTheDocument()
    })

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    await waitFor(() => {
      expect(screen.getByText('Outpatient Nephrology Visit')).toBeInTheDocument()
    })
  })

  it('respects prefers-reduced-motion accessibility without breaking timeline rendering', async () => {
    const origMatchMedia = window.matchMedia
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
      seedMocks()
      render(
        <CohortProvider>
          <MemoryRouter initialEntries={['/patients/HP00037/timeline']}>
            <AppRoutes />
          </MemoryRouter>
        </CohortProvider>,
      )

      await waitFor(() => {
        expect(screen.getByText('Outpatient Nephrology Visit')).toBeInTheDocument()
      })
    } finally {
      window.matchMedia = origMatchMedia
    }
  })
})
