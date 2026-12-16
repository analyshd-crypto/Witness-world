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

## App currently running

`http://127.0.0.1:8000` (loopback; started via `start-background.ps1`).
Stop with `.\stop-background.ps1`.
