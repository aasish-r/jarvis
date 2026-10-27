variable "project" {
  description = "Project slug used in every resource name (lowercase, no spaces)."
  type        = string
  default     = "jarvis"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,20}$", var.project))
    error_message = "project must be lowercase alphanumeric/hyphen, 2-21 chars, starting with a letter."
  }
}

variable "environment" {
  description = "Environment slug used in resource names and tags."
  type        = string
  default     = "prod"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,10}$", var.environment))
    error_message = "environment must be lowercase alphanumeric/hyphen, 2-11 chars, starting with a letter."
  }
}

variable "location" {
  description = "Azure region. southindia measured ~46 ms TCP RTT from the operator's machine vs ~69 ms for centralindia; both offer the free-tier B2ats_v2 size. Change only with a measurement to back it."
  type        = string
  default     = "southindia"
}

variable "vm_size" {
  description = "Azure VM size. Standard_B2ats_v2 (2 vCPU burstable, 1 GiB, AMD) is one of the three sizes the free account covers for 750 h/month. A larger size is billed."
  type        = string
  default     = "Standard_B2ats_v2"
}

variable "admin_username" {
  description = "Linux admin user created on the VM (SSH key auth only, password login disabled)."
  type        = string
  default     = "jarvis"
}

variable "ssh_public_key_path" {
  description = "Path to the SSH public key that gets installed for the admin user. `~` is expanded. The matching private key is used by the Makefile/deploy scripts (strip .pub) and stored as the AZURE_SSH_KEY GitHub secret."
  type        = string
  default     = "~/.ssh/jarvis_azure_ed25519.pub"
}

variable "ssh_cidr" {
  description = "CIDR allowed to reach TCP/22 (NSG source). Use the operator's public IP as /32 — never 0.0.0.0/0. Find it with: curl -s https://api.ipify.org"
  type        = string

  validation {
    condition     = can(cidrhost(var.ssh_cidr, 0))
    error_message = "ssh_cidr must be a valid CIDR block, e.g. 203.0.113.7/32."
  }
}

variable "os_disk_size_gb" {
  description = "OS disk size. 64 GiB is the P6 size and one of the two P6 disks the free account covers for 12 months."
  type        = number
  default     = 64

  validation {
    condition     = var.os_disk_size_gb == 64
    error_message = "Keep the OS disk at 64 GiB (P6): the free account covers exactly two 64 GiB P6 disks; anything larger is billed."
  }
}

variable "data_disk_size_gb" {
  description = "Data disk size (SQLite + swap). 64 GiB is the second free P6 disk."
  type        = number
  default     = 64

  validation {
    condition     = var.data_disk_size_gb == 64
    error_message = "Keep the data disk at 64 GiB (P6): the free account covers exactly two 64 GiB P6 disks; anything larger is billed."
  }
}

variable "backup_target" {
  description = "Where the daily DB backup goes. gcs (default) reuses the existing GCP bucket and restore path; the VM already carries a GCP service-account key for comment attachments, so no new credential is needed. azure uses the VM's managed identity + the storage account below (14 daily + 6 weekly; the free account's 5 GB LRS blob covers it)."
  type        = string
  default     = "gcs"

  validation {
    condition     = contains(["gcs", "azure"], var.backup_target)
    error_message = "backup_target must be gcs or azure."
  }
}

variable "gcp_project_id" {
  description = "GCP project that holds the existing backups/comments buckets. Only used for the GCS backup target's CLOUDSDK_CORE_PROJECT and for documentation; changing it does not touch GCP resources."
  type        = string
  default     = "jarvis-495510"
}

variable "gcs_backup_bucket" {
  description = "Existing GCS bucket for production DB backups (the one the GCP VM wrote to). Object naming stays YYYY-MM-DD.db so `make db-pull` / `make db-restore` keep working after cutover."
  type        = string
  default     = "jarvis-495510-backups"
}

variable "tags" {
  description = "Extra tags merged onto every resource."
  type        = map(string)
  default     = {}
}
