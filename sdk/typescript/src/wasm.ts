export interface ComplementaryStrands {
  sense: string;
  antisense: string;
  payload_hash: string;
}

export interface ExportedWorldEvent {
  event_hash: string;
  payload_json: string;
}

export interface WorldEventIntegrityReport {
  algorithm: "SHA3-256";
  checked: number;
  valid: boolean;
  event_results: readonly { index: number; valid: boolean; event_hash: string; calculated_hash: string }[];
  note: string;
}

interface TrionCoreExports extends WebAssembly.Exports {
  memory: WebAssembly.Memory;
  trion_alloc: (len: number) => number;
  trion_dealloc: (ptr: number, len: number) => void;
  trion_complementary_strands: (input: number, inputLen: number, output: number) => number;
}

export interface TrionCore {
  complementaryStrands(payload: Uint8Array): ComplementaryStrands;
}

const MAX_PAYLOAD_BYTES = 1_000_000;
const DIGEST_BYTES = 32;
const OUTPUT_BYTES = DIGEST_BYTES * 3;

function toHex(bytes: Uint8Array): string {
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

export async function instantiateTrionCore(wasmBytes: ArrayBuffer | Uint8Array): Promise<TrionCore> {
  const source = wasmBytes instanceof Uint8Array
    ? wasmBytes.buffer.slice(wasmBytes.byteOffset, wasmBytes.byteOffset + wasmBytes.byteLength) as ArrayBuffer
    : wasmBytes;
  const { instance } = await WebAssembly.instantiate(source, {});
  const exports = instance.exports as unknown as TrionCoreExports;
  if (!(exports.memory instanceof WebAssembly.Memory) ||
      typeof exports.trion_alloc !== "function" ||
      typeof exports.trion_dealloc !== "function" ||
      typeof exports.trion_complementary_strands !== "function") {
    throw new Error("The Rust integrity module is missing a required export.");
  }

  return {
    complementaryStrands(payload: Uint8Array): ComplementaryStrands {
      if (payload.byteLength > MAX_PAYLOAD_BYTES) throw new RangeError("The integrity payload exceeds 1 MB.");
      const inputAllocation = Math.max(1, payload.byteLength);
      const inputPtr = exports.trion_alloc(inputAllocation) >>> 0;
      if (!inputPtr) throw new Error("Rust could not allocate the integrity input buffer.");
      const outputPtr = exports.trion_alloc(OUTPUT_BYTES) >>> 0;
      if (!outputPtr) {
        exports.trion_dealloc(inputPtr, inputAllocation);
        throw new Error("Rust could not allocate the integrity output buffer.");
      }

      try {
        const memory = new Uint8Array(exports.memory.buffer);
        memory.set(payload, inputPtr);
        const status = exports.trion_complementary_strands(inputPtr, payload.byteLength, outputPtr);
        if (status !== 0) throw new Error(`Rust integrity calculation failed with code ${status}.`);
        const output = new Uint8Array(exports.memory.buffer, outputPtr, OUTPUT_BYTES).slice();
        return {
          sense: toHex(output.subarray(0, DIGEST_BYTES)),
          antisense: toHex(output.subarray(DIGEST_BYTES, DIGEST_BYTES * 2)),
          payload_hash: toHex(output.subarray(DIGEST_BYTES * 2)),
        };
      } finally {
        exports.trion_dealloc(outputPtr, OUTPUT_BYTES);
        exports.trion_dealloc(inputPtr, inputAllocation);
      }
    },
  };
}

export async function loadTrionCore(url = "/assets/trion_core.wasm", fetchImpl: typeof fetch = globalThis.fetch.bind(globalThis)): Promise<TrionCore> {
  const response = await fetchImpl(url, { credentials: "same-origin", headers: { Accept: "application/wasm, application/octet-stream" } });
  if (!response.ok) throw new Error(`Could not load the Rust integrity module (HTTP ${response.status}).`);
  return instantiateTrionCore(await response.arrayBuffer());
}

/** Verify export event payloads against their stored sense digest. */
export async function verifyWorldEventHashes(events: readonly ExportedWorldEvent[]): Promise<WorldEventIntegrityReport> {
  if (!Array.isArray(events)) throw new TypeError("The export has no valid world event list.");
  const core = await loadTrionCore();
  const encoder = new TextEncoder();
  const event_results = events.map((event, index) => {
    if (typeof event?.payload_json !== "string" || typeof event?.event_hash !== "string") {
      throw new TypeError(`World event ${index + 1} is missing its payload or integrity digest.`);
    }
    const calculated_hash = core.complementaryStrands(encoder.encode(event.payload_json)).sense;
    return { index, valid: calculated_hash === event.event_hash.toLowerCase(), event_hash: event.event_hash, calculated_hash };
  });
  return {
    algorithm: "SHA3-256",
    checked: event_results.length,
    valid: event_results.every((event) => event.valid),
    event_results,
    note: "This verifies payload digest consistency only; it does not prove who authored an event or whether its claims are true.",
  };
}
