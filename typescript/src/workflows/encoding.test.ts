import { FlowFailedError } from "./durable/errors.js";
import { decodeArgs, decodeOutput, encodeArgs, encodeOutput } from "./encoding.js";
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
