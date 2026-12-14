# Production on Azure — setup, cutover, operations, rollback

Audience: the operator (you). Concrete > comprehensive. This is the manual
counterpart to `deploy/azure/**`; everything a script can do is a Make target,
everything only a human can do is a numbered step here.

Related: `docs/runbook/deployment.md` (original GCP design),
`docs/adr/0033-staging-environment-on-the-production-vm.md` (staging on the GCP
VM), `deploy/README.md` (command index).

---

## 1. What this is

Production moves from the GCP always-free `e2-micro` (US) to an **Azure free
account VM in India** (`southindia`). **Staging stays on the GCP VM** — it is a
second Docker Compose project there and nothing about it changes. GCP production
is stopped (not destroyed) at cutover, so it is the instant rollback.

```
                         https://jarvis-assist.help
                                    │
                     GoDaddy A @ → Azure static IP (after cutover)
                                    ▼
   Azure Standard_B2ats_v2 · southindia · Ubuntu 22.04 · 1 GiB
   ├── Caddy (systemd) :80 :443 ── auto-TLS (Let's Encrypt HTTP-01)
   │       └── reverse_proxy → 127.0.0.1:8000
   ├── Docker container `jarvis`  (image pulled anonymously from GCP Artifact Registry)
   │       ├── FastAPI :8000, SQLite at /mnt/data/jarvis.db (data disk, P6 64 GiB)
   │       ├── 2 GiB swapfile on the data disk, vm.swappiness=10
   │       └── /etc/jarvis/.env  ← rendered from GCP Secret Manager on this laptop
   │           /etc/jarvis/gcp-sa.json ← GCP runtime key (GCS comment attachments
   │                                       + GCS DB backups; no GCP metadata ADC here)
   ├── jarvis-backup.timer     daily backup (target: GCS by default, Azure Blob optional)
   ├── jarvis-watchdog.timer   every 2 min; 3 consecutive failures restart jarvis.service
   └── jarvis-prune.timer      daily docker image prune

   GCP e2-micro (us-central1) — STAGING ONLY after cutover
   ├── jarvis-staging.service  → https://staging.jarvis-assist.help
   ├── jarvis.service          DISABLED at cutover (rollback snapshot; data disk kept)
   └── GCS buckets             backups + comment attachments (still used by prod!)
```

Why this shape:

- **Cross-provider split**: Azure's 12-month free account gives a 2 vCPU/1 GiB VM
  plus two 64 GiB premium disks in India (≈46 ms measured RTT vs ≈69 ms for
  centralindia, and ~220 ms to the old US GCP VM). GCP's always-free `e2-micro`
  cannot be duplicated (one per billing account), so it stays as the staging host.
- **Same domain**: `jarvis-assist.help` does not change, so Google OAuth redirect
  URIs, VAPID/web-push keys, the JWT secret and browser sessions all keep working.
  No application changes are required.
- **One build, two environments**: CI still builds and pushes `sha-<full-sha>` to
  GCP Artifact Registry. The Azure VM pulls that image anonymously, so production
  keeps deploying promoted staging-tested images and never rebuilds on the VM.
- **Data safety**: the SQLite DB moves once (write pause), backups keep going to
  GCS by default, and the GCP prod database remains on its data disk as the
  rollback copy.

---

## 2. Cost

