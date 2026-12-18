# Witness World · TRION Commons

Witness World is a React and FastAPI app for keeping a record of work, choosing what to share, witnessing public work, adding evidence, and making co-creator requests. A Go HTTP gateway fronts the API. The BEO is an account and entity record with locally computed behavioural scores (depth, coherence, Love, archetype) that are research records, not identity verification or a measure of a person's worth.

## Run the app on this computer

From this folder in PowerShell:

```powershell
.\start.ps1
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). This computer is initialized to use the local PostgreSQL 17.12 + TimescaleDB 2.32.2 server and the existing Witness World account and records were copied into it. The SQLite source file remains in place as a recovery copy. The Go gateway listens on loopback port 8000, FastAPI listens on loopback port 8001, and PostgreSQL listens on loopback port 55432. To rebuild the services after source changes:

On Windows, setup, startup, backup, and restore run `scripts/secure_local_data.ps1`. It protects the local database cluster, SQLite recovery copy, media, logs, and backup files so only the current account, SYSTEM, and local administrators can read them.

```powershell
.\build.ps1
```

The React build uses pinned React, lucide-react and esbuild-wasm dependencies. The Go gateway serves as the loopback front door and forwards to FastAPI; FastAPI serves the UI and API. The gateway limits headers and request bodies, caps concurrency, rejects unapproved Host values, replaces client-supplied forwarding and request-ID headers, and uses bounded upstream timeouts. Uvicorn trusts forwarding headers only from the loopback gateway. Startup and `/api/health` verify database readiness plus the native Rust integrity and C++ signal-processing libraries. Core health, session, profile, connection, record-integrity, and timeline routes have typed response models published through OpenAPI. Required profile, work, evidence, and research text is trimmed and whitespace-only values are rejected before any database write. The first browser visit lets a member register or sign in. Keep the PowerShell window running while using the app.

For a persistent local session, run `.\start-background.ps1`. It starts TimescaleDB independently, launches FastAPI and the Go gateway in hidden processes, waits for both the API health route and React page, writes restricted local logs, and records the process tree. Open [http://127.0.0.1:8000](http://127.0.0.1:8000); stop the app services with `.\stop-background.ps1`. TimescaleDB can then be stopped separately with `.\stop-timescale.ps1`. The gateway and database stay on loopback; this does not publish the site to the internet or local network.

## Product flows

- Register and sign in with a local account.
- On a server with SMTP configured, verify an email address before sign-in. Verification links expire after 24 hours, are single-use, and contain a token whose digest alone is stored. Members can resend a link or change their address after confirming their password. This loopback instance leaves SMTP unconfigured, so local sign-up does not require email.
- Save work privately by default, or explicitly publish it to the public commons.
- Add public or private evidence to work you own. Each evidence record has a provenance digest.
- Attach JPG, PNG, WebP, MP4 or WebM files to your work. Uploads are private by default with the creation, have a 20 MiB per-file limit and share a 512 MiB / 100-file per-account quota. Files stay outside the web root and are served through an access-checked media route. A matching file signature and SHA-256 digest support safe handling and integrity checks; they do not independently prove a file's contents or provenance.
- Record one witness action per account and public creation. A witness is not an endorsement or payment.
- Inspect each submitted record's visible history and recompute stored world-event and evidence digests. Private evidence and private event entries are returned only to the record owner. A matching digest checks byte consistency; it does not prove authorship or truth.
- Browse a living directory of public creations, search by domain and topic, and send co-creator requests to registered owners of public work. L0.3 explains shared-topic prompts using only public tags; private tags do not affect suggestions. Recipients can accept or decline in the in-app inbox.
- Draft falsifiable TRION claims privately, then publish them explicitly with their test method and failure criteria. Researchers can attach private or public evidence reports; outcomes remain submitter-reported and are never turned into scores or automatic verdicts. See the [research registry lifecycle and API](docs/RESEARCH_REGISTRY.md).
- Manage the private account BEO, update the profile, change or recover the password, rotate one-time recovery codes, export account data, and delete the account.
- Inspect recorded world activity and the proposed commons allocation. This local instance leaves payment processing disabled until an operator configures Paystack secrets and a public HTTPS URL.
- Submit an explicitly supplied sample frame through the authenticated `POST /api/integrations/sensors/analyze` research endpoint. Its C++20 FFT returns spectral features; the frame and result are not stored, no physical sensor or calibration is connected, and output does not change Witness World records or decisions.

## Data and protocol architecture

Domain records live in relational tables. Explicit account actions create `world_events`. This computer uses TimescaleDB hypertables for `world_events`, `witness_events`, and configured raw `evm_logs`; the SQLite fallback remains available on a fresh install before Timescale is set up. The Rust native library computes event/evidence complementary-strand digests at the backend write and verification paths, and the same Rust core is compiled to WebAssembly for privacy-export verification in the browser. An SHA3-linked audit log records application writes. Both hash paths establish data consistency with submitted bytes, not real-world identity, authorship, or truth.

The backend exposes 87 callable formula operations through an authenticated research API; the product interface does not present them as calculators or as evidence of identity, ecological health, credit, eligibility, or security. The PDF claims 57 formulas but does not provide an itemized one-to-one registry, so the code's operation count is not a coverage proof. Operations that need historical chain data, calibrated sensors, validators, or reviewed baselines accept no invented data and cannot make product decisions. The source specification's mathematical and four proof claims have not been independently established. The sensor frame endpoint is authenticated, same-origin and CSRF-checked; its 16,384-sample cap is within the API's 1 MiB JSON limit and it does not persist frames or results.

## TRION rebuild routes and local reviewer role

Witness World is the TRION engine with human/entity actions as the ingest source. The rebuild adds: trajectory anomaly review lock endpoints (`GET /api/beo/{beo_id}/trajectory-anomaly`, owner `POST /api/beo/{beo_id}/trajectory-anomaly/review` with `clear` or `maintain`), L0.2 local address-evidence clustering (`POST /api/entity-resolution/cluster`), L0.6 fitness inputs (`GET/POST /api/beo/{beo_id}/fitness*`), L3 caller-supplied ANIMA document analysis (`GET/POST /api/beo/{beo_id}/anima*`), local validator consensus arithmetic (`POST /api/validators/consensus`), validator dispute listing (`GET /api/validators/disputes`), optional local reference-pair calibration on readings, and `GET /api/readings/sources`. The UI adds lock review controls to the BEO directory and new Validators and TRION lab pages. All of these stay research records: no external crawler, trained model, data source, distributed validator network or funds movement is active.

The validator incident and dispute resolution routes need the local `admin` reviewer role. For a local account, set `TRION_LOCAL_ADMIN_USERNAMES=<username>` in the environment for the API process, or run `.venv/Scripts/python.exe scripts/local_admin.py grant <username>`. This is a local-machine role only, not a remote governance or security boundary. See `docs/TRION_REBUILD_ARCHITECTURE.md` for the level table and the explicit list of external items that remain unavailable. Formal Haskell models and proof sketches live in `formal/` and are not compiled on this machine.

## Demo community, comments and archetype gallery

- Work records accept photos (JPEG, PNG, WebP) and short videos (MP4, WebM) from the record owner through `POST /api/creations/{id}/media`; the share-work form can attach a photo or video at creation time. Work cards show the first attached photo/video as a preview.
- Comments are stored in `creation_comments` (schema version 7) with routes `GET/POST /api/creations/{id}/comments` and owner/comment-author `DELETE /api/creations/{id}/comments/{comment_id}`. Comments are user-supplied records. They do not change witness counts or BEO scores.
- `GET /api/archetypes` returns the eight local archetype prototypes, descriptions and image URLs. The new **Archetypes** page displays them. Archetype images are illustrative photos from Picsum (Unsplash) stored under `frontend/public/archetypes/` and built into `/assets/archetypes/`. They are not measurements or portraits of real people.
- `.venv/Scripts/python.exe scripts/seed_demo_community.py` creates a local demo community: 105 fictional accounts (`amara.obi` and others, shared demo password `LocalDemoWitness2026!`), public profiles, witnessed actions, 130 public work records with photos and a short demo video (`Big Buck Bunny`, Blender Foundation, CC-BY 3.0, used as an illustrative local attachment), evidence, witnesses and comments. The script calls the same API routes as the browser and refuses to run twice. Demo accounts and records are local fictional examples for UI evaluation only; they are not verified people or real-world measurements. Demo media is cached in `data/demo_media/` and is not committed.
- `.venv/Scripts/python.exe scripts/fetch_demo_media.py` downloads 300 varied illustrative photos (Picsum/Unsplash) and four public sample clips into `data/demo_media/` (ignored by git). The northern seeder calls it automatically when the files are missing.
- `.venv/Scripts/python.exe scripts/seed_nigerian_commons.py` adds 70 fictional northern Nigerian accounts and 520 public works about northern commons problems: boreholes, dry-season irrigation, grain storage, solar power, clinics, schools, sanitation, grazing corridors, roads, markets, crafts and local records. Each work has varied illustrative media (the 300-photo pool plus 26 video attachments from four clips), evidence on most records, witnesses and comments. The current local database has 175 fictional demo accounts plus existing local accounts (181 users), 659 public work records (520 northern Nigeria), 2,408 witnesses, 1,820 new northern witnesses and about 1,700 comments. The overview shows 24 cards at a time with **Show more work** and quick filters **Nigeria commons** and **Northern Nigeria**. All demo accounts share `LocalDemoWitness2026!`. Media is illustrative only and all seeded records are local fictional demo data.

## TimescaleDB setup and operations

The native Windows installation is stored under this project and does not install a Windows service or alter another PostgreSQL installation. To prepare a new computer, run:

```powershell
.\setup-timescale.ps1
```

Setup downloads the EDB PostgreSQL archive and official TimescaleDB Windows release, checks each against a pinned SHA-256 digest, installs the extension into the project-owned PostgreSQL runtime, and creates a password-protected local cluster on port 55432. Database objects and append-only ledger triggers are administrator-owned; the application role has data access only, with no superuser, schema, database-creation, role-creation, or replication privileges. Random credentials live in the user-ACL-restricted `.env` file. The listener and API bind to `127.0.0.1`; do not expose them directly to a network. If an SQLite database exists, setup copies its rows transactionally and records migration version 2. The SQLite file is opened read-only and left unchanged. Re-running setup verifies the same pinned releases and skips a completed data migration.

Start the app with `.\start.ps1`; when the Timescale cluster exists this now selects it automatically. To start the database-backed app explicitly use `.\start-timescale.ps1`. When an application update adds or changes database objects, stop the API and run `.\setup-timescale.ps1` to apply the migration as the database administrator; the API role intentionally cannot create schema. Stop the API with Ctrl+C, and stop PostgreSQL cleanly with:

```powershell
.\stop-timescale.ps1
```

Create and integrity-check a user-only local backup set with `.\backup-timescale.ps1`. Each set includes a Timescale dump and a matching `witness-world-media-...tar.gz` archive for uploaded files. Keep and restore both files together. Restore creates a separate database and media directory, verifies startup through the restricted app role, checks the audit chain, and compares restored media against its database SHA-256 digests. It never overwrites active data. Use `-MakeActive` to select both restored paths in `.env` for the next launch:

```powershell
.\restore-timescale.ps1 -BackupFile .\data\timescale\backups\witness-world-YYYYMMDD-HHMMSS.dump
```

The restore script validates both archives, restores the database under the administrator role, safely extracts only generated media storage keys, reapplies restricted app permissions, and verifies app startup and media hashes through the app role. Add `-DiscardAfterValidation` for a restore drill that removes its temporary database and media after validation. The database has not been exposed outside this computer and does not yet have off-device backup, TLS termination, recovery email delivery, production proxy configuration, or independent security review.

Docker Compose remains available as an alternate deployment configuration. It is separate from the native instance and uses its own database on port 5432. The container entrypoint applies schema changes with the database administrator URL, provisions a separate restricted application role, verifies that role's privileges, removes the admin credentials from the application process environment, then supervises FastAPI on container loopback port 8001 behind the Go gateway on port 8000. `setup-timescale.ps1` creates the Docker app-role secret in `.env` as well. The Docker image/Compose path has not been executed on this computer because Docker is not installed. See `docs/PRODUCTION_READINESS.md` for the verified-local checks, fail-closed boundaries, and the operator-supplied integrations still required for public production use.

## Account security and limits

- New passwords require at least 15 characters, pass a curated local common/service-context blocklist, and are stored as salted scrypt hashes (N=2^17, r=8, p=1). Inputs allow up to 128 characters without composition rules. The local blocklist does not query a full breached-password corpus. Session cookies contain opaque random tokens; PostgreSQL stores token digests. Sessions expire after 12 hours.
- Email verification is opt-in through the operator's SMTP and public-base-URL settings. SMTP uses implicit TLS or STARTTLS with certificate verification. The database stores only SHA-256 verification-token digests with a 24-hour expiry; successful verification consumes each token once. Set the documented `TRION_SMTP_*` and `TRION_PUBLIC_BASE_URL` variables in the protected `.env`, then restart the API. HTTP public URLs are rejected outside loopback.
- Memory-hard password operations are limited to two concurrent checks per API process to bound memory use. When those slots are busy, authentication requests receive HTTP 429 with `Retry-After: 2` before an attempt is recorded.
- Registration creates ten random, one-time recovery codes. Only salted SHA-256 digests are stored; codes are shown once and can reset a lost password. Recovery revokes existing sessions, consumes the used code and is throttled with account/IP limits. Members can rotate their code set after confirming their password; rotation invalidates all older codes.
- Mutating requests require same-origin validation and a CSRF token. Failed login attempts are throttled at five per 15 minutes per client address and 20 per normalized username across addresses; account-creation attempts are capped at five per 15 minutes per address. The stored buckets are hashes, not raw usernames or addresses. Password changes rotate sessions.
- API responses use CSP, frame denial, MIME-sniffing protection, referrer and permissions policies, and `no-store` for API data. Request bodies are limited to 1 MB, except media uploads, which are limited to 20 MiB plus multipart framing.
- The Timescale audit log and commons ledger reject ordinary updates/deletes with database triggers, but a database owner or machine administrator can still alter them. The account export and deletion endpoints are included in the live database integration check.
- Seeded work stories are fictional examples, clearly marked and excluded from witness, funding-intent and co-creator actions. They have no scores or witness totals.
- The 85/15 and 40/30/20/10 figures are policy proposals. Paystack hosted checkout and verified settlement are available when an operator configures the provider; this local instance keeps payments disabled. Commons buckets are ledger accounting and do not initiate transfers. See the [payments runbook](docs/PAYMENTS.md).

### Optional Paystack hosted support payments

The backend supports Paystack hosted checkout, creator bank-account verification and subaccount splits. It stays disabled unless both provider secrets and a public HTTPS base URL are configured. The local loopback deployment has no provider credentials or public webhook URL, so this workspace does not move money.

For a hosted deployment, set `TRION_PAYSTACK_SECRET_KEY`, `TRION_PAYSTACK_WEBHOOK_SECRET` (`whsec_...`), `TRION_PAYSTACK_CURRENCY` and `TRION_PUBLIC_BASE_URL` in a protected environment file, then restart the API. Configure the Paystack dashboard webhook as `https://<your-domain>/api/integrations/payments/paystack/webhook` for `charge.success`. Keep the API behind a TLS reverse proxy and do not publish the local loopback server directly. The app requires a verified account email and a creator-confirmed bank-account name. Raw account numbers are sent directly to Paystack and are never stored in Witness World; the app retains only the Paystack subaccount code and account last four digits.

