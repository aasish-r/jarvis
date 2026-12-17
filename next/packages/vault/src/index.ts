// The device side of a keep. The server side is `vault/server`; the QR encoder is also here as `vault/qr`.

export {
  createKeep,
  FAILURE_TEXT,
  isKeepError,
  type KeepError,
  localStore,
  memoryStore,
  type OpenOptions,
  openKeep,
  type Peek,
  peekKeep,
  resumeKeep,
  WARNING_TEXT,
} from "./client.ts";
export { CODE_PROBLEM, checkCode, codeToLink, linkToCode, makeCode } from "./code.ts";
export { qr, qrPath } from "./qr.ts";
export { isDay, itemOf, itemsOf } from "./shape.ts";
export * from "./types.ts";
