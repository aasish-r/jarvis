import "@testing-library/jest-dom";
import { vi } from "vitest";

// jsdom doesn't implement window.confirm; default it to `true` so any
// component that calls confirm() under test (e.g. delete actions) keeps
// flowing instead of throwing. Individual tests can override with
// `vi.spyOn(window, "confirm").mockReturnValue(false)`.
vi.spyOn(window, "confirm").mockImplementation(() => true);
