# Azure production stack for Jarvis.
#
# Production moved off the GCP always-free e2-micro to an Azure free-account VM
# in India (staging stays on the GCP VM). This root module is the whole Azure
# footprint: resource group, one VNet/subnet/NSG, one static public IP, one VM,
# two P6 premium disks (OS + data), and one storage account used for backups.
#
# Deliberately local state (single operator, applied from one laptop, never from
# CI). deploy/azure/*.tfstate is gitignored — copy it somewhere safe after a
# successful apply: it is the only record of what exists and it holds no secrets
# beyond the SSH *public* key.

terraform {
  required_version = ">= 1.6.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  backend "local" {}
}

provider "azurerm" {
  features {}

  # Authentication comes from the Azure CLI session (`az login`) or from
  # ARM_* environment variables. The subscription is whatever that session or
  # ARM_SUBSCRIPTION_ID selects — set ARM_SUBSCRIPTION_ID explicitly when the
  # account has more than one subscription (the free account usually has one).
  #
  # A brand-new free subscription has no resource providers registered. The
  # provider only needs Microsoft.Compute, Microsoft.Network and
  # Microsoft.Storage; the setup wizard registers them before the first plan.
  resource_provider_registrations = "none"
}

locals {
  name_prefix = "${var.project}-${var.environment}"

  tags = merge(
    {
      app         = "jarvis"
      managed_by  = "terraform"
      environment = var.environment
    },
    var.tags,
  )
}
