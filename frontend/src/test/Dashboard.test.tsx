import { render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

import { AppRoutes } from '../App'
import { CohortProvider } from '../hooks/useCohort'
import * as patientService from '../services/patientService'

vi.mock('../services/patientService', () => ({
  fetchHealth: vi.fn(),
  fetchPatients: vi.fn(),
  fetchPatientDetail: vi.fn(),
  fetchClinicalTimeline: vi.fn(),
  fetchKidneyObservations: vi.fn(),
  fetchInsurance: vi.fn(),
}))

const MOCK_PATIENTS = [
  {
    patient_id: 'HP00037',
    patient_name: 'Kumar Balaji',
    date_of_birth: '1973-08-24',
    gender: 'Male',
    phone_number: '0000698120',
    blood_group: 'O+',
    registration_date: '2025-05-16',
    insurance_member_id: 'IM00031',
    insurance_provider: 'Vitality Test Insurance Co',
    policy_number: 'POL00103',
    clinical_event_count: 178,
    insurance_event_count: 5,
    undated_event_count: 0,
    first_event_date: '2024-11-17T00:00:00',
    last_event_date: '2026-11-17T00:00:00',
    data_quality_warnings_count: 1,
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
    clinical_event_count: 131,
    insurance_event_count: 0,
    undated_event_count: 0,
    first_event_date: '2024-02-01T08:15:00',
    last_event_date: '2024-02-01T08:15:00',
    data_quality_warnings_count: 5,
  },
]

function seedDefaultMocks() {
  vi.mocked(patientService.fetchHealth).mockResolvedValue({
    status: 'ok',
    catalog_reachable: true,
    namespace: 'predictmed',
    tables_available: ['patient_timeline', 'clinical_events', 'insurance_events', 'kidney_observations'],
  })
  vi.mocked(patientService.fetchPatients).mockResolvedValue({
    total: 2,
    pagination: { total: 2, limit: 100, offset: 0, returned: 2 },
    patients: MOCK_PATIENTS,
  })
  vi.mocked(patientService.fetchClinicalTimeline).mockResolvedValue({
    patient_id: 'HP00048',
    pagination: { total: 1, limit: 1000, offset: 0, returned: 1 },
    events: [
      {
        event_id: 'enc:ENC048',
        patient_id: 'HP00048',
        event_type: 'clinical',
        event_category: 'Encounter',
        event_date: '2024-02-01T08:15:00',
        event_date_raw: '2024-02-01 08:15:00',
        date_precision: 'datetime',
        source_table: 'encounters',
        source_record_id: 'ENC048',
        source_file: 'encounters.csv',
        source_row_number: 1,
        encounter_id: 'ENC048',
        title: 'Outpatient Visit',
        description: 'No dx or rx recorded',
        structured_data: {},
        original_values: {},
        ingestion_source: 'phase3_batch',
        ingested_at: '2026-12-08T17:56:50Z',
      },
    ],
  })
  vi.mocked(patientService.fetchKidneyObservations).mockResolvedValue({
    patient_id: 'HP00037',
    summary: {
      total_observations: 3,
      distinct_test_codes: ['EGFR', 'NA', 'UPROT_DS'],
      qualitative_count: 1,
      missing_reference_range_count: 1,
      missing_result_flag_count: 1,
    },
    pagination: { total: 3, limit: 2000, offset: 0, returned: 3 },
    observations: [
      {
        result_id: 'R1',
        event_id: 'labres:R1',
        patient_id: 'HP00037',
        lab_report_id: 'LABR1',
        encounter_id: 'ENC1',
        observed_at: '2025-08-01T09:11:00',
        observed_at_raw: '2025-08-01 09:11:00',
        test_code: 'NA',
        test_name: 'Serum Sodium',
        result_value: 138,
        result_text: null,
        unit: 'mmol/L',
        unit_normalized: 'mmol/l',
        reference_range: '135-145',
        result_flag: 'Normal',
        test_method: 'ISE',
        source_table: 'lab_results',
        source_file: 'lab_results.csv',
        source_row_number: 1,
        ingestion_source: 'phase3_batch',
        ingested_at: '2026-12-08T17:56:53Z',
      },
      {
        result_id: 'R2',
        event_id: 'labres:R2',
        patient_id: 'HP00037',
        lab_report_id: 'LABR1',
        encounter_id: 'ENC1',
        observed_at: '2025-08-01T09:11:00',
        observed_at_raw: '2025-08-01 09:11:00',
        test_code: 'UPROT_DS',
        test_name: 'Urine Protein (Dipstick)',
        result_value: null,
        result_text: 'Negative',
        unit: null,
        unit_normalized: null,
        reference_range: null,
        result_flag: null,
        test_method: 'Dipstick (qualitative)',
        source_table: 'lab_results',
        source_file: 'lab_results.csv',
        source_row_number: 2,
        ingestion_source: 'phase3_batch',
        ingested_at: '2026-12-08T17:56:53Z',
      },
      {
        result_id: 'R3',
        event_id: 'labres:R3',
        patient_id: 'HP00037',
        lab_report_id: 'LABR1',
        encounter_id: 'ENC1',
        observed_at: '2025-08-01T09:11:00',
        observed_at_raw: '2025-08-01 09:11:00',
        test_code: 'EGFR',
        test_name: 'Estimated GFR',
        result_value: 62,
        result_text: null,
        unit: 'mL/min/1.73 m2',
        unit_normalized: 'ml/min/1.73 m2',
        reference_range: '>=60',
        result_flag: 'Normal',
        test_method: 'CKD-EPI',
        source_table: 'lab_results',
        source_file: 'lab_results.csv',
        source_row_number: 3,
        ingestion_source: 'phase3_batch',
        ingested_at: '2026-12-08T17:56:53Z',
      },
    ],
  })
  vi.mocked(patientService.fetchPatientDetail).mockResolvedValue({
    ...MOCK_PATIENTS[1],
    address: 'Kochi',
    data_quality_warnings: [
      'No diagnosis records present for this patient.',
      'No prescription records present for this patient.',
    ],
    source_traceability: {},
    source_file: 'patients.csv',
    source_row_number: 19,
    updated_at: '2026-12-08T17:56:46Z',
  })
  vi.mocked(patientService.fetchInsurance).mockResolvedValue({
    patient_id: 'HP00048',
    has_insurance: false,
    insurance_member_id: null,
    insurance_provider: null,
    policy_number: null,
    pagination: { total: 0, limit: 200, offset: 0, returned: 0 },
    events: [],
  })
}

function renderRoute(initialEntry: string) {
  return render(
    <CohortProvider>
      <MemoryRouter initialEntries={[initialEntry]}>
        <AppRoutes />
      </MemoryRouter>
    </CohortProvider>,
  )
}

describe('PredictMed Frontend Stage 1', () => {
  it('renders PREDICTMED branding and all 8 sidebar navigation items', async () => {
    seedDefaultMocks()
    renderRoute('/')

    expect(screen.getByText('PREDICTMED')).toBeInTheDocument()
    expect(screen.getByText('Agentic AI for CKD Deterioration Detection')).toBeInTheDocument()

    for (const label of [
      'Overview',
      'Patient Directory',
      'Patient Timeline',
      'Kidney Monitoring',
      'Clinical Alerts',
      'Insurance',
      'Care Manager Reviews',
      'Settings',
    ]) {
      expect(screen.getByRole('link', { name: label })).toBeInTheDocument()
    }

    await waitFor(() => {
      expect(screen.getByText('Kumar Balaji')).toBeInTheDocument()
    })
  })

  it('preserves missing diagnoses, prescriptions, and unlinked insurance for HP00048', async () => {
    seedDefaultMocks()
    renderRoute('/patients/HP00048')

    await waitFor(() => {
      expect(screen.getByText('No diagnosis records present')).toBeInTheDocument()
    })
    expect(screen.getByText('No prescription records present')).toBeInTheDocument()
    expect(screen.getByText('No linked insurance coverage')).toBeInTheDocument()
    expect(screen.getByText('0000650947')).toBeInTheDocument()
  })

  it('renders qualitative UPROT_DS, literal NA, and verbatim eGFR units cleanly', async () => {
    seedDefaultMocks()
    renderRoute('/patients/HP00037/kidney')

    await waitFor(() => {
      expect(screen.getByText('Estimated GFR (eGFR)')).toBeInTheDocument()
    })
    expect(screen.getAllByText('Negative').length).toBeGreaterThan(0)
    expect(screen.getAllByText('mL/min/1.73 m2').length).toBeGreaterThan(0)
    expect(screen.getAllByText('NA').length).toBeGreaterThan(0)
  })

  it('keeps Clinical Alerts and Care Manager Reviews free of fake risk scores or assignments', async () => {
    seedDefaultMocks()
    renderRoute('/alerts')

    await waitFor(() => {
      expect(screen.getByText('Future AI Functionality • Not Yet Implemented')).toBeInTheDocument()
    })
    expect(screen.getByText('0 (Disabled in Stage 1)')).toBeInTheDocument()

    renderRoute('/reviews')
    await waitFor(() => {
      expect(screen.getByText('No Review History Available')).toBeInTheDocument()
    })
  })
})