Creators use `GET /api/payments/banks`, `POST /api/payments/accounts/resolve`, then `POST /api/payments/accounts` after confirming the returned account name. Supporters call `POST /api/creations/{creation_id}/support`; when configured, the response includes a hosted checkout URL. A redirect is never treated as payment: the return route and signed webhook both verify the transaction server-side, require exact amount/currency/reference, and settle once. Paystack's subaccount `percentage_charge` routes the proposed gross 15% to the platform and 85% to the creator; provider fees are borne by the platform and recorded separately. The 40/30/20/10 commons buckets are accounting allocations only; this code does not make separate fund transfers from them. Refunds, chargebacks and payout reversals still require provider reconciliation and an operator workflow.

### Optional EVM raw-log ingestion

The API includes an opt-in single-chain EVM indexer. It accepts one operator-selected JSON-RPC endpoint, an expected chain ID, an explicit allowlist of contract addresses, a starting block, and a `safe` or `finalized` finality tag. It stores canonical block headers and raw logs in TimescaleDB, checks the provider's chain identity, resumes from a durable checkpoint, and rolls back orphaned rows if a reorganization reaches the checkpoint. RPC work is bounded by a 500-block range cap, request timeout, response-size limit, and 20,000-log batch cap. It never derives a Witness World score or claim from those logs.

