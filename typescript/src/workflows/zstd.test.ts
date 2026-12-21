import { FlowFailedError } from "./durable/errors.js";
import { builtinZstd, loadZstd, wasmZstd, type ZstdCodec } from "./zstd.js";

// Written by the Python SDK's json_zstd encoder: ["ab" * 600], 1204 bytes of JSON.
const PYTHON_FRAME = "KLUv/WC0A20AADBbImFiIl0BAKv0OyI=";
const PYTHON_JSON = JSON.stringify(["ab".repeat(600)]);
// Written by Python's compression.zstd with its defaults.
const PYTHON_DEFAULT_FRAME = "KLUv/SAKUQAAWyJjaF8xMjMiXQ==";

/**
 * Whether a frame's header declares its content size: a Frame_Content_Size
 * flag, or the single-segment flag, which implies one.
 */
function declaredContentSize(frame: Uint8Array): boolean {
  const descriptor = frame[4] ?? 0;
  return descriptor >> 6 !== 0 || (descriptor & 0x20) !== 0;
}

const codecs: [string, () => Promise<ZstdCodec | undefined>][] = [
  ["node:zlib", async () => builtinZstd()],
  ["the WASM fallback", wasmZstd],
];

describe.each(codecs)("%s", (_, load) => {
  let codec: ZstdCodec;

  beforeAll(async () => {
    const loaded = await load();
    if (!loaded) {
      return;
    }
    codec = loaded;
  });

  // Node before 22.15 has no built-in zstd, so only the fallback runs there.
  const itHasCodec = (name: string, fn: () => void | Promise<void>) =>
    it(name, async (ctx) => {
      if (!codec) {
        ctx.skip();
      }
      await fn();
    });

  itHasCodec("reads frames from the Python SDK", () => {
    expect(Buffer.from(codec.decompress(Buffer.from(PYTHON_FRAME, "base64"))).toString()).toBe(
      PYTHON_JSON,
    );
    expect(
      Buffer.from(codec.decompress(Buffer.from(PYTHON_DEFAULT_FRAME, "base64"))).toString(),
    ).toBe('["ch_123"]');
  });

  itHasCodec(
    "writes one frame that declares its content size, which any decoder reads",
    async () => {
      const raw = Buffer.from(PYTHON_JSON);
      const frame = codec.compress(raw);
      expect(declaredContentSize(frame)).toBe(true);
      expect(Buffer.from(codec.decompress(frame)).toString()).toBe(PYTHON_JSON);
      // Every codec here reads it, standing in for renderd and the Python SDK.
      for (const reader of [builtinZstd(), await wasmZstd()]) {
        if (reader) {
          expect(Buffer.from(reader.decompress(frame)).toString()).toBe(PYTHON_JSON);
        }
      }
    },
  );

  itHasCodec("rejects data that isn't a zstd frame", () => {
    expect(() => codec.decompress(Buffer.from("not zstd"))).toThrow();
  });
});

describe("loadZstd", () => {
  it("prefers the first codec that loads", async () => {
    const first: ZstdCodec = { compress: (data) => data, decompress: (data) => data };
    const second = vi.fn();
    expect(await loadZstd([async () => undefined, async () => first, second])).toBe(first);
    expect(second).not.toHaveBeenCalled();
  });

  it("fails the flow when no codec loads", async () => {
    const failed = loadZstd([
      async () => undefined,
      async () => {
        throw new Error("no WebAssembly");
      },
    ]);
    await expect(failed).rejects.toBeInstanceOf(FlowFailedError);
    await expect(failed).rejects.toThrow(
      "durable flow steps need zstd, and this runtime has none: node:zlib has no zstd and " +
        "@bokuweb/zstd-wasm didn't load (no WebAssembly). Use Node.js 22.15 or later or Bun, " +
        "or reinstall @bokuweb/zstd-wasm.",
    );
  });
});
