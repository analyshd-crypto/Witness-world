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
| L0 primitives | BH/HashDNA (L0.1), entity resolution (L0.2), resonance (L0.3), conservation (L0.4), selection (L0.5), fitness (L0.6) | Action + investment events become APP BHs committed to Akashic head | `protocol.behavioral_hash`, `action_economy._behavioral_hash_for_action`, `entity_resolution`, `fitness`, `_information_conservation_for_action` | Wired: BH/conservation/selection on actions; L0.2 local address-evidence clustering (`POST /api/entity-resolution/cluster`); L0.6 local evidenced fitness (`GET/POST /api/beo/{beo_id}/fitness*`). No chain indexer or independent outcome verifier. |
| L1 physical | Φ richness, 7 manipulation fingerprints, TC, TI | 9 action features → Φ, Φ_adj discounts physical plane | `compute_features`, `rust_integrity.physical_richness` / `protocol.physical_richness`, `manipulation_fingerprints`, `_local_manipulation_observations` | Wired (Rust core computes Shannon entropy and Φ; local FAKE_VOLUME subset; other inputs unavailable locally) |
| L2 Akashic | Depth integral, archetype cosine, genesis decay, resurrection, fork, trajectory | Action vector → archetype matches + conf_genesis; L2.7 trajectory anomaly with local review lock | `archetype_matches`, `archetype_vectors.json`, `genesis_confidence`, `_trajectory_anomaly`, `review_trajectory_lock` | Wired for depth/genesis/archetype and L2.7 action-vector anomaly candidate; owner review can clear or maintain the lock (`GET/POST /api/beo/{beo_id}/trajectory-anomaly*`); resurrection/fork calculator-level |
| L3 mental/ANIMA | M, OE, ANIMA distributions, credibility, reflexivity, IM | Caller-supplied documents as text digests, token/lexicon analysis, source-credibility events | `anima`, `protocol` L3 calculators, `/api/beo/{beo_id}/anima*` | Local heuristic proxy only; no outbound crawler, no trained model, no 90-day accuracy history; ANIMA score stays unavailable |
| L4 spiritual/security | Diversity BFT Σ, GK evolution, HHI, slashing, bootstrap | Genomic key rotates per action; validator registry, Ed25519 attestations, incidents, disputes, local consensus round; governance guards read validator network data | `living_security`, `protocol` L4, `validators`, `bft`, `/api/validators*`, `contracts/ValidatorStaking.*` | Wired locally: registry supports 100+ records, incidents/disputes usable via local admin role (`TRION_LOCAL_ADMIN_USERNAMES` or `scripts/local_admin.py`), consensus arithmetic round stores a digest record. No distributed network or audited contracts; staking sketches are undeployed and uncompiled |
| L5 master | Θ(t), five-plane C(t), T(t), structured SILENCE | Snapshot per action via `master_equation` | `beo.compute_snapshot` | Wired with labelled plane proxies (physical real) |
| L6–L9 extended | BC/BRT, NL/EP, SBA, XSL | Explicit account readings stored as Akashic entries `reading.<kind>`, optional local calibration check | `readings`, `calibration`, `protocol` L6–L9, `/api/beo/{beo_id}/readings`, `GET /api/readings/sources` | Persisted explicit readings with digests and optional local reference-pair calibration; all values caller-supplied unverified; external sources not configured and listed as unavailable |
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
| Haskell proofs | `formal/` (`Trion/Core.hs`, `Trion/Invariants.hs`, `PROOFS.md`) | Pure arithmetic models and named invariants plus proof sketches; not compiled or machine-checked (no GHC/Lean/Coq/TLA+ on this machine) |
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

## Pass 2: review locks, local admin routes, remaining levels