To enable it, add these settings to the protected `.env` created by `setup-timescale.ps1`, then restart `start-timescale.ps1`:

```dotenv
TRION_EVM_RPC_URL=https://your-trusted-provider.example/your-private-key
TRION_EVM_CHAIN_ID=1
TRION_EVM_ADDRESSES=0x0000000000000000000000000000000000000000
TRION_EVM_START_BLOCK=19000000
TRION_EVM_FINALITY_TAG=finalized
```

Replace the endpoint and all-zero address with a private provider URL and reviewed contract address list. Set `TRION_EVM_START_BLOCK` to the contract deployment block or another justified point; starting at genesis can take a long time. The authenticated endpoint `/api/integrations/evm/status` reports progress and safe error codes without disclosing the provider URL. `/api/integrations/evm/logs` provides finalized log rows with address filtering and cursor pagination, and enforces the configured address allowlist. The indexer stays disabled when the RPC URL is absent. Unsupported finality tags and provider errors stop progress rather than silently falling back to `latest`.

The React app now uses a typed TypeScript SDK for its authenticated API requests. The SDK also defines the protocol's 19-signal envelope as a discriminated union, so callers must handle `SILENCE` separately from `VALUATION`. That schema is a target contract; this local API does not emit oracle signals. `build.ps1` tests and builds the native Rust core and its WebAssembly verifier, the Go gateway, C++ spectral library and Julia math checks, then runs SDK runtime/type checks, TypeScript checks and the React build. The native FastAPI server requires the Rust integrity library; the Wasm and native builds share digest vectors. The first build downloads the official Julia 1.13.4 Windows archive into the user-local tooling directory and verifies the published SHA-256 before extraction. Julia checks scale invariance, entropy-budget arithmetic, predictive intervals and observed sample coverage; those checks are not a cryptographic or scientific proof. C++ analyzes explicitly supplied power-of-two sensor frames; the output never claims sensor calibration or device provenance.