Azure free account (12 months from sign-up; services can be created in any
region — see [Microsoft Learn: create free services](https://learn.microsoft.com/en-us/azure/cost-management-billing/manage/create-free-services) and the
[free account FAQ](https://azure.microsoft.com/pricing/purchase-options/azure-account)):

| Item | Free allowance | This stack |
|---|---|---|
| VM | 750 h/month of `B1S` / `B2pts_v2` / `B2ats_v2` | one `Standard_B2ats_v2`, always on (≈730 h/mo) — **$0** |
| Disks | 2 × P6 premium SSD (64 GiB each) | OS disk 64 GiB + data disk 64 GiB — **$0** |
| Storage | 5 GB LRS hot block blob | optional Azure Blob backup target only (~1.5 GB max) — **$0** |
| Egress | 100 GB/month outbound | app + image pulls ≪ 100 GB — **$0** |
| Managed identity, VNet, NSG, resource group, boot diagnostics | no charge | **$0** |
| **Static public IPv4** | **not free** | **≈$0.005–0.006/h ≈ $3.65–4.40/month — the only billed line** |

So the expected bill is **~$4/month** (plus tax), not $0. Guardrails that keep it
that way:

- Do **not** create a load balancer, NAT gateway, Azure DNS zone, additional
  public IPs, a second VM, or a Log Analytics workspace for this stack. A Standard
  public IP attached to the VM is what provides outbound connectivity; no NAT
  gateway is needed.
- Keep both disks at exactly 64 GiB (`os_disk_size_gb` / `data_disk_size_gb`
  variables refuse other values). Keep the VM at a free-tier size.
- **Upgrade the free account to pay-as-you-go before day 30.** The free-account
  subscription is disabled when the 30-day period ends; upgrading keeps the
  12-month free services and is required for the VM to keep running. Do this in
  Azure portal → Subscriptions → your subscription → **Upgrade**.
- Set a budget alert (free): Azure portal → Cost Management → Budgets → create a
  monthly budget of **$5** with email alerts at 50/80/100 %. This is the early
  warning for accidental billed resources.
- **After 12 months** the free services end (two P6 disks ≈ $9.19/month each,
  VM ≈ $9.7/month, IPv4 ≈ $4.4/month → roughly $32/month). That is the planned
  checkpoint: either accept the bill, shrink disks to Standard SSD/HDD, or move
  production back to GCP `e2-micro` (the rollback procedure below is the template;
  staging already lives there).

Verify the SKU is really free-eligible in the portal: the free-tier label shows
on the VM size picker. Post-login sanity check:

```bash
az vm list-skus --location southindia --size Standard_B2ats_v2 -o table
az vm list-usage   --location southindia -o table | grep -iE "Basv2|Total Regional"
```

---

## 3. Prerequisites (human)

1. **Azure account.** Sign up at <https://azure.microsoft.com/pricing/purchase-options/azure-account>
   ("Start free"). A credit card is required for identity verification; free
   services do not charge it. Then **upgrade to pay-as-you-go within 30 days**
   (portal → Subscriptions → Upgrade) or the subscription disables itself.
2. **Azure CLI on the laptop** (macOS):

   ```bash
   brew install azure-cli     # or: curl -sL https://aka.ms/InstallAzureCLIDeb | sudo bash
   az login                   # opens a browser; sign in with the free-account identity
   az account show            # confirm the right subscription is active
   ```
3. **GCP access still working** from the laptop: `gcloud auth list` shows your
   account and `gcloud config get-value project` is `jarvis-495510`. This is used
   for the one-time Artifact Registry toggle, the runtime service-account key, and
   the DB migration.
4. **GitHub CLI authenticated** with repo access: `gh auth status`, and the
   repository has a `production` environment (it does — the existing workflows use it).
5. **SSH key** for the VM: the wizard generates `~/.ssh/jarvis_azure_ed25519` if
   missing. Only the public key goes into Terraform/state; the private key stays on
   the laptop and is used by the manual `make azure-*` commands. CI does **not**
   use SSH (the NSG allows port 22 only from your IP): it deploys through Azure
   OIDC + VM Run Command — see §4d.
6. **Quota check (the most likely first-apply failure).** A brand-new free
   subscription often starts with **0 vCPUs in the `Basv2` family**, which is
   exactly `Standard_B2ats_v2`:

   ```bash
   deploy/scripts/azure-preflight.sh          # report
   deploy/scripts/azure-preflight.sh --register  # also register the 3 resource providers
   az vm list-usage --location southindia -o table | grep -iE "Basv2|Total Regional"
   ```

   If `Standard Basv2 Family vCPUs` is 0: Azure portal → **Subscriptions → Usage +
   quotas → Compute →** select `southindia` → `Standard Basv2 Family vCPUs` →
   **Request quota → 2** (tickets are usually granted quickly). Fallback: use
   `Standard_B1s` (Bsv1 family, 1 vCPU, 1 GiB) by setting `vm_size = "Standard_B1s"`
   in `deploy/azure/terraform.tfvars`; request that family's quota instead if *it*
   is the one that is zero.
7. **GoDaddy access** for `jarvis-assist.help` (nameservers
   `ns17/ns18.domaincontrol.com`). The cutover changes two A records (`@` and
   `www`).

---

## 4. Provision (wizard or manual)

The wizard performs steps 4–10 interactively and is the recommended path:

```bash
deploy/scripts/azure-setup-wizard.sh
```

Manual path, if you prefer to drive each command:

```bash
cp deploy/azure/terraform.tfvars.example deploy/azure/terraform.tfvars
$EDITOR deploy/azure/terraform.tfvars   # ssh_public_key_path + ssh_cidr are required
deploy/scripts/azure-preflight.sh --register
make azure-init
make azure-plan                          # review: 1 RG, VNet/subnet/NSG, PIP, NIC, VM, 2 disks, storage account
make azure-apply                         # ~5–10 min first time
make azure-output                        # public_ip, ssh_user, storage_account, ...
```

State is **local** (`deploy/azure/terraform.tfstate`, gitignored). After a
successful apply, copy that file somewhere safe (1Password / encrypted backup): it
is the only record of the stack and holds no secrets beyond the SSH public key.
`deploy/azure/.terraform.lock.hcl` is committed and pins the providers.

What Terraform creates (all free-tier except the IPv4): a resource group,
VNet + subnet + NSG (80/443 from internet, 22 only from `ssh_cidr`), a Standard
static public IP, a NIC, one `Standard_B2ats_v2` Ubuntu 22.04 VM with system-assigned
managed identity and manual (no auto) patching, a `Premium_LRS` 64 GiB OS disk, a
prevent-destroy `Premium_LRS` 64 GiB data disk at LUN 0, and a private
`StorageV2/LRS` storage account + container (for the optional Azure Blob backup
target and boot diagnostics) with the identity granted `Storage Blob Data
Contributor`.

The data-disk mount is static: Terraform attaches the disk at LUN 0; the VM's
`mount-data-disk.sh` resolves the Azure per-LUN symlink
(`/dev/disk/azure/scsi1/lun0` → the Terraform-managed disk), formats it once
(ext4, label `jarvis-data`), and persists the filesystem **UUID** in `/etc/fstab`,
so a kernel rename of `/dev/sdX` can never mount the wrong device at `/mnt/data`.

Cloud-init (first boot only) installs Docker + compose, Caddy, the Azure CLI and
the Google Cloud SDK, mounts the data disk at `/mnt/data`, creates the 2 GiB
swapfile (`vm.swappiness=10`), caps journald at 200 MB, freezes apt/unattended
upgrades, and installs the systemd units. It **does not start** `jarvis.service`
or `caddy.service`.

### 4a. Make the image repository publicly pullable (one-time)

The image keeps being built/pushed to the private GCP Artifact Registry by CI. The
Azure VM has no GCP identity, so the repository must be anonymously pullable:

```bash
gcloud artifacts repositories add-iam-policy-binding jarvis \
  --location=us-central1 --member=allUsers --role=roles/artifactregistry.reader
```

Rollback (return to private): same command with `remove-iam-policy-binding`.

**Understand what this means:** anyone on the internet can pull the image and
inspect the application code/build output. The image contains **no secrets**
(secrets are env vars pushed separately), but this does make the app source
publicly readable. Accept it, or replace this mechanism with a private registry
authenticated via a pull token (more moving parts). Verify anonymous pulls, and
fail loudly if not public, with:

```bash
IMAGE_BASE=us-central1-docker.pkg.dev/jarvis-495510/jarvis/jarvis \
TAG=sha-$(git rev-parse HEAD) deploy/scripts/azure-check-gar-public.sh
```

That is the exact probe `docker pull` performs (anonymous token + manifest HEAD);
the deploy workflow runs it before every Azure deploy. Note that GCP egress for
the image pull (~400 MB first time, layers after that) is billed at normal GCP
egress rates once past the 1 GB/month free allowance — a few cents per deploy.

### 4b. GCP runtime service-account key (comment attachments + GCS backups)

The app stores **comment image attachments in GCS** and (by default) **DB backups
in GCS**. On GCP this works through the VM's metadata-server credentials; the
Azure VM has none. Therefore the Azure VM needs a GCP service-account JSON key.
One-time, from the laptop:

```bash
SA=jarvis-azure-runtime
gcloud iam service-accounts create "$SA" \
  --display-name="Jarvis Azure VM runtime (production)"
SA_EMAIL="${SA}@jarvis-495510.iam.gserviceaccount.com"

# Comment attachments: read/write/delete objects in the comments bucket.
gcloud storage buckets add-iam-policy-binding gs://jarvis-495510-comments \
  --member="serviceAccount:${SA_EMAIL}" --role=roles/storage.objectAdmin

# DB backups (default backup target).
gcloud storage buckets add-iam-policy-binding gs://jarvis-495510-backups \
  --member="serviceAccount:${SA_EMAIL}" --role=roles/storage.objectUser

mkdir -p deploy/azure/.secrets && chmod 700 deploy/azure/.secrets
gcloud iam service-accounts keys create deploy/azure/.secrets/gcp-runtime-sa.json \
  --iam-account="$SA_EMAIL"
chmod 600 deploy/azure/.secrets/gcp-runtime-sa.json
```

`deploy/azure/.secrets/` is gitignored. `make azure-env-push` copies this file to
`/etc/jarvis/gcp-sa.json` (0600) on the VM and sets
`GOOGLE_APPLICATION_CREDENTIALS=/etc/jarvis/gcp-sa.json` (the compose file mounts it
read-only; the app's `google.auth.default()` signs URLs with it locally, so no
`iam.serviceAccountTokenCreator` self-binding is needed — unlike on GCP).

Rotation: create a new key for the same SA, replace the local file, run
`make azure-env-push && make azure-restart`, then delete the old key
(`gcloud iam service-accounts keys list --iam-account="$SA_EMAIL"`). Keys are
long-lived credentials: keep the file safe and rotate yearly.

### 4c. Push secrets and the first image (pre-cutover, no DNS involved)

```bash
make azure-bootstrap     # wait for cloud-init, install/refresh VM files (idempotent)
make azure-env-push      # GCP Secret Manager -> /etc/jarvis/.env + gcp-sa.json
make azure-deploy        # pin current main image, pull, start, verify 127.0.0.1:8000
make azure-health        # full local health report
```

Secrets are never stored in GitHub or the repo: `azure-env-push` reads the same
names `deploy/vm/load-env.sh` uses from Secret Manager with your gcloud auth and
streams them over SSH. The VM deliberately has **no** load-env-from-cloud step
(`jarvis.service` `ExecStartPre` only validates the files exist).

Pre-cutover smoke check is local, because the domain still points at GCP:

```bash
deploy/scripts/azure-ssh.sh 'curl -fsS http://127.0.0.1:8000/api/health'
```

### 4d. GitHub OIDC for CI deploys (one-time, no stored credentials)

The VM's NSG allows SSH only from your IP, so the `deploy-prod` workflow must not
depend on port 22. It authenticates with a short-lived GitHub OIDC token and runs
the deploy through **Azure VM Run Command** (an Azure control-plane action).

One-time setup (requires `az login` + `gh auth login`):

```bash
deploy/scripts/azure-github-oidc-setup.sh
```

It creates/reuses a Microsoft Entra app `jarvis-github-deploy`, adds a federated
credential for this repo's `production` environment only (which GitHub limits to
`v*` tags), grants
`Virtual Machine Contributor` on the resource group, and sets the production
environment variables `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`,
`AZURE_SUBSCRIPTION_ID`, `AZURE_RESOURCE_GROUP`, `AZURE_VM_NAME` (and removes the
old unused `AZURE_SSH_KEY` secret). Nothing long-lived is stored in GitHub.

---

## 5. Cut over

### 5.1 Database migration (brief production write pause)

```bash
make azure-db-migrate
```

Ansible-style sequence the script performs: fresh GCS backup on GCP → stop GCP
production container → `sqlite3 .backup` snapshot → checksum + integrity check
locally → install on `/mnt/data/jarvis.db` on Azure (stale `-wal`/`-shm` removed) →
start Azure app → wait for local health → verify DB → run one Azure backup → keep a
local copy under `data/azure-cutover/`.

It leaves **GCP production stopped** on purpose: two databases taking writes would
diverge before the DNS switch. Rollback at any point restarts GCP
(`deploy/scripts/azure-rollback.sh`; on an error mid-migration the script restarts
GCP automatically).

Why a pause is unavoidable: SQLite has no replica; the consistent way to copy a
live DB across clouds is to stop writers for the few seconds the `.backup` +
transfer takes (~72 MB).

### 5.2 DNS switch (GoDaddy)

Do this **a day before** if possible: lower the TTL on both records to `600`
seconds (GoDaddy minimum) to shorten propagation.

At cutover, in GoDaddy → DNS for `jarvis-assist.help`, change both records:

| Type | Name | Old value | New value | TTL |
|---|---|---|---|---|
| A | `@` | `34.42.9.11` (GCP static IP) | **`terraform output -raw public_ip`** | 600 |
| A | `www` | `34.42.9.11` | same Azure IP | 600 |

Leave `staging.jarvis-assist.help` pointing at the GCP IP — staging stays there.
Do not touch NS records (`ns17/ns18.domaincontrol.com`).

Then:

```bash
make azure-cutover-verify
```

This waits for `@` and `www` to resolve to the Azure IP on 1.1.1.1 and 8.8.8.8,
**only then** starts Caddy (starting it earlier would fail HTTP-01 against the old
GCP IP and burn Let's Encrypt's 5-failures-per-hour-per-hostname limit), waits for
the certificate, checks the certificate issuer, the http→https redirect and the SPA
page, then hands the production DuckDNS hostname to the Azure updater (disabling the
GCP updater first so the two cannot fight). `WAIT_SECONDS`/`CERT_WAIT_SECONDS` can
be raised if your resolver is slow.

If Caddy cannot get a cert: check `make azure-logs UNIT=caddy`, confirm
`curl -I http://jarvis-assist.help` reaches the Azure IP and port 80 is open
(NSG allows it), and confirm both A records changed.

### 5.3 Finalize (the point of no return, still reversible)

```bash
make azure-cutover-finalize
```

What it does after re-verifying HTTPS and that staging is healthy:

- GCP: `systemctl disable --now jarvis.service jarvis-backup.timer duckdns-update.timer`
  — **staging (`jarvis-staging.service`) is not touched**
- GitHub: `gh variable set PROD_DEPLOY_TARGET --body azure` so tag deploys target
  Azure from now on
- Verifies production health again

GCP resources are not destroyed: the VM, its data disk (pre-cutover DB), and the
GCS backup history remain the rollback path. Keep that in place for at least a
couple of weeks.

### 5.4 Post-cutover verification (manual, ~5 min)

1. Open <https://jarvis-assist.help>, log in (same account/password; JWT secret is
   unchanged).
2. Send an assistant message, then **attach an image to a comment** — this proves
   the GCP runtime key works (comment attachments are in GCS).
3. Open a page that uses Google Calendar if connected (Settings → Google Calendar);
   the OAuth client/redirect URI is unchanged.
4. Check a push notification still arrives (VAPID keys/domain unchanged).
5. Prove the CI deploy path once: `gh workflow run deploy-prod.yml --ref main`
   → the Azure job logs in with OIDC, deploys via VM Run Command, verifies the
   container is running `sha-<commit>`, and passes the HTTPS smoke test. Confirm
   `make azure-output` IP is the one DNS serves.
6. `make azure-health` and `make azure-status` for a clean local report.

---

## 6. Day-2 operations

| Task | Command |
|---|---|
| Deploy the current `main` image to prod | push a `v*` tag (CI) or `make azure-deploy` |
| Deploy/redeploy a specific image | `make azure-deploy TAG=v1.2.0` |
| Emergency build from this checkout | `make azure-deploy BUILD=1` (requires main/clean tree) |
| Status | `make azure-status` |
| Health report | `make azure-health` |
| App logs (follow) | `make azure-logs` (`UNIT=caddy` for Caddy) |
| SSH | `make azure-ssh` |
| Restart app | `make azure-restart` |
| Backup now | `make azure-backup` |
| Restore a GCS backup | `make azure-db-restore DATE=2026-10-20` or `LATEST=1` |
| Refresh VM-side files/units | `make azure-bootstrap` (idempotent, no restarts) |
| Rotate/update a secret | see below |

**How these targets find the VM** (`deploy/scripts/azure-lib.sh`): `AZURE_VM_HOST`
if set, else the Terraform output (state on this machine), else `az network
public-ip show` (needs `az login`), else a DNS lookup of `jarvis-assist.help`,
whose A record is the VM's static IP. The DNS fallback prints one line on stderr
and lets the targets work when the tenant blocks `az login` (AADSTS530035). User
and key default from `deploy/azure/variables.tf`. Do not use the fallback during
a cutover or rollback, when DNS may not point at the VM you mean; set
`AZURE_VM_HOST` then.

### Secrets

Secret Manager is the single source of truth (same names as
`deploy/vm/load-env.sh`). To rotate production on Azure:

```bash
# 1. write a new secret version (or use make secret-set for the GCP path)
printf '%s' 'new-value' | gcloud secrets versions add jarvis-llm-api-key --data-file=-
# 2. re-render and push /etc/jarvis/.env to the Azure VM
make azure-env-push
# 3. restart the app to pick it up
make azure-restart
```

`make secret-set` / `make secret-rotate-jwt` still target GCP (and staging); they do
not reach the Azure VM. After rotating the JWT secret or OAuth/VAPID/SMTP values,
run steps 2–3 above. `make azure-env-push` prints only the entry count, never values.

### Backups

| | Default (`backup_target = "gcs"`) | Optional (`backup_target = "azure"`) |
|---|---|---|
| Target | `gs://jarvis-495510-backups/YYYY-MM-DD.db` | private Blob container `backups/` |
| Retention | bucket lifecycle: 14 days (+ 14 versions) — unchanged from GCP days | 14 daily + 6 weekly, pruned by the script |
| Auth | `/etc/jarvis/gcp-sa.json` | VM system-assigned managed identity (`az login --identity`) |
| Restore | `make azure-db-restore DATE=...` — works on the existing bucket history | `az storage blob download --auth-mode login ...` on the VM, then install as `/mnt/data/jarvis.db` |
| Cost | GCS: negligible; cross-cloud egress ~72 MB/day (within Azure's free 100 GB/mo) | within free 5 GB LRS blob |

The default keeps the **existing restore path and bucket history**, which is why it
was chosen: after cutover `make db-pull` (laptop) and `make azure-db-restore` both
see continuous backups. The Azure storage account, its private container and the
managed-identity grant are still provisioned, so switching is a one-variable change
(`backup_target` in `deploy/azure/terraform.tfvars` + `make azure-apply` +
`make azure-bootstrap`) and then `make azure-backup` to prove it.

During cutover specifically: `azure-db-migrate` takes a fresh GCS backup **before**
stopping GCP, so the last GCP-era backup is the pre-migration snapshot; the GCP
bucket's 14-day lifecycle keeps that history; the Azure backups then continue in
the same bucket/prefix by date.

Restore drill (recommended once after cutover): `make azure-backup`, then
`make azure-db-restore LATEST=1` and confirm the app is healthy. This is a real
overwrite — do it at a quiet time, or trust the timestamped pre-restore copy the
script keeps.

### Patching (manual by design)

Automatic apt/unattended upgrades are frozen (masked timers +
`/etc/apt/apt.conf.d/99-jarvis-no-auto-upgrades`) and the VM is set to
`patch_mode=ImageDefault` (no Azure-orchestrated guest patching). The 2026-10 GCP
incident began with an apt window during peak use, so updates are scheduled by hand:

```bash
make azure-ssh
sudo apt-get update
sudo apt-get -y upgrade
sudo reboot            # only if the kernel/libc was updated; the app comes back via systemd
```

After a reboot: `make azure-status`; `jarvis.service` is enabled and starts, Caddy
is enabled, timers are enabled. (A reboot before cutover is harmless but Caddy is
not enabled yet, so no certificate churn.)

### Logs / limits / watchdog

- journald is capped at 200 MB (`journalctl -u jarvis|caddy|docker`); Docker uses
  `json-file` with `10m × 3` per container. Caddy access logs rotate daily/size via
  logrotate (`copytruncate`).
- `jarvis-watchdog.timer` checks `http://127.0.0.1:8000/api/health` every 2 minutes;
  **3 consecutive failures restart `jarvis.service`** and log to
  `journalctl -t jarvis-watchdog` + `/var/lib/jarvis-health/restarts.log`. It is
  inert until `/etc/jarvis/.env` and `/etc/jarvis/image.env` exist, and it can be
  parked with `sudo touch /etc/jarvis/watchdog.disabled`.
- `jarvis-prune.timer` runs `docker image prune -af` daily; deploys also prune after
  a successful smoke test.

---

## 7. Rollback (Azure → GCP)

Rollback restores the pre-cutover world: GCP prod units re-enabled, DNS back to the
GCP IP, `PROD_DEPLOY_TARGET=gcp`. It is a script because DNS is the only manual part:

```bash
deploy/scripts/azure-rollback.sh            # DNS + units, GCP DB as of cutover
deploy/scripts/azure-rollback.sh --with-db  # also copy today's Azure DB back to GCP
```

Decision table:

| Situation | Do |
|---|---|
| Azure VM broken before the DNS switch | `make azure-rollback` won't help (nothing moved). Fix/rebuild the Azure VM, or `make azure-db-migrate` again after a fix; GCP prod is already stopped only if the migration ran — if it did, `azure-db-migrate`'s error trap restarted it. |
| Problem after DNS switch, before finalize | Run `deploy/scripts/azure-rollback.sh` (it flips DNS back and restarts GCP). DNS TTL decides how quickly resolution settles. |
| Problem weeks after cutover | Rollback still works; add `--with-db` so messages written on Azure are copied back to GCP. Then re-deploy the current image to GCP (`gh workflow run deploy-prod.yml --ref <tag>` after the variable flip). |
| Data corrupted on Azure | Restore from backup instead (`make azure-db-restore DATE=...`); rollback is for moving hosts, not for recovering data. |

Manual pieces the script prints if you prefer to do it by hand:

1. `gh variable set PROD_DEPLOY_TARGET --body gcp` (or delete the variable — unset
   means gcp).
2. GoDaddy: `@` and `www` A records → GCP static IP
   (`gcloud compute instances describe jarvis-vm --zone=us-central1-a --format='get(networkInterfaces[0].accessConfigs[0].natIP)'`).
3. On the GCP VM: `sudo systemctl enable --now jarvis.service jarvis-backup.timer duckdns-update.timer`.
4. On Azure: stop `caddy`/`jarvis`, disable `duckdns-update.timer`,
   `jarvis-backup.timer`, `jarvis-watchdog.timer`, touch `/etc/jarvis/watchdog.disabled`.
5. `gh workflow run deploy-prod.yml --ref <tag>` to bring GCP to the same image.

After a successful rollback the Azure VM still bills its static IPv4. Stop the VM
in the portal (or `terraform destroy` after removing the data disk's
`prevent_destroy`) if it will not be used again.

---

## 8. Troubleshooting

| Symptom | Check / fix |
|---|---|
| `terraform apply`: quota / `SkuNotAvailable` | `deploy/scripts/azure-preflight.sh`; request `Basv2` vCPUs (or switch `vm_size` to `Standard_B1s`). Brand-new subscriptions often start at 0. |
| `terraform apply`: provider not registered | `deploy/scripts/azure-preflight.sh --register`. |
| `terraform apply`: `PrincipalNotFound` / role assignment fails right after VM creation | Azure's new managed identity has not propagated yet. Re-run `make azure-apply` (idempotent); it succeeds on the second pass. |
| SSH times out after apply | cloud-init can take ~10 min; wait. `make azure-bootstrap` waits and then installs. If it never comes up, check the VM's boot diagnostics in the portal (serial log), and confirm your current public IP still matches `ssh_cidr` (mobile networks rotate IPs — update the tfvar + `make azure-apply`). |
| `azure-bootstrap`: `/dev/disk/azure/scsi1/lun0` missing | data disk attach is still in progress; re-run. If it persists, check the disk attachment in the portal. |
| Deploy fails: `unauthorized`/`denied` while pulling | Artifact Registry is not public yet — run the one-time `add-iam-policy-binding` command (step 4a). The error message repeats it. |
| Deploy fails: `manifest unknown` | The tagged commit was never built — push it to `main` first (CI builds `sha-<sha>`), then re-tag. |
| App container unhealthy | `make azure-logs`; usual suspects: missing env keys (`make azure-env-push`), missing `gcp-sa.json`, DB permissions on `/mnt/data`, cold boot >5 min (the watchdog only restarts after 3×5 s failures, 2 min apart). |
| `/api/health` OK but attachments fail | The GCP key/roles are wrong: re-run step 4b, then `make azure-env-push && make azure-restart`; check `sudo ls -l /etc/jarvis/gcp-sa.json` is 0600 root and the container has the mount. |
| Caddy can't get a cert | DNS still on GCP, port 80 blocked, Caddy started too early, or LE failed-validation limit hit (wait ≤1 h; restart Caddy after DNS is correct: `sudo systemctl restart caddy`). |
| Watchdog restarted the app unexpectedly | `journalctl -t jarvis-watchdog`; if you intentionally stopped it, park the watchdog (`touch /etc/jarvis/watchdog.disabled`). |
| OOM / slow responses | `make azure-health` (swap in use = memory pressure). 1 GiB is tight by design; the swapfile is 2 GiB and swappiness 10. |
| Azure surprise charge | Cost Management → Cost analysis; delete anything the guardrails forbade; static IPv4 is expected. |

---

## 9. Security posture

- SSH key-only (`disable_password_authentication`), root login disabled, NSG 22
  only from `ssh_cidr`; only 80/443 are public.
- No secrets in git, GitHub (except the deploy private key in the `production`
  environment secret), Docker image, or Terraform state. Secrets live in GCP
  Secret Manager and on the VM in `/etc/jarvis/.env` (0600 root) only.
- Backups are private (GCS bucket has public-access-prevention; Blob container is
  private). The image repository is deliberately public (see 4a) — code exposure,
  no secrets.
- The GCP runtime key is a long-lived credential on the VM; rotate it yearly and
  keep `deploy/azure/.secrets/` out of the repo.
- VM patch cadence is manual — the trade-off for no surprise restarts.

---

## 10. Known limitations / not verified without Azure credentials

Everything in this repo was written and validated without an Azure subscription
(no credentials exist on the operator's machine yet). Validated: `terraform fmt` /
`validate`, provider schema against `azurerm 4.81.0`, cloud-init template rendering
+ YAML parse and the 64 KB custom_data limit (rendered ≈32 KB), `bash -n` on every
script, YAML parsing of the workflows, `make -n` for every Azure target, and the
anonymous-registry mechanism against a known-public Artifact Registry repository.

Unverified until the first real apply: actual Azure API acceptance of the VM/image
combination in `southindia` (SKU + quota), boot diagnostics wiring, managed-identity
`az login`, the exact `az storage blob` retention loop against a live container, and
Let's Encrypt issuance after the DNS switch. The runbook's troubleshooting section
covers the expected first-apply failures; `deploy/scripts/azure-preflight.sh` is
the deliberate guard for the most likely one (Basv2 quota).

---

## 11. Ordered checklist

1. Sign up for Azure free account → **upgrade to pay-as-you-go** within 30 days.
2. `brew install azure-cli`; `az login`; `az account show`.
3. Run the wizard: `deploy/scripts/azure-setup-wizard.sh` (it performs 4–13), or:
4. `deploy/scripts/azure-preflight.sh --register` (quota for Basv2 ≥ 2 → request).
5. SSH key at `~/.ssh/jarvis_azure_ed25519`; public-IP `/32` for `ssh_cidr`;
   `deploy/azure/terraform.tfvars`.
6. `make azure-init && make azure-plan && make azure-apply && make azure-output`.
7. One-time: `gcloud artifacts repositories add-iam-policy-binding jarvis --location=us-central1 --member=allUsers --role=roles/artifactregistry.reader`.
8. One-time: create GCP SA `jarvis-azure-runtime`, bind comments bucket
   (`objectAdmin`) + backups bucket (`objectUser`), create key at
   `deploy/azure/.secrets/gcp-runtime-sa.json` (0600).
9. `make azure-bootstrap && make azure-env-push && make azure-deploy`.
10. `make azure-db-migrate` (GCP prod pauses; verify local health).
11. GoDaddy: lower TTL to 600 beforehand; cutover day, set `@` and `www` A records
    to the Azure IP.
12. `make azure-cutover-verify` (waits DNS → starts Caddy → HTTPS/TLS/DuckDNS).
13. `make azure-cutover-finalize` (disables GCP prod units, flips
    `PROD_DEPLOY_TARGET=azure`).
14. Post-cutover checks: login, comment image upload, gcal, push, CI tag deploy.
15. Set a $5/month Azure budget alert; diarize the 12-month free-tier expiry.
