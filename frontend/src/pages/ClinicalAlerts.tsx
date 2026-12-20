import { OperationalRiskAlertsPanel } from '../components/alerts/OperationalRiskAlertsPanel'
import { AppShell } from '../components/layout/AppShell'

export function ClinicalAlerts() {
  return (
    <AppShell
      title="CKD Risk Alerts"
      subtitle="Risk overview and member-level deterioration alerts across the 100-member operational cohort."
      breadcrumbs={[{ label: 'Overview', to: '/' }, { label: 'Alerts' }]}
      hideSystemTelemetry
    >
      <OperationalRiskAlertsPanel />
    </AppShell>
  )
}