This is a working local end-user app backed by TimescaleDB. It is not a publicly hosted service or production financial, identity, or oracle protocol. SMTP email verification is implemented but disabled on this local instance because no mail provider is configured. It has no TLS termination, external OAuth, payment gateway, distributed validator network, automatic behavior collection, or independent security review. EVM ingestion is optional and has no chain/provider configured in the local prototype. The source specification also requires a multi-team, staged testnet/mainnet program; its global oracle and proof claims cannot be delivered by this single-computer instance. `start.ps1` intentionally binds to loopback; do not expose it directly to the internet.

## API

- `/api/health`, `/api/auth/*` (registration, sign-in, password recovery, recovery-code rotation, optional email verification/resend/change), `/api/profile`, `/api/privacy/export`
- `/api/dashboard`, `/api/creations`, `/api/creations/{id}/evidence`, `/api/creations/{id}/integrity`, `/api/creations/{id}/media`, `/api/creations/{id}/witness`, `/api/creations/{id}/support`, `/api/media/{id}`
- `/api/connections`, `/api/connections/requests`, `/api/entities`, `/api/world/timeline`, `/api/commons`, `/api/notifications`
- `/api/feed` (filters: `archetype`, `min_depth`, `min_coherence`, `domain`, `entity_kind`), `/api/actions`, `/api/beo/directory` (same profile filters), `/api/beo/{beo_id}`, `/api/beo/{beo_id}/connections` (filters: `entity_kind`, `archetype`, `domain`), `/api/beo/{beo_id}/eligibility`, `/api/beo/{beo_id}/invest`, `/api/beo/{beo_id}/investments`, `/api/love`
- `/api/akashic/status`, `/api/akashic/entries`, `/api/akashic/verify`
- `/api/beo/{beo_id}/readings` (explicit L6–L9 readings with Akashic digests; write requires ownership and CSRF token), `/api/validators*` (local validator registry, attestations, finality, incidents and disputes)
- `/api/ussd` (form webhook), `/api/ussd/simulate`
- `/api/protocol/catalog` (operation input contracts), `/api/protocol/calculate`, `/api/protocol/history` (account-authenticated research interface; also exposed through the typed TypeScript SDK)
- `/api/integrations/evm/status` (account-authenticated; disabled until operator configuration)
- `/api/audit/verify`
- OpenAPI documentation: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

See [the blueprint and protocol crosswalk](docs/PROTOCOL_IMPLEMENTATION.md) and the [formula-by-formula crosswalk](docs/FORMULA_CROSSWALK.md) for coverage, architecture, and external dependencies.

The action economy, Akashic Index database store, BEO snapshots, filtered discovery, local connection matching, blueprint funding-eligibility policy, Love Protocol 15% commons accounting, Living Security, USSD BEO creation flow and the Android client are implemented. Matching and automatic-policy outputs are local candidate suggestions; they do not contact counterparties or certify identity. See [docs/WITNESS_WORLD_ECONOMY.md](docs/WITNESS_WORLD_ECONOMY.md).
