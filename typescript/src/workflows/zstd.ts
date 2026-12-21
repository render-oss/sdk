import zlib from "node:zlib";
import { RenderError } from "../errors.js";
import { FlowFailedError } from "./durable/errors.js";

/** Compresses and decompresses the json_zstd step payloads. */
export interface ZstdCodec {
  /** Writes one frame that declares its uncompressed size. */
  compress(raw: Uint8Array): Uint8Array;
  decompress(frame: Uint8Array): Uint8Array;
}

// Only the encoder uses the level: any zstd decoder reads frames written at any
// level, so it can change without breaking the replay of older history.
const ZSTD_LEVEL = 3;

/** The zstd that node:zlib has from Node.js 22.15 and 23.8, and in Bun. */
interface ZlibZstd {
  zstdCompressSync?: (raw: Uint8Array, options: { params: Record<number, number> }) => Buffer;
  zstdDecompressSync?: (frame: Uint8Array) => Buffer;
  constants: Record<string, number>;
}

/** The zstd built into the runtime, if it has one. */
export function builtinZstd(): ZstdCodec | undefined {
  // Read at call time: @types/node 20 doesn't declare zstd, and older
  // runtimes don't have it.
  const { zstdCompressSync, zstdDecompressSync, constants } = zlib as unknown as ZlibZstd;
  if (!zstdCompressSync || !zstdDecompressSync) {
    return undefined;
  }
  // renderd reads the uncompressed size from the frame header and rejects a
  // frame without one, so always write it rather than rely on the default.
  // One-shot compression writes the whole value as a single frame, which the
  // header's size then covers.
  const params = {
    [constants.ZSTD_c_compressionLevel as number]: ZSTD_LEVEL,
    [constants.ZSTD_c_contentSizeFlag as number]: 1,
  };
  return {
    compress: (raw) => zstdCompressSync(raw, { params }),
    decompress: (frame) => zstdDecompressSync(frame),
  };
}

/** zstd compiled to WebAssembly, for runtimes without a built-in one. */
export async function wasmZstd(): Promise<ZstdCodec> {
  // Imported only here, so runtimes with a built-in zstd never load it. Its
  // decompress caps a frame that doesn't declare its size at 1 MiB; renderd
  // rejects such frames, so step history never holds one.
  const wasm = await import("@bokuweb/zstd-wasm");
  await wasm.init();
  return {
    // ZSTD_compress, one-shot, always writes the content size.
    compress: (raw) => wasm.compress(raw, ZSTD_LEVEL),
    decompress: (frame) => wasm.decompress(frame),
  };
}

const ZSTD_LOADERS = [async () => builtinZstd(), wasmZstd];

/** Tries each loader in order and returns the first codec that loads. */
export async function loadZstd(
  loaders: (() => Promise<ZstdCodec | undefined>)[] = ZSTD_LOADERS,
): Promise<ZstdCodec> {
  let cause: unknown;
  for (const load of loaders) {
    try {
      const codec = await load();
      if (codec) {
        return codec;
      }
    } catch (error) {
      cause = error;
    }
  }
  const reason = cause instanceof Error ? ` (${cause.message})` : "";
  throw new FlowFailedError(
    "durable flow steps need zstd, and this runtime has none: node:zlib has no zstd and " +
      `@bokuweb/zstd-wasm didn't load${reason}. Use Node.js 22.15 or later or Bun, ` +
      "or reinstall @bokuweb/zstd-wasm.",
  );
}

let loading: Promise<ZstdCodec> | undefined;
let loaded: ZstdCodec | undefined;

/**
 * Loads the zstd codec that step payloads use.
 *
 * @throws {FlowFailedError} The runtime has no zstd and the WebAssembly one doesn't load.
 */
export async function requireZstd(): Promise<ZstdCodec> {
  // Whether the runtime has zstd never changes, but a failed load isn't kept,
  // so the next flow tries again.
  loading ??= loadZstd().catch((error) => {
    loading = undefined;
    throw error;
  });
  loaded = await loading;
  return loaded;
}

/** The codec requireZstd loaded. */
export function zstd(): ZstdCodec {
  if (!loaded) {
    throw new RenderError("zstd isn't loaded: a flow loads it with requireZstd when it starts");
  }
  return loaded;
}
