import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom'

import { CohortProvider } from './hooks/useCohort'
import { AboutPredictMed } from './pages/AboutPredictMed'
import { AgentActivity } from './pages/AgentActivity'
import { CareManagerReviews } from './pages/CareManagerReviews'
import { CkdRiskAndInsights } from './pages/CkdRiskAndInsights'
import { ClinicalAlerts } from './pages/ClinicalAlerts'
import { Insurance } from './pages/Insurance'
import { KidneyMonitoring } from './pages/KidneyMonitoring'
import { NotFound } from './pages/NotFound'
import { Overview } from './pages/Overview'
import { PatientDetails } from './pages/PatientDetails'
import { Patients } from './pages/Patients'
import { PatientTimeline } from './pages/PatientTimeline'
import { Settings } from './pages/Settings'

function RedirectToRiskInsights() {
  const { search } = useLocation()
  return <Navigate to={`/ckd-risk-insights${search}`} replace />
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<Overview />} />
      <Route path="/patients" element={<Patients />} />
      <Route path="/patients/:patientId" element={<PatientDetails />} />
      <Route path="/timeline" element={<PatientTimeline />} />
      <Route path="/patients/:patientId/timeline" element={<PatientTimeline />} />
      <Route path="/kidney-health" element={<KidneyMonitoring />} />
      <Route path="/kidney" element={<KidneyMonitoring />} />
      <Route path="/patients/:patientId/kidney" element={<KidneyMonitoring />} />
      <Route path="/ckd-risk-insights" element={<CkdRiskAndInsights />} />
      <Route path="/risk-assessment" element={<RedirectToRiskInsights />} />
      <Route path="/ai-insights" element={<RedirectToRiskInsights />} />
      <Route path="/agent-activity" element={<AgentActivity />} />
      <Route path="/alerts" element={<ClinicalAlerts />} />
      <Route path="/insurance" element={<Insurance />} />
      <Route path="/patients/:patientId/insurance" element={<Insurance />} />
      <Route path="/reviews" element={<CareManagerReviews />} />
      <Route path="/about" element={<AboutPredictMed />} />
      <Route path="/settings" element={<Settings />} />
      <Route path="*" element={<NotFound />} />
    </Routes>
  )
}

export function App() {
  return (
    <CohortProvider>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </CohortProvider>
  )
}

export default App
