import { getApiError } from "./http.js";

const RATE_LIMITED_HEADERS = {
  "render-request-id": "req-1",
  "Retry-After": "7",
  "RateLimit-Limit": "100",
  "RateLimit-Remaining": "0",
  "RateLimit-Reset": "7",
};

describe("getApiError", () => {
  it.each([429, 503])("carries the response headers on a %i", (status) => {
    const response = new Response(null, { status, headers: RATE_LIMITED_HEADERS });

    const error = getApiError("nope", response, "Failed to do it");

    expect(error).toMatchObject({
      requestId: "req-1",
      retryAfter: 7,
      rateLimit: { limit: 100, remaining: 0, reset: 7 },
    });
  });

  it("falls back to the edge proxy's Rndr-ID", () => {
    const response = new Response(null, { status: 502, headers: { "Rndr-ID": "rndr-1" } });

    expect(getApiError("nope", response, "Failed to do it")).toMatchObject({
      requestId: "rndr-1",
    });
  });

  it("leaves absent headers undefined", () => {
    const response = new Response(null, { status: 429 });

    const error = getApiError("nope", response, "Failed to do it");

    expect(error).toMatchObject({
      requestId: undefined,
      retryAfter: undefined,
      rateLimit: undefined,
    });
  });

  describe("with a date Retry-After", () => {
    beforeEach(() => vi.useFakeTimers({ now: new Date("2026-11-11T21:13:00Z") }));
    afterEach(() => vi.useRealTimers());

    it.each([
      ["Wed, 11 Nov 2026 21:15:00 GMT", 120],
      ["Wed, 11 Nov 2026 21:12:00 GMT", 0],
    ])("converts %s to seconds from now", (date, seconds) => {
      const response = new Response(null, { status: 503, headers: { "Retry-After": date } });

      expect(getApiError("nope", response, "Failed to do it")).toMatchObject({
        retryAfter: seconds,
      });
    });
  });
});
