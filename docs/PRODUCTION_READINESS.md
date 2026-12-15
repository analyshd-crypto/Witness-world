# Production readiness — Witness World / TRION local build

This runbook maps the TRION specification (`TRION.md`, Parts 10, 14, and 15)
and the Witness World documents to what this repository actually is today: a
single-operator, loopback-first Witness World application with a research
formula workbench. It separates (a) what is built and verified locally,
(b) what fails closed until an operator supplies credentials/infrastructure,
and (c) what the full TRION mainnet specification still requires. Nothing in
section (c) is claimed as done.

## Verified locally (run before any deployment)

From the repository root on Windows (PowerShell):

```powershell
.\.venv\Scripts\python.exe -m compileall -q backend tests
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
```

```powershell
# Frontend + SDK (from frontend/)
node build.mjs
node node_modules/typescript/bin/tsc --project ../sdk/typescript/tsconfig.json
node --experimental-strip-types ../sdk/typescript/runtime-tests/client.test.mjs
```

```powershell
# Go gateway
go test ./...        # in gateway/

# Rust integrity core
cargo test --locked  # in rust/trion-core/

# Android debug APK (requires JDK 17+ and an Android SDK with platform 35;
# the Gradle wrapper is checked in)
$env:ANDROID_HOME = 'C:\Android\Sdk'   # or your SDK path
.\gradlew.bat -p android assembleDebug --no-daemon
```

Expected results at the time of writing: Python suite green (see the test
run output for the current count; 1 skipped), SDK runtime tests 14/14, Go gateway tests pass, Rust tests pass
(3/3), Android `assembleDebug` produces
`android/app/build/outputs/apk/debug/app-debug.apk`.

The Docker image (`Dockerfile` + `compose.yaml`) additionally runs the Julia
math-validation tests and the C++ spectral tests inside the image build.
Docker was not available on the development machine, so the image build is
**not** claimed as verified locally; run `docker compose build` in CI or on
the deployment host and treat a failure there as blocking.

## Fail-closed boundaries (verified by tests)

These behaviours are enforced in code and covered by tests; do not weaken
them to "make it work" in production without replacing them with the real
integration:

- **Money**: Love Protocol investments are local WIT accounting records
  (`settlement: false`). Real support payments settle only through the
  configured Paystack path: verified email, confirmed payout account,
  provider-verified webhook/return, and a public HTTPS base URL. With no
  Paystack configuration, payment status is `not_configured`/`misconfigured`
  and support requests are recorded as intents only.
- **Auto policy**: `auto_connect` / `auto_certify` / `auto_fund` are local
  proposals. `execution_enabled` is always `false`; no outbound contact,
  identity certification, or transfer occurs. The eligibility label is
  `LOCAL_POLICY_CANDIDATE` / `local_policy_only_not_identity_verified`.
- **USSD**: the simulator endpoint is disabled when
  `TRION_USSD_SIMULATOR_ENABLED=false` (the Compose default). A live
  telecom webhook (`POST /api/ussd`) must be deployed behind HTTPS with
  `TRION_USSD_CALLBACK_SECRET` set and the provider/proxy presenting the
  secret; without a short code and provider credentials it stays a local
  simulator.
- **Validators/oracle**: there is no validator network, HSM fleet, or
  mainnet signal emission in this build. `INIT_valid` and the Part 14
  governance gates exist as calculator functions only. The formula catalog
  reports `local research prototype; not a live oracle or financial service`.
- **Android**: the debug APK builds and is read-only. A release build still
  needs a signing keystore, an HTTPS API base URL, and removal of the
  cleartext-traffic allowance in the manifest.

## Deployment shape

- Native Windows: `setup-timescale.ps1` then `start.ps1` (TimescaleDB on
  loopback 55432, FastAPI on 8001, Go gateway on 8000). This is a
  development/preview topology: loopback only, no TLS termination.
- Containers: `docker compose up` builds the multi-stage image (Julia math
  validation, C++ signal core, Go gateway, Rust core + WASM, frontend) and
  runs TimescaleDB with a restricted app role. Ports bind to loopback by
  default; put a TLS-terminating reverse proxy in front before any public
  exposure, and keep the USSD simulator disabled.
- Backups: `backup-timescale.ps1` / `restore-timescale.ps1` create and
  restore verified database + media sets. Schedule them and copy sets
  off-device; the scripts alone do not provide off-device retention.

## Required before calling this "production TRION"

Per `TRION.md` Parts 9, 10, and 14, none of which a single machine can
satisfy:

1. 100+ validators across 4+ continents with HSM-backed keys, staking and
   slashing contracts, and the initialization ceremony (`INIT_valid`).
2. Multi-chain indexers (3+ chains), FAISS archetype search at scale, and
   the staged L0–L10 build program with its formal-verification gates.
3. Live operator integrations: Paystack (or successor) production keys with
   webhook verification, SMTP for email verification, and a telecom USSD
   short code with callback authentication.
4. Public HTTPS termination, secrets management, monitoring/alerting,
   off-device backups with restore drills, and an independent security
   review.

Until those exist, describe this system accurately: a production-*quality*
local Witness World application and TRION research implementation — not a
live oracle, payment service, or validator network.
