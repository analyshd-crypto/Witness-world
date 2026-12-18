# Witness World — PROGRESS (evidence log)

Executed from `WITNESS_WORLD_BUILD_PROMPT.md` §13 phase-by-phase against the
existing stack (FastAPI + React/Vite + Go gateway + Rust core + C++ signal
core + TypeScript SDK + Android). Stack deviation from §7.2's TS monorepo is
the §7.1 pragmatic choice, documented in README/PRODUCTION_READINESS:
Python `backend/protocol.py` is the `trion-core` equivalent (pure named
functions + tests + Julia golden fixtures), SQLAlchemy/SQLite+TimescaleDB
replaces Prisma, the Vite SPA replaces Next.js, and browser QA + TestClient
suites replace Playwright. No feature from §1.3's honest-translation layer is
faked: simulated/local data is labelled, silence stays structured, consent
is explicit, and money movement requires the configured provider path.

## Phase gates (§13)

- [x] **Phase 0 — Scaffold & runbook.** Monorepo-equivalent layout, `.env.example`,
  README runbook, this PROGRESS.md. Gate: compile + frontend build green.
  Evidence: `python -m compileall` OK; `node build.mjs` OK (341.0kb app.js).
- [x] **Phase 1 — trion-core maths.** All Appendix-A formula IDs implemented as
  tested pure functions in `backend/protocol.py` (87 callable operations).
  Gate: protocol suites pass; oak golden vector Φ≈0.874, coherence within
  ±0.05 of 0.89 under the ECOSYSTEM profile; $10,000 split exact
  (850000/150000 → 60000/45000/30000/15000); SILENCE carries `silence_detail`;
  ANIMA output is distribution-typed with no point-prediction field.
  Evidence: `tests.test_protocol*` + `tests.test_calculator_catalog` green.
- [x] **Phase 2 — Database.** SQLite + TimescaleDB schemas (v6), append-only
  triggers on ledgers/Akashic, seed samples gated by `TRION_SEED_DEMO_DATA`.
  Gate: fresh-DB test suites migrate+seed idempotently; ledger split sums
  enforced by DB CHECK constraints and unit invariants.
- [x] **Phase 3 — API core.** Auth+CSRF, BEOs, creations→witness→actions
  pipeline, feed (APP-8-style filters + investor/witness counts), Akashic
  provenance/verify, protocol catalog/calculate. Gate: routes + product-flow
  integration tests green (forced-scenario coverage in economy/routes suites).
  Backend-only chain proof: `scripts/backend_chain_check.py` (isolated DB)
  passes 32 checks — register → action (coherence/depth/archetype/genomic
  generation) → Akashic entry+snapshot+moat rows → chain verify → security
  status read-only (no assessment mutation on GET) → investment split exact.
- [x] **Phase 4 — Money.** 85/15 + 40/30/20/10 integer splits, penny edge
  (1-unit pools carry over), Love idempotency replay safe, pooled
  creator-funding allocation weighted depth×coherence×Love (F=0 if Love=0),
  ineligible BEOs receive nothing. Evidence: `test_love_idempotency_replay_and_ten_thousand_split`.
- [x] **Phase 5 — Connections.** APP-7 matcher with exact blueprint weights
  (domain overlap .30, archetype complementarity .20, min coherence .20,
  L0.3 resonance .15, geography .15), typed suggestions with reasons,
  accept/decline lifecycle incl. re-request after decline.
  Partial: Conscious/K annotations are not a dedicated table/UI yet; the
  snapshot conscious plane uses the consistency feature proxy (labelled).
- [~] **Phase 6 — Nature/AI/Nation depth.** BC/XSL/SBA/NL/EP calculators +
  entity-kind feature semantics exist; sensor analysis endpoint is stateless
  (TI components validated, result not persisted as readings). Partial:
  no `sensor_readings`/`bc_xsl_sba_readings` tables or guardian console yet.
