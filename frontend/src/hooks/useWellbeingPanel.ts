import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  deleteDomain,
  generateLinkCode,
  listDevices,
  listDomains,
  revokeDevice,
  upsertDomain,
  wipeAllData,
  type WellbeingWipeResponse,
} from "../api/wellbeing";
import { queryKeys } from "../lib/queryKeys";

/**
 * Owns the Wellbeing panel's data behaviour: device/domain queries, pairing
 * code generation, domain upsert/delete, device revoke, and the full wipe.
 * Pairing codes and the wipe result are mutation-coupled state, so they live
 * here too; only the add-domain form inputs stay in the component.
 */
export function useWellbeingPanel() {
  const [code, setCode] = useState<string | null>(null);
  const [codeExpiresAt, setCodeExpiresAt] = useState<string | null>(null);
  const [androidCode, setAndroidCode] = useState<string | null>(null);
  const [androidCodeExpiresAt, setAndroidCodeExpiresAt] = useState<
    string | null
  >(null);
  const [wipeConfirmOpen, setWipeConfirmOpen] = useState(false);
  const [wipeResult, setWipeResult] = useState<
    WellbeingWipeResponse["deleted"] | null
  >(null);

  const devicesQ = useQuery({
    queryKey: queryKeys.wellbeing.devices(),
    queryFn: listDevices,
  });
  const domainsQ = useQuery({
    queryKey: queryKeys.wellbeing.domains(),
    queryFn: () => listDomains(),
  });

  const linkMut = useMutation({
    mutationFn: generateLinkCode,
    onSuccess: (data) => {
      setCode(data.code);
      setCodeExpiresAt(data.expires_at);
    },
  });

  const androidLinkMut = useMutation({
    mutationFn: generateLinkCode,
    onSuccess: (data) => {
      setAndroidCode(data.code);
      setAndroidCodeExpiresAt(data.expires_at);
    },
  });

  const revokeMut = useMutation({
    mutationFn: revokeDevice,
  });

  const upsertMut = useMutation({
    mutationFn: upsertDomain,
  });

  const deleteMut = useMutation({
    mutationFn: deleteDomain,
  });

  const wipeMut = useMutation({
    mutationFn: wipeAllData,
    onSuccess: (data) => {
      setWipeResult(data.deleted);
      setWipeConfirmOpen(false);
    },
  });

  const activeDevices = devicesQ.data?.filter((d) => !d.revoked_at) ?? [];

  // Group tracked items by kind
  const allDomains = domainsQ.data ?? [];
  const webDomains = allDomains.filter((d) => (d.kind ?? "web") === "web");
  const androidApps = allDomains.filter((d) => d.kind === "android");

  return {
    activeDevices,
    devicesLoading: devicesQ.isLoading,
    webDomains,
    androidApps,
    domainsLoading: domainsQ.isLoading,
    /** True only once the tracked items have loaded (not after a failure). */
    domainsLoaded: domainsQ.isSuccess,

    linkCode: code,
    linkExpiresAt: codeExpiresAt,
    requestLinkCode: linkMut.mutate,
    isGeneratingLinkCode: linkMut.isPending,
    clearLinkCode: () => {
      setCode(null);
      setCodeExpiresAt(null);
    },

    androidCode,
    androidExpiresAt: androidCodeExpiresAt,
    requestAndroidCode: androidLinkMut.mutate,
    isGeneratingAndroidCode: androidLinkMut.isPending,
    clearAndroidCode: () => {
      setAndroidCode(null);
      setAndroidCodeExpiresAt(null);
    },

    revokeDevice: revokeMut.mutate,
    isRevokingDevice: revokeMut.isPending,

    upsertDomain: upsertMut.mutate,
    isUpsertingDomain: upsertMut.isPending,

    deleteDomain: deleteMut.mutate,
    isDeletingDomain: deleteMut.isPending,

    wipeConfirmOpen,
    openWipeConfirm: () => {
      setWipeResult(null);
      setWipeConfirmOpen(true);
    },
    closeWipeConfirm: () => setWipeConfirmOpen(false),
    wipe: wipeMut.mutate,
    isWiping: wipeMut.isPending,
    wipeError: wipeMut.isError,
    wipeResult,
  };
}
