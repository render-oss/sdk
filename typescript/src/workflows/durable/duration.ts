import { RenderError } from "../../errors.js";
import type { SleepDuration, TemporalDuration } from "../types.js";

const UNIT_MS: Record<string, number> = {
  ms: 1,
  s: 1000,
  m: 60_000,
  h: 3_600_000,
  d: 86_400_000,
};

const DURATION_RE = /^(\d+)(ms|s|m|h|d)$/;

/** The shortest a workflow can sleep. */
export const MIN_SLEEP_MS = 5 * UNIT_MS.s;

/** The longest a workflow can sleep. */
export const MAX_SLEEP_MS = 30 * UNIT_MS.d;

/**
 * Parse a duration such as `"90s"`, `"90m"` or `"2d"` into milliseconds.
 */
export function parseDuration(duration: string): number {
  const match = typeof duration === "string" ? DURATION_RE.exec(duration) : null;
  if (!match) {
    throw new RenderError(
      `Invalid duration ${JSON.stringify(duration)}: use a whole number and one of the units ` +
        `ms, s, m, h or d, such as "30s", "90m" or "2d"`,
    );
  }
  return Number(match[1]) * UNIT_MS[match[2]];
}

/**
 * Convert a duration string, a number of milliseconds or a `Temporal.Duration`
 * into milliseconds.
 */
export function toDurationMs(duration: SleepDuration): number {
  if (typeof duration === "string") {
    return parseDuration(duration);
  }
  if (typeof duration === "number") {
    if (!Number.isSafeInteger(duration) || duration < 0) {
      throw new RenderError(
        `Invalid duration ${duration}: pass a whole, non-negative number of milliseconds`,
      );
    }
    return duration;
  }
  if (isTemporalDuration(duration)) {
    return temporalDurationMs(duration);
  }
  throw new RenderError(
    `Invalid duration ${describeDuration(duration)}: pass a string such as "90m", ` +
      "a number of milliseconds, or a Temporal.Duration",
  );
}

/** A duration as written, for error messages. */
export function describeDuration(duration: unknown): string {
  if (typeof duration === "number") {
    return `${duration}ms`;
  }
  if (isTemporalDuration(duration)) {
    return String(duration);
  }
  return JSON.stringify(duration) ?? String(duration);
}

/**
 * Checked by tag rather than `instanceof`, so a `Duration` from native
 * `Temporal` or from any polyfill works.
 */
function isTemporalDuration(value: unknown): value is TemporalDuration {
  return (
    typeof value === "object" &&
    value !== null &&
    (value as { [Symbol.toStringTag]?: unknown })[Symbol.toStringTag] === "Temporal.Duration"
  );
}

function temporalDurationMs(duration: TemporalDuration): number {
  let total: number;
  try {
    // No relativeTo: it would make a month's length depend on when the
    // workflow runs, so a replay could compute a different duration.
    total = duration.total({ unit: "milliseconds" });
  } catch {
    throw new RenderError(
      `Invalid duration ${String(duration)}: a Temporal.Duration can use days and smaller ` +
        "units, not weeks, months or years",
    );
  }
  if (!Number.isFinite(total) || total < 0) {
    throw new RenderError(`Invalid duration ${String(duration)}: it can't be negative`);
  }
  // Round sub-millisecond parts up, so a sleep is never shorter than asked.
  return Math.ceil(total);
}
