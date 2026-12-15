# Witness World TypeScript SDK

This SDK is the typed browser and service-client boundary for the FastAPI product API. The React application imports the same request client, including same-origin credentials and CSRF handling.

The `TrionSignal` discriminated union records the 19 signal names and complete common envelope in the supplied TRION protocol. It is a target schema only: this local product does not emit oracle signals, and the schema does not validate a signal's truth, calibration, or provenance. `SILENCE` and `VALUATION` are distinct compile-time types.

The Rust `trion-core` native library computes backend complementary-strand digests for stored event and evidence payloads; the same Rust crate also builds a WebAssembly verifier that recomputes account-export digests over the exact stored event bytes. This digest check is not a signature, identity check, or proof that event claims are true.

`createWitnessWorldClient().analyzeSensorFrame(...)` calls the authenticated, CSRF-protected C++ research endpoint. The TypeScript contract limits the result to a caller-supplied frame marked as an uncalibrated research candidate; this does not connect a sensor, store a frame, or create a product decision.

Run the type contract check from the project root with:

```powershell
& .\frontend\node_modules\.bin\tsc.cmd --project .\sdk\typescript\tsconfig.json
```

The type check includes an expected compile error proving that a `SILENCE` object cannot be assigned to a `VALUATION` signal.
