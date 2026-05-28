import "@testing-library/jest-dom";
import { vi } from "vitest";

// jsdom doesn't implement window.confirm; default it to `true` so any
// component that calls confirm() under test (e.g. delete actions) keeps
// flowing instead of throwing. Individual tests can override with
// `vi.spyOn(window, "confirm").mockReturnValue(false)`.
vi.spyOn(window, "confirm").mockImplementation(() => true);

// jsdom has no layout, so Element.scrollTo / scrollIntoView don't exist.
// Components that auto-scroll on mount (e.g. TimeGrid) crash in tests
// without this stub.
if (!Element.prototype.scrollTo) {
  Element.prototype.scrollTo = () => {};
}
if (!Element.prototype.scrollIntoView) {
  Element.prototype.scrollIntoView = () => {};
}
