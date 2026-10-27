#!/usr/bin/env bash
# Format (once) and mount the Azure data disk, then add the swapfile.
#
# Terraform attaches the managed disk at LUN 0, and Azure's udev rules expose a
# per-LUN symlink: /dev/disk/azure/scsi1/lun0. Resolving that symlink is how we
# find *the Terraform-managed data disk* even if the kernel calls it /dev/sdb or
# /dev/sdc; the persistent /etc/fstab entry then uses the filesystem UUID so a
# device rename can never mount the wrong disk at /mnt/data.
set -euo pipefail

DATA_MOUNT=/mnt/data
LINK=/dev/disk/azure/scsi1/lun0

# The disk is normally present at first boot, but the symlink can appear a few
# seconds after cloud-init starts.
for _ in $(seq 1 30); do
  [[ -e "$LINK" ]] && break
  sleep 2
done
if [[ ! -e "$LINK" ]]; then
  echo "Data disk not present at $LINK" >&2
  exit 1
fi
DEVICE="$(readlink -f "$LINK")"

if ! blkid "$DEVICE" >/dev/null 2>&1; then
  echo "Formatting ${DEVICE} (${LINK}) as ext4 label jarvis-data"
  mkfs.ext4 -F -L jarvis-data "$DEVICE"
fi

mkdir -p "$DATA_MOUNT"
UUID="$(blkid -s UUID -o value "$DEVICE")"
if [[ -z "$UUID" ]]; then
  echo "No filesystem UUID found on ${DEVICE}" >&2
  exit 1
fi
if ! grep -q "UUID=${UUID}" /etc/fstab; then
  echo "UUID=${UUID} ${DATA_MOUNT} ext4 defaults,nofail,noatime 0 2" >> /etc/fstab
fi
if ! mountpoint -q "$DATA_MOUNT"; then
  systemctl daemon-reload 2>/dev/null || true
  mount "$DATA_MOUNT"
fi

# 2 GiB swapfile on the premium SSD: a transient memory spike spills instead of
# OOM-killing the container. vm.swappiness=10 (see sysctl.conf) keeps it cold.
if [[ ! -f "$DATA_MOUNT/swapfile" ]]; then
  fallocate -l 2G "$DATA_MOUNT/swapfile"
  chmod 600 "$DATA_MOUNT/swapfile"
  mkswap "$DATA_MOUNT/swapfile"
fi
if ! grep -q "${DATA_MOUNT}/swapfile" /etc/fstab; then
  echo "${DATA_MOUNT}/swapfile none swap sw,nofail 0 0" >> /etc/fstab
fi
if ! swapon --show=NAME --noheadings | grep -q "^${DATA_MOUNT}/swapfile$"; then
  swapon "$DATA_MOUNT/swapfile"
fi

echo "Data disk ready: ${DEVICE} -> ${DATA_MOUNT} (UUID ${UUID}); swap: $(swapon --show=SIZE --noheadings | tr -d ' ') total"
