// Throwaway test keys for the T13 native->WebView hand-off vector (written by app/scripts/gen-handoff-vector.ts).
// Not real key material. Read by test/handoff.test.ts and by the Android JVM test KeyVaultCryptoTest.
export default {
  userId: "u_spike_meera", // pragma: allowlist secret
  pagePkcs8: "MIGHAgEAMBMGByqGSM49AgEGCCqGSM49AwEHBG0wawIBAQQgrEMgNRxUcEfh6gAEYXXa_k1tnwBvVtxBhqAycHz9FtChRANCAATVflAsCkfbG11ZYA9dh9ehx28zjAhS3ZZGx1PY64DFz77EiwbTdO7IjjrIxApBjl0wVZii-tFZRuZlVmdKCRrG", // pragma: allowlist secret
  pagePub: "BNV-UCwKR9sbXVlgD12H16HHbzOMCFLdlkbHU9jrgMXPvsSLBtN07siOOsjECkGOXTBVmKL60VlG5mVWZ0oJGsY", // pragma: allowlist secret
  nativePkcs8: "MIGHAgEAMBMGByqGSM49AgEGCCqGSM49AwEHBG0wawIBAQQgt967auNByhAluV7GvCxXO-IYFwrSF5f1X0tXIWpxa1ahRANCAAS44FDXeQ6LfidXF-PHD7HN3f9YPRMTgOddeCNI3iTDuVbrpd9fe_TF60i9ri_cyxlQnib2IpDWkV2GW6C1yioS", // pragma: allowlist secret
  nativePub: "BLjgUNd5Dot-J1cX48cPsc3d_1g9ExOA5114I0jeJMO5Vuul31979MXrSL2uL9zLGVCeJvYikNaRXYZboLXKKhI", // pragma: allowlist secret
  amk: "5Srfp7OxUCEgjCGiwq_nx5hcgBijV89KnG_VJIhdM1g", // pragma: allowlist secret
  iv: "tkG-6WxrwbXr5FNe", // pragma: allowlist secret
  ct: "QNyC853AykFVx4HM5pSfUFCMx39uprXjTMbQ-ZIzHJPjvMOYlDiTqZkLNl0an36r", // pragma: allowlist secret
  checkWrapped: "w1.amk:amk:1.MtM1YADXTt6BACYc.LuSS4rON0Ndsn5pyzV9tYmWDe5f6U9gS-Mus20uxLrEG255ZrX6Q8y9vy45llQTb", // pragma: allowlist secret
  checkField: "f1.rk:tasks:t_check:1.tlkTMRBgO95XqGs4.bBAI8_ywBEDp4jwi1Hl7srpgBioFZ8Q05MA", // pragma: allowlist secret
};
