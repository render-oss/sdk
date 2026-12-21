import { FlowFailedError } from "./durable/errors.js";
import {
  decodeArgs,
  decodeOutput,
  encodeArgs,
  encodeOutput,
  MIN_COMPRESSED_BYTES,
  stepPayload,
} from "./encoding.js";
import { requireZstd } from "./zstd.js";

describe("non-strict encoding", () => {
  it.each([
    ["a function", () => 1, null],
    ["a symbol", Symbol("value"), null],
    ["undefined array entries", [undefined, 1], [null, 1]],
    ["omitted properties", { cb: () => 1, value: Symbol("value"), skip: undefined }, {}],
  ])("preserves JSON conversion of %s", (_, value, expected) => {
    expect(decodeOutput(encodeOutput(value))).toEqual(expected);
    expect(decodeOutput(encodeOutput(value, { strict: false }))).toEqual(expected);
    expect(decodeArgs(encodeArgs([value]))).toEqual([expected]);
  });
});

describe("step payload serializers", () => {
  // ["ch_123"] as JSON, and as a json_zstd frame written by the Python SDK.
  const JSON_PAYLOAD = "WyJjaF8xMjMiXQ==";
  const ZSTD_PAYLOAD = "KLUv/SAKUQAAWyJjaF8xMjMiXQ==";

  beforeAll(() => requireZstd());

  it.each([
    ["missing", undefined],
    ["zero", 0],
    ["1", 1],
  ])("reads a %s serializer as JSON", (_, serializer) => {
    expect(decodeOutput(JSON_PAYLOAD, serializer)).toBe("ch_123");
    expect(decodeArgs(JSON_PAYLOAD, serializer)).toEqual(["ch_123"]);
  });

  it("decompresses json_zstd", () => {
    expect(decodeOutput(ZSTD_PAYLOAD, 2)).toBe("ch_123");
    expect(decodeArgs(ZSTD_PAYLOAD, 2)).toEqual(["ch_123"]);
  });

  it("fails the flow for a serializer it doesn't know", () => {
    expect(() => decodeOutput(JSON_PAYLOAD, 3)).toThrow(FlowFailedError);
    expect(() => decodeOutput(JSON_PAYLOAD, 3)).toThrow("unsupported step payload serializer: 3");
  });

  it.each([
    // ["\xff"] as JSON, and as a json_zstd frame.
    ["JSON", "WyL/Il0=", 1],
    ["json_zstd", "KLUv/SAFKQAAWyL/Il0=", 2],
  ])("fails the flow for %s that isn't valid UTF-8", (_, payload, serializer) => {
    expect(() => decodeOutput(payload, serializer)).toThrow(FlowFailedError);
    expect(() => decodeArgs(payload, serializer)).toThrow("step payload isn't valid UTF-8");
  });

  it("fails the flow for a json_zstd payload that isn't a zstd frame", () => {
    expect(() => decodeOutput(JSON_PAYLOAD, 2)).toThrow(FlowFailedError);
    expect(() => decodeOutput(JSON_PAYLOAD, 2)).toThrow("invalid json_zstd step payload");
  });
});

describe("stepPayload", () => {
  beforeAll(() => requireZstd());

  /** The base64 of a JSON array whose encoding is exactly `bytes` long. */
  const ofLength = (bytes: number, char = "x") => {
    const wire = encodeArgs([char.repeat((bytes - 4) / Buffer.byteLength(char))]);
    expect(Buffer.from(wire, "base64").length).toBe(bytes);
    return wire;
  };

  it("keeps a value under 1 KiB as JSON", () => {
    const wire = ofLength(MIN_COMPRESSED_BYTES - 1);
    expect(stepPayload(wire)).toEqual({ serializer: 1, data: wire, size: 1023 });
  });

  it.each([
    ["at 1 KiB", ofLength(MIN_COMPRESSED_BYTES), 1024],
    ["above 1 KiB", ofLength(4000), 4000],
    // 510 two-byte characters: 514 UTF-16 code units, but 1024 bytes.
    ["measured in UTF-8 bytes", ofLength(1024, "é"), 1024],
  ])("compresses a value %s", (_, wire, size) => {
    const payload = stepPayload(wire);
    expect(payload.serializer).toBe(2);
    expect(payload.size).toBe(size);
    expect(decodeArgs(payload.data, payload.serializer)).toEqual(decodeArgs(wire));
  });

  it("leaves out an empty value", () => {
    expect(stepPayload("")).toEqual({ serializer: 1 });
  });
});
