import { describe, test, expect } from "vitest";
import { errorMessage } from "./errorMessage";

const FALLBACK = "ಸೇವೆಗಳು ಈಗ ಲಭ್ಯವಿಲ್ಲ"; // the translated, app-language message

describe("errorMessage", () => {
  test("a server outage (5xx) shows the translated message, not the server's English", () => {
    const err = { response: { status: 503, data: { detail: "Nearby services are unavailable right now." } } };
    expect(errorMessage(err, FALLBACK)).toBe(FALLBACK);
  });

  test("no response at all (offline) shows the translated message", () => {
    expect(errorMessage(new Error("Network Error"), FALLBACK)).toBe(FALLBACK);
  });

  test("a request the server rejected (4xx) keeps its specific guidance", () => {
    const err = { response: { status: 400, data: { detail: "Location not found. Please check the spelling." } } };
    expect(errorMessage(err, FALLBACK)).toBe("Location not found. Please check the spelling.");
  });

  test("a 4xx with no detail falls back to the translated message", () => {
    expect(errorMessage({ response: { status: 400, data: {} } }, FALLBACK)).toBe(FALLBACK);
  });
});
