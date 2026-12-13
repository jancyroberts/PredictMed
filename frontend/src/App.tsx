import { BrowserRouter, Route, Routes } from 'react-router-dom'

import { CohortProvider } from './hooks/useCohort'
import { CareManagerReviews } from './pages/CareManagerReviews'
import { ClinicalAlerts } from './pages/ClinicalAlerts'
import { Insurance } from './pages/Insurance'
import { KidneyMonitoring } from './pages/KidneyMonitoring'
import { NotFound } from './pages/NotFound'
import { Overview } from './pages/Overview'
import { PatientDetails } from './pages/PatientDetails'
import { Patients } from './pages/Patients'
import { PatientTimeline } from './pages/PatientTimeline'
import { Settings } from './pages/Settings'

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<Overview />} />
      <Route path="/patients" element={<Patients />} />
      <Route path="/patients/:patientId" element={<PatientDetails />} />
      <Route path="/timeline" element={<PatientTimeline />} />
      <Route path="/patients/:patientId/timeline" element={<PatientTimeline />} />
      <Route path="/kidney" element={<KidneyMonitoring />} />
      <Route path="/patients/:patientId/kidney" element={<KidneyMonitoring />} />
      <Route path="/alerts" element={<ClinicalAlerts />} />
      <Route path="/insurance" element={<Insurance />} />
      <Route path="/patients/:patientId/insurance" element={<Insurance />} />
      <Route path="/reviews" element={<CareManagerReviews />} />
      <Route path="/settings" element={<Settings />} />
      <Route path="*" element={<NotFound />} />
    </Routes>
  )
}

export default function App() {
  return (
    <CohortProvider>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </CohortProvider>
  )
}