- **Trajectory lock review.** `action_economy._trajectory_lock_state` replays
action payloads and `review.trajectory_anomaly` owner reviews. While locked,
`conf_genesis` is frozen at the lock action value. `GET /api/beo/{beo_id}/trajectory-anomaly`
returns state; `POST /api/beo/{beo_id}/trajectory-anomaly/review` (owner + CSRF)
accepts `decision: "clear" | "maintain"` and appends an Akashic review entry.
After `clear`, a later action grows `conf_genesis` from the accumulated depth
again. No stored action or divergence value changes. Covered by
`tests/test_rebuild_levels.py` (lock, maintain, clear, resume growth).
- **Validator incidents and disputes usable locally.** Local admin role comes
from `TRION_LOCAL_ADMIN_USERNAMES` (comma-separated local usernames) or
`scripts/local_admin.py grant <username>`. Added `GET /api/validators/disputes`
(admin sees all; owners see their own), parsed evidence/reviewer JSON in
listing responses, and fixed incident creation to read the calculator keys
`proposed_rate`/`proposed_amount`. UI view `ValidatorsView` drives register,
incident, dispute and resolution routes; SDK methods cover all of them.
- **L0.2 address clustering.** `backend/entity_resolution.py` clusters
caller-supplied address records with the protocol weights and thresholds
(common funding 0.40, synchronized timing > 0.85 at 0.25, shared contract 0.25,
behavioral similarity > 0.80 at 0.10, candidate confidence > 0.75). Returns
candidate clusters with `identity_verified: false`; no chain indexer runs.
- **L0.6 validated fitness inputs.** `backend/fitness.py` keeps fitness
unavailable until local evidence exists: predictive accuracy needs ≥ 5
caller-supplied prediction outcomes, adaptation speed needs ≥ 6, information
efficiency and Love come from the BEO's local action ledger. Outcomes are
stored as private Akashic entries `fitness.outcome`; labels stay explicit.
- **L3 ANIMA local analysis.** `backend/anima.py` ingests caller-supplied
documents (stores only SHA-3 text digest and token statistics), tracks L3.4
source-credibility events with daily decay, and computes labelled heuristic
proxies for pattern coherence and cross-source agreement. No network crawler,
trained model, or 90-day accuracy history exists; the ANIMA score stays
`disabled`/unavailable and output is distribution-only when probabilities are
supplied.
- **L4 local consensus and contracts.** `backend/bft.py` runs one in-process
diversity-weighted arithmetic round over registered local validators and
stores a digest record; no peer-to-peer transport or safety proof. Local
registry was verified at 101+ validators (HHI and continent coverage).
`contracts/ValidatorStaking.sol` and `.vy` are undeployed, unaudited,
uncompiled sketches for L4.9 staking/slashing/disputes.
- **L6–L9 local calibration.** `backend/calibration.py` adds optional
caller-supplied reference-pair calibration checks to readings (bias, MAE,
RMSE, pass/fail against tolerance) and a source catalog where every external
source is `not_configured`; `GET /api/readings/sources` exposes that honestly.
- **Formal artefacts.** `formal/Trion/Core.hs`, `Trion/Invariants.hs`,
`trion-core.cabal`, and `PROOFS.md` model conservation, entropy, fitness,
trajectory flag semantics, diversity cancellation, and slash bounds. No GHC,
Lean, Coq, or TLA+ exists on this machine; nothing in `formal/` was compiled
or machine-checked, and Part 13 claims remain unproved here.
- **UI.** BeoView now shows `conf_genesis`, lock/review controls, and latest
readings; new `ValidatorsView` and `LabView` pages were added to the nav and
built into `frontend/dist`. Frontend build and SDK runtime tests (16) pass.

Still external/unavailable: a chain indexer and independent identity audit for
L0.2; independently verified outcomes for L0.6; a crawler, trained NLP model
and realized accuracy history for L3; a distributed BFT network with 100+
independent operators, audited/compiled staking contracts and real slashing
funds for L4; external calibrated ecological/liquidity/energy/sovereign/species
sources for L6–L9; and machine-checked proofs.

## Pass 3: community layer and L2.2 archetype catalogue

- **L2.2 archetype catalogue.** `GET /api/archetypes` reads
  `backend/archetype_vectors.json` and returns the eight local prototype
  vectors, the nine-feature order, descriptions and image URLs. The new
  **Archetypes** page and the BEO directory cards use these images. Images are
  illustrative photos fetched online from Picsum (Unsplash); they are not
  measurements, archetype portraits or validated archetype models. The
  prototype vectors stay labelled as local scoring conventions.
- **Media previews and upload at creation.** The creation list returns
  `preview_media` (first three media files) and `media_count`; the share-work
  form can attach a JPEG/PNG/WebP photo or MP4/WebM video as the record is
  created. Public media uses a one-hour cache header; private media stays
  `no-store`. Files remain stored outside the web root with random storage keys.
- **Comments (Witness World product layer, not a TRION measured signal).**
  New `creation_comments` table (schema version 7 in SQLite and TimescaleDB)
  with `GET/POST /api/creations/{id}/comments` and `DELETE
  /api/creations/{id}/comments/{comment_id}`. Only public creations accept
  comments; authors of a comment or the record can remove it. Comments write
  world events, audit entries and an in-app notification. They are
  user-supplied records and do not change witness counts, BEO depth, coherence
  or score.
- **Demo community.** `scripts/seed_demo_community.py` populates 105 local
  fictional accounts, public profiles, actions, 130 public work records with
  photos/videos/evidence, witnesses and comments through the real API routes.
  All demo rows stay local demo data, not verified users or measurements.
- **SDK and UI.** SDK methods `creationComments`, `addComment`, `deleteComment`
  and `archetypes` with runtime tests. Work cards show media previews and
  comment counts; the record modal has a comment thread; the inbox shows
  comment notifications.