- [~] **Phase 7 — Validators simulation & governance.** HHI tiers, slashing
  arithmetic, dispute outcome, INIT/AWA/Gratitude guards implemented as
  calculators + `GET /api/governance` computed checklist (demo_mode).
  Partial: no live validator rounds/panel; `validators.py` remains unwired.
- [x] **Phase 8 — Frontend shell.** React SPA, 14-item nav (5 verbs + Commons
  family), design tokens, DEMO labelling ("Local demo data" pill), loading/
  empty/error states with retry. Evidence: browser QA all nav pages render,
  zero console errors.
- [x] **Phase 9 — Feed/BEO/Signal/Grow.** BEO profile shows depth, coherence,
  Love, negative space, BRT, archetype, genomic signature, provenance,
  reflexivity availability, funding gate checks, latest features. Evidence:
  browser QA opened a BEO profile (Grow fields present); SILENCE candidate
  shape unit-tested with `silence_detail` + limiting plane.
- [x] **Phase 10 — Create/Invest/Connect flows.** CreateAction form, Invest
  with stable idempotency keys, Connect suggestions + inbox. Evidence:
  API suites (create→score, invest→split, match→suggest) + browser QA of
  signed-out gates (Sign-in buttons, profile-loading state).
- [x] **Phase 11 — Commons/Falsifiability/Settings.** Commons model page +
  Love totals (gross_units/commons_units fixed), F1–F15 registry endpoint and
  Research-page section with honest `NO_DATA` statuses, consent/export/delete
  account flows. Evidence: browser QA shows F1/F15/NO_DATA; routes tests
  assert 15 rows.
- [~] **Phase 12 — Hardening & handover.** Docker/CI shapes exist
  (`Dockerfile`, `compose.yaml`) but Docker is not installed on this machine,
  so the image build is **unverified locally** (see PRODUCTION_READINESS).
  SDK example script added and run. Android debug APK builds.

## Global Definition of Done (§14.3)

- [x] Clean-tree equivalent of `install && db:seed && build && test && e2e`:
  `python -m unittest discover` → **144 tests OK (skipped=1)**;
  `node build.mjs` OK; SDK `tsc` OK + runtime **14/14**; Go tests pass;
  Rust tests **3/3**; Android `assembleDebug` succeeds; browser e2e QA of
  every nav page with zero console errors.
- [ ] `docker compose up` healthy — **documented blocker**: Docker not
  installed on this machine; workaround is the native TimescaleDB path
  (`start.ps1`), which is running and verified.
- [x] Core loop covered by API suites (create action → coherence/depth move,
  invest 1+ units → 85/15 split, eligible BEO receives pooled allocation,
  APP-7 suggestion produced) and browser-verified signed-out flows.
- [x] Appendix-A formulas have passing unit/golden tests (protocol suites).
  CI_95 honesty: master candidates carry `confidence_interval` only when
  caller-supplied, labelled `unavailable_not_supplied` otherwise — never a
  fabricated interval.
- [x] Ledger invariants asserted in tests ($10k example, 1000-unit split,
  sub-split sums) and DB CHECK constraints (`commons = sum of categories`).
- [x] No likes/followers/viral/trending domain terms in UI copy (grep clean);
  DEMO labelling present ("Local demo data" pill, SIMULATED-style notices).
- [x] README runbook followed: `start-background.ps1` boots TimescaleDB +
  API + gateway; `http://127.0.0.1:8000/api/health` → ok (timescaledb
  2.32.2, schema 6, rust/signal ready, payments not_configured).
- [x] SDK example: `node --experimental-strip-types scripts/sdk-example.mjs`
  → health ok, getSignal SILENCE candidate, verifySignal executed,
  subscribe received 1 update in 5s, clean exit.

## Post-phase rebuild pass (TRION levels onto Witness World actions)

