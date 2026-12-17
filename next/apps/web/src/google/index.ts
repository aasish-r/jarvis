// Google, read in this tab only. See packages/mail/README.md for what is read and what is kept.
export {
  authUrl,
  connect,
  disconnect,
  type Finished,
  finish,
  type GoogleError,
  granted,
  isGoogleError,
  REMOVE_ACCESS,
  token,
  type Want,
} from "./auth.ts";
export { type CalendarEvent, type EventOptions, fetchEvents, toOccurrence } from "./calendar.ts";
export { fetchLetters, type GmailMessage, query, type ReadOptions, toLetter } from "./gmail.ts";
