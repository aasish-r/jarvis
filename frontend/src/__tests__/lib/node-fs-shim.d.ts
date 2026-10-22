// The frontend `tsconfig.app.json` intentionally does not pull in Node's global
// types (this is browser code). The service-worker test needs exactly one Node
// API to read `public/sw.js` off disk, so it gets a narrow declaration here
// instead of widening the app's type surface.
declare module "node:fs" {
  export function readFileSync(path: string, encoding: "utf8"): string;
}
