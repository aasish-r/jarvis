data "google_billing_account" "account" {
  billing_account = var.billing_account_id
}

resource "google_monitoring_notification_channel" "email" {
  display_name = "Jarvis budget alerts"
  type         = "email"
  labels = {
    email_address = var.budget_alert_email
  }
}

resource "google_billing_budget" "jarvis" {
  billing_account = data.google_billing_account.account.id
  display_name    = "Jarvis monthly budget"

  budget_filter {
    projects = ["projects/${var.project_id}"]
  }

  amount {
    specified_amount {
      currency_code = "USD"
      units         = "5"
    }
  }

  threshold_rules {
    threshold_percent = 0.5
  }
  threshold_rules {
    threshold_percent = 0.9
  }
  threshold_rules {
    threshold_percent = 1.0
  }

  all_updates_rule {
    monitoring_notification_channels = [google_monitoring_notification_channel.email.id]
    disable_default_iam_recipients   = true
  }
}
