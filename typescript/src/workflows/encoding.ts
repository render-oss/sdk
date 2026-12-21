/**
 * The task wire encoding: an input is the base64 of a JSON array of
 * arguments, and an output is the base64 of a JSON one-element array holding
 * the result. Tasks, subtasks and workflow steps all use it; an invoked
 * step records its child's input and output objects as they are, so inline
 * steps match them.
 */

import { FlowFailedError } from "./durable/errors.js";
import type { Payload } from "./types.js";
import { zstd } from "./zstd.js";

/** How a step history payload is encoded, as the step-history proto numbers it. */
export const Serializer = {
  JSON: 1,
  /** JSON compressed with zstd. */
  JSON_ZSTD: 2,
} as const;

// Smaller values stay plain JSON. Below about 1 KiB zstd saves a few hundred
// bytes at most, and a value too small or too random to compress comes out
// larger than it went in.
export const MIN_COMPRESSED_BYTES = 1024;

/** An inline step's encoded input or output, compressed if it's large. */
export function stepPayload(wire: string): Payload {
  if (!wire) {
    return { serializer: Serializer.JSON };
  }
  // Measured in bytes of JSON, not characters.
  const raw = Buffer.from(wire, "base64");
  if (raw.length < MIN_COMPRESSED_BYTES) {
    return { serializer: Serializer.JSON, data: wire, size: raw.length };
  }
  return {
    serializer: Serializer.JSON_ZSTD,
    data: Buffer.from(zstd().compress(raw)).toString("base64"),
    size: raw.length,
  };
}

/** The JSON text of a base64 payload, decompressed if its serializer says so. */
function payloadJson(data: string, serializer: number | undefined): string {
  // A missing, null or zero serializer is JSON, as in older history rows and
  // the proto's unspecified value.
  const encoding = serializer || Serializer.JSON;
  const bytes = Buffer.from(data, "base64");
  switch (encoding) {
    case Serializer.JSON:
      return utf8Text(bytes);
    case Serializer.JSON_ZSTD:
      return utf8Text(decompressed(bytes));
    default:
      throw new FlowFailedError(`unsupported step payload serializer: ${serializer}`);
  }
}

function decompressed(frame: Uint8Array): Uint8Array {
  try {
    return zstd().decompress(frame);
  } catch {
    throw new FlowFailedError("invalid json_zstd step payload");
  }
}

// Fails on invalid UTF-8 rather than replacing it, so replay never compares
// against a value that differs from the one recorded.
const UTF8 = new TextDecoder("utf-8", { fatal: true });

function utf8Text(bytes: Uint8Array): string {
  try {
    return UTF8.decode(bytes);
  } catch {
    throw new FlowFailedError("step payload isn't valid UTF-8");
  }
}

export function encodeArgs(args: unknown[]): string {
  return Buffer.from(JSON.stringify(args)).toString("base64");
}

export function decodeArgs(input: string | undefined, serializer?: number): unknown {
  if (!input) {
    return undefined;
  }
  return JSON.parse(payloadJson(input, serializer));
}

/**
 * With strict, throws for values JSON would silently change, such as NaN, a
 * Date or a class instance, as the Python SDK does for steps.
 */
export function encodeOutput(value: unknown, { strict = false } = {}): string {
  if (value === undefined) {
    return "";
  }
  return Buffer.from(JSON.stringify([value], strict ? rejectLossy : undefined)).toString("base64");
}

function rejectLossy(this: unknown, key: string, value: unknown): unknown {
  const original = (this as Record<string, unknown>)[key];
  if (typeof original === "function" || typeof original === "symbol") {
    throw new TypeError(`${typeof original} is not valid JSON`);
  }
  if (original === undefined && Array.isArray(this)) {
    throw new TypeError("undefined in an array is not valid JSON");
  }
  if (typeof original === "number" && !Number.isFinite(original)) {
    throw new TypeError(`${original} is not valid JSON`);
  }
  if (typeof original === "object" && original !== null && !Array.isArray(original)) {
    const proto = Object.getPrototypeOf(original);
    // A plain object's prototype is Object.prototype, from any realm.
    if (proto !== null && Object.getPrototypeOf(proto) !== null) {
      throw new TypeError(`${original.constructor?.name ?? "This object"} is not valid JSON`);
    }
  }
  return value;
}

export function decodeOutput(output: string | undefined, serializer?: number): unknown {
  if (!output) {
    return undefined;
  }
  return JSON.parse(payloadJson(output, serializer))[0];
}

/**
 * JSON with object keys sorted at every level, so two values that encode
 * the same data compare equal whatever order their keys were set in.
 */
export function canonicalJson(value: unknown): string {
  return JSON.stringify(sortKeys(JSON.parse(JSON.stringify(value) ?? "null")));
}

function sortKeys(value: unknown): unknown {
  if (Array.isArray(value)) {
    return value.map(sortKeys);
  }
  if (value !== null && typeof value === "object") {
    const sorted: Record<string, unknown> = {};
    for (const key of Object.keys(value).sort()) {
      sorted[key] = sortKeys((value as Record<string, unknown>)[key]);
    }
    return sorted;
  }
  return value;
}
