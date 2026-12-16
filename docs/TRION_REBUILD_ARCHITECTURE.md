# TRION → Witness World rebuild architecture

TRION is the parent behavioral-truth architecture. Witness World is the
same engine with a different ingestion source:

- **TRION oracle ingestion:** chain events (transfers, swaps, liquidity,
  governance, module calls) → Behavioral Hashes → behavioral features →
  five planes → coherence/silence → signals.
- **Witness World ingestion:** human/entity actions (build, teach, care,
  witness, invest, sensor readings) → the *same* Behavioral Hash, feature,
  plane, Akashic, archetype, moat, and Living Security pipeline.

Everything below is desired end state; status is honest about what is
backend-wired today vs calculator-only vs external.

| Level | TRION function | Witness World ingestion | Backend home | Status |
| --- | --- | --- | --- | --- |
| L0 primitives | BH/HashDNA (L0.1), entity resolution (L0.2), resonance (L0.3), conservation (L0.4), selection (L0.5), fitness (L0.6) | Action + investment events become APP BHs committed to Akashic head | `protocol.behavioral_hash`, `action_economy._behavioral_hash_for_action`, `akashic_store`, `_information_conservation_for_action` | Wired for actions/investments and L0.4 per-action conservation accounting; L0.2/L0.6 calculator-level |
| L1 physical | Φ richness, 7 manipulation fingerprints, TC, TI | 9 action features → Φ, Φ_adj discounts physical plane | `compute_features`, `rust_integrity.physical_richness` / `protocol.physical_richness`, `manipulation_fingerprints`, `_local_manipulation_observations` | Wired (Rust core computes Shannon entropy and Φ; local FAKE_VOLUME subset; other inputs unavailable locally) |
| L2 Akashic | Depth integral, archetype cosine, genesis decay, resurrection, fork, trajectory | Action vector → archetype matches + conf_genesis; L2.7 trajectory anomaly with local review lock | `archetype_matches`, `archetype_vectors.json`, `genesis_confidence`, `_trajectory_anomaly` | Wired for depth/genesis/archetype and L2.7 action-vector anomaly candidate; resurrection/fork calculator-level |
| L3 mental/ANIMA | M, OE, ANIMA distributions, credibility, reflexivity, IM | Context/consistency/reciprocity proxies today | `protocol` L3 calculators | Calculator-level; proxies labelled, no crawler/NN |
| L4 spiritual/security | Diversity BFT Σ, GK evolution, HHI, slashing, bootstrap | Genomic key rotates per action; validator registry and Ed25519 attestations exposed by API; governance guards read validator network data | `living_security`, `protocol` L4, `validators`, `/api/validators*` | GK and validator registry/attestation/HHI/geography/slashing-dispute routes wired locally; no distributed validator network |
| L5 master | Θ(t), five-plane C(t), T(t), structured SILENCE | Snapshot per action via `master_equation` | `beo.compute_snapshot` | Wired with labelled plane proxies (physical real) |
| L6–L9 extended | BC/BRT, NL/EP, SBA, XSL | Explicit account readings stored as Akashic entries `reading.<kind>` | `readings`, `protocol` L6–L9, `/api/beo/{beo_id}/readings` | Persisted explicit readings with digests; caller-supplied unverified values, no sensors or external calibration |
| App layer | APP-1..12: coherence, verify tiers, depth, signal, Love, negative space, APP-7 matching, feed ranking, funding gate/amount, micro-investment, witness weight | Action economy + Love Protocol | `action_economy`, `love_protocol`, `commons` | Mostly wired; APP-2/APP-8/APP-12 partial |
| Governance | INIT, AWA freeze, Gratitude, unknown-unknown (Part 14) | Computed guards endpoint | `GET /api/governance` | Wired as computed demo guards |

## Technology stack (TRION Part 11 → this repo)

| Part 11 | Here | Role |
| --- | --- | --- |
| Rust core | `rust/trion-core` (+ WASM) | HashDNA complements, integrity digests (native + browser), L1.1 Shannon entropy and physical richness |
| Go network/gateway | `gateway/` | Loopback HTTP front door, host/body/concurrency limits |
| Python AI/services | `backend/` | Protocol maths, action economy, Akashic store, API |
| TypeScript interfaces | `frontend/`, `sdk/typescript/` | UI + developer SDK + signal types |
| Solidity/Vyper | `contracts/` | Undeployed consumer/staking interfaces only |
| Julia maths | `math-validation/` | Shared golden vectors with Python |
| Haskell proofs | `formal/` (planned artefacts) | Proof sketches; not compiled here (no GHC on this machine) |
| C++ signal processing | `cpp/trion-signal-processing` | Spectral sensor endpoint library |
| TimescaleDB/SQL | `backend/database.py` | Akashic Index + hypertables, restricted app role |
| WebAssembly | Rust WASM in frontend dist | Browser privacy-export verification |

## Ingestion contract (the one change of source)

Chain event and Witness action both normalize to:

```text
entity_id (BEO) || event_type || magnitude_normalized || context(features)
|| timestamp || chain_id || block_hash(=previous Akashic head)
→ BH sense/antisense → Akashic entry → feature vector → archetype cosine
→ planes → C(t) vs Θ(t) → VALUATION or structured SILENCE
→ genomic key rotation → moat snapshot → funding/matching eligibility
```

No step may fabricate sensitivity: missing plane inputs, missing readings,
or missing validators stay `unavailable`/`NO_DATA` in outputs.

## Implemented in this rebuild pass

- **L0.4 / L2.7 on actions.** `action_economy.record_action` now computes a
  per-action conservation balance (`information_conservation`) and a local
  trajectory anomaly candidate (`trajectory_anomaly`). A candidate locks local
  `conf_genesis` growth for review; it never invalidates a signal or finds
  misconduct. Baselines use the BEO's own prior action payloads only.
- **L1.1 in Rust.** `trion_shannon_entropy` and `trion_physical_richness` are
  additive C ABI exports with unit vectors; Python calls the native function
  for action Φ with an identical fallback.
- **L4 validator API.** Register, attest, finality, network status, incident
  listing, dispute filing and admin dispute resolution are exposed. Requests
  need a real Ed25519 signature over a recorded Akashic checkpoint root.
- **L6–L9 persisted readings.** `backend/readings.py` validates explicit inputs
  and appends `reading.<kind>` entries with a payload digest. The profile
  returns the latest reading per kind. Values stay labelled
  `caller_supplied_unverified`; no sensor or external data source is connected.
- **TypeScript SDK.** `beoReadings`, `recordReading`, and `validators` methods
  cover the new routes and are exercised by runtime tests.

Still external/unavailable: entity-resolution address clustering (L0.2),
validated fitness inputs (L0.6), ANIMA crawler/NLP (L3), distributed BFT
validators and staking/slashing contracts (L4), calibrated ecological or
sovereign data (L6–L9), and the formal proofs.
