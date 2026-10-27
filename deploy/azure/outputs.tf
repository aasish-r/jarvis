output "public_ip" {
  description = "Static public IPv4 of the production VM — the value GoDaddy's @ and www A records must point at."
  value       = azurerm_public_ip.this.ip_address
}

output "ssh_user" {
  description = "Admin user for SSH (key auth only)."
  value       = var.admin_username
}

output "vm_name" {
  description = "Azure VM name."
  value       = azurerm_linux_virtual_machine.jarvis.name
}

output "resource_group" {
  description = "Resource group holding every resource in this stack."
  value       = azurerm_resource_group.this.name
}

output "storage_account" {
  description = "Storage account for the optional Azure Blob backup target and boot diagnostics."
  value       = azurerm_storage_account.backups.name
}

output "location" {
  description = "Azure region in use."
  value       = var.location
}

output "backup_target" {
  description = "Where the daily DB backup currently goes (gcs | azure)."
  value       = var.backup_target
}

output "ssh_public_key_path" {
  description = "Expanded path of the SSH public key installed on the VM. The private key (same path without .pub) is what the deploy scripts use."
  value       = pathexpand(var.ssh_public_key_path)
}

output "ssh_command" {
  description = "Ready-to-run SSH command (private key is derived from ssh_public_key_path)."
  value       = "ssh -i ${trimsuffix(pathexpand(var.ssh_public_key_path), ".pub")} ${var.admin_username}@${azurerm_public_ip.this.ip_address}"
}

output "gcs_backup_bucket" {
  description = "Existing GCS bucket used when backup_target = gcs (so the Azure scripts can restore/verify without re-reading tfvars)."
  value       = var.gcs_backup_bucket
}

output "gcp_project_id" {
  description = "GCP project for the GCS backup target (CLOUDSDK_CORE_PROJECT on the VM)."
  value       = var.gcp_project_id
}