- [x] **L0.4 / L2.7 wired into action ingestion.** Every `record_action` carries
  `information_conservation` (local balance) and `trajectory_anomaly` (local
  action-vector divergence against the matched archetype prototype with the
  BEO's own prior history as baseline; needs ≥3 priors before a candidate).
  A candidate locks local `conf_genesis` growth for review. Profile Grow data
  and `GET /api/beo/{beo_id}` expose both fields.
- [x] **L1.1 in the Rust core.** Added `trion_shannon_entropy` and
  `trion_physical_richness` C ABI exports plus golden-vector tests (5/5 Rust
  tests pass); the native DLL and WASM were rebuilt. Action Φ uses the native
  function with an identical Python fallback.
- [x] **L4 validator API wired.** `GET/POST /api/validators`,
  `POST /api/validators/attest`, finality, incident list/create, dispute
  filing and admin resolution. Attestations verify Ed25519 signatures over a
  recorded Akashic checkpoint root. Governance INIT checks now read validator
  count and continent coverage from the local registry.
- [x] **L6–L9 readings persisted.** `backend/readings.py` writes explicit
  readings as append-only Akashic entries (`reading.<kind>`) with a payload
  digest; `GET/POST /api/beo/{beo_id}/readings`; profile carries latest
  reading per kind. All values stay `caller_supplied_unverified`.
- [x] **TypeScript SDK.** Added `beoReadings`, `recordReading`, `validators`;
  SDK `tsc` passes and runtime tests 15/15.
- [x] **Checks.** New suites `tests/test_readings.py` (3) and
  `tests/test_rebuild_levels.py` (3) pass; focused economy/routes/Rust tests
  pass; full Python suite run after these changes.
- External/unavailable items are listed in `docs/TRION_REBUILD_ARCHITECTURE.md`:
  address clustering (L0.2), validated fitness inputs (L0.6), ANIMA crawler
  (L3), distributed BFT network and staking contracts (L4), calibrated
  ecological/sovereign data (L6–L9), and formal proofs.

## Pass 2 (review lock, local admin routes, remaining levels)

- [x] **Trajectory lock review/clear.** `GET /api/beo/{beo_id}/trajectory-anomaly`
  and owner+CSRF `POST /api/beo/{beo_id}/trajectory-anomaly/review` with
  `decision: clear | maintain` append `review.trajectory_anomaly` Akashic
  entries. `conf_genesis` freezes while locked and resumes growth after clear.
  Test in `tests/test_rebuild_levels.py` covers lock, maintain, clear, review
  state and resumed growth.
- [x] **Validator incidents and disputes usable locally.** Local admin role
  via `TRION_LOCAL_ADMIN_USERNAMES` or `scripts/local_admin.py`; fixed
  incident key names; added `GET /api/validators/disputes`; parsed JSON in
  incident/dispute listings. Test covers admin denial/allow and full
  incident → dispute → resolution cycle.
- [x] **L0.2** `backend/entity_resolution.py` + `POST /api/entity-resolution/cluster`
  (caller-supplied evidence; candidate_only, identity_verified false).
- [x] **L0.6** `backend/fitness.py` + fitness routes; unavailable until ≥5
  caller-supplied outcomes; ICE/Love from local action ledger.
- [x] **L3** `backend/anima.py` + ANIMA routes; caller-supplied documents
  stored as digests, deterministic token/lexicon analysis, source credibility
  events; labelled no-trained-model and no-crawler; ANIMA score unavailable.
- [x] **L4** `backend/bft.py` local consensus round route; registry verified
  with 101+ local validators; `contracts/ValidatorStaking.sol` and `.vy`
  sketches (undeployed, uncompiled, unaudited).
- [x] **L6–L9** `backend/calibration.py` local reference-pair calibration in
  readings + `GET /api/readings/sources` (external sources not configured).
- [x] **Formal artefacts** `formal/Trion/Core.hs`, `Invariants.hs`,
  `PROOFS.md`, cabal file (not compiled; no GHC/Lean/Coq/TLA+ here).
- [x] **UI** BeoView lock review/readings, ValidatorsView, LabView in nav;
  frontend build passes and SDK runtime tests pass (16).
- [x] **Tests** `tests/test_levels_pass2.py` (6 tests) and updated
  `tests/test_rebuild_levels.py` pass; full suite run after these changes.
- Still external/unavailable: real chain indexer/identity audit, independently
  verified outcomes, trained ANIMA models/crawler, distributed validator
  network/audited contracts, external calibrated data sources, machine-checked
  proofs. UI was built and served but not visually reviewed here.

## Pass 3 (community interaction, archetype gallery, demo community)

- [x] **Comments.** Added `creation_comments` table (SQLite + TimescaleDB schema version 7, migration applied), `GET/POST /api/creations/{id}/comments` and `DELETE /api/creations/{id}/comments/{comment_id}`. Comment author or creation owner can remove a comment. Comments record world events, audit entries and an in-app notification to the creation author. Public creations only; comment text is 2–1000 characters. Comments are user-supplied records and do not change witness counts or BEO scores.
- [x] **Media previews and upload at creation.** `/api/creations` now includes `comment_count`, `media_count` and up to three `preview_media` items. Work cards show the first photo/video preview, and the share-work form can attach one photo or short video when the record is created. Public media is cached for one hour; private media stays `no-store`.
- [x] **Archetype library (L2.2 alignment).** `GET /api/archetypes` exposes the eight local prototype vectors from `backend/archetype_vectors.json`, descriptions and image URLs. New **Archetypes** page shows the gallery; BEO directory cards show the archetype image. Illustrative photos were fetched from Picsum (Unsplash) into `frontend/public/archetypes/` and are copied into the build under `/assets/archetypes/`. They are labelled as illustrative, not measurements or portraits.
- [x] **Demo community seed.** `scripts/seed_demo_community.py` creates 105 fictional local accounts (shared demo password `LocalDemoWitness2026!`), public profiles, around 500 public actions, 130 public work records with photos and 4 short demo videos, evidence notes, around 500 witnesses and around 300 comments. Media uploads, creations, witnesses and comments go through the real FastAPI routes and the restricted database role. Demo data is labelled in the script and docs; photo/video sources are illustrative (Picsum/Unsplash; Big Buck Bunny, CC-BY 3.0).
- [x] **SDK and tests.** Added `creationComments`, `addComment`, `deleteComment`, `archetypes` SDK methods with runtime test coverage (17 tests pass); `tests/test_comments_archetypes.py` covers preview media, comments, notifications, permissions, private-creation rejection and the archetype catalog.
- External/unavailable items remain as listed above. The seeded accounts, media and comments are local demo content, not real users, identity proof or scientific observations.

## Pass 4 (varied media, northern Nigerian commons, pagination)

- [x] **Varied media pool.** Added `scripts/fetch_demo_media.py`, which downloads 300 unique illustrative photos from Picsum (unique seeds) and four public sample video clips into `data/demo_media/` (ignored by git). The general demo keeps its 24-photo pool and four videos; the northern seed uses the new 300-photo pool and four clips.
- [x] **Northern Nigerian commons seed.** Added `scripts/seed_nigerian_commons.py`: 70 fictional northern Nigerian accounts across 26 northern cities, 520 public works built from 60 northern commons problem templates (water, dry-season farming, grain storage, solar power, clinics, schools, sanitation, grazing corridors, roads, markets, crafts and local records), each with varied media (566 images, 26 videos), evidence on most records, 1,820 witnesses and 1,300 comments. All records use the real FastAPI routes. The script refuses fewer than 500 works and refuses to run twice.
- [x] **Live data.** After reseeding with consistent neighbourhood names, the local database has 181 users (175 fictional demo accounts plus existing local accounts), 659 public work records, 2,408 witnesses and about 1,700 comments. The audit hash chain verifies and append-only triggers remain enabled.
- [x] **Feed usability.** The overview and living-map pages now show 24/30 cards at a time with a **Show more** button. The work filter row adds quick filters **Nigeria commons** and **Northern Nigeria**.
- [x] **Checks.** Frontend build passes; Python test suite, SDK typecheck/runtime tests, live API checks and browser checks cover the new northern works, media, pagination and filters.

## App currently running

`http://127.0.0.1:8000` (loopback; started via `start-background.ps1`).
Stop with `.\stop-background.ps1`.
