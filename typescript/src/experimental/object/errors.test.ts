import { throwObjectApiError } from "./errors.js";

describe("throwObjectApiError", () => {
  it("carries the response headers", () => {
    const response = new Response(null, {
      status: 429,
      headers: {
        "render-request-id": "req-1",
        "Retry-After": "7",
        "RateLimit-Limit": "100",
        "RateLimit-Remaining": "0",
        "RateLimit-Reset": "7",
      },
    });

    expect(() => throwObjectApiError("Failed to delete object", response, {})).toThrow(
      expect.objectContaining({
        requestId: "req-1",
        retryAfter: 7,
        rateLimit: { limit: 100, remaining: 0, reset: 7 },
      }),
    );
  });
});
