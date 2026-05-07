# Email notification channel — reused by any future monitoring/billing alerts.
# The billing budget that originally owned this was removed after the
# billingbudgets API repeatedly rejected our requests with 400. Budget is
# now set manually in the Cloud Console.
resource "google_monitoring_notification_channel" "email" {
  display_name = "Jarvis budget alerts"
  type         = "email"
  labels = {
    email_address = var.budget_alert_email
  }
}
