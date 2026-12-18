# Witness World action economy implementation

This document describes the locally executable part of the Witness World
action economy, the "The World TRION Witnesses Into Existence" requirements,
and the bounds of what is implemented.

The original protocol PDF could not be read directly by this model; the
extracted protocol text in `tmp/pdfs/TRION_PROTOCOL_Complete.clean.txt` was
used as the reference, together with the two source documents
(`Action economy 2.md` and `# THE WORLD TRION WITNESSES INTO EXISTENCE.md`).

## Implemented layers

| Layer | Files | Purpose |
| --- | --- | --- |
| Action economy engine | `backend/action_economy.py` | Nine behavioural features (frequency, diversity, persistence, reciprocity, novelty, consistency, context richness, evidence quality, negative space), information gain / entropy cost, depth, love score, negative space, archetype, BRT phase, signal type, and moat inputs. |
| Witness feed | `action_economy.list_feed` plus `GET /api/feed` | Public witnessed actions with bounded limits and filters for action type, archetype, profile depth, profile coherence, linked-work domain and entity kind. Items include linked-creation witness counts, BEO investor counts/units and a local funding-candidate marker. |
| BEO registry and snapshots | `backend/beo.py`, `backend/action_economy.py` | BEO identifiers for pan-species entity kinds (Person, Collective, Ecosystem, Machine, Nation, Institution, AI Agent, Plant, Animal), entity/profile records, snapshot history, ledger counts, public directory, directory filters, per-entity funding eligibility, and a Grow view (entropy, negative space, BRT phase, signal type, genomic signature, provenance digest, reflexivity availability, funded units and latest features). |
| Autonomous matching and policy | `action_economy.funding_eligibility`, `connection_matches`, `automatic_policy`; `GET /api/beo/{beo_id}/connections`, `GET /api/beo/{beo_id}/eligibility` | Evaluates the blueprint gate (depth > local threshold, coherence > .75, Love > .50, negative space < .20, mapped archetype, public entity), suggests public co-creators/buyers/partners/investors using coherence similarity, depth balance, archetype alignment, Love, activity balance and an entropy-profile complement proxy, with optional entity-kind/archetype/domain capability filters. Returns auto-connect/auto-certify/auto-fund proposals without executing contact, certification or payment. |
| Akashic Index database store | `backend/akashic_store.py`, `backend/akashic.py`, tables `akashic_entries`, `akashic_checkpoints` | SHA3 canonical JSON, complementary strands, Merkle checkpoints, chain verification, append-only enforcement via triggers. Endpoints: `GET /api/akashic/status`, `GET /api/akashic/entries`, `GET /api/akashic/verify`. |
| Love Protocol (15% commons) | `backend/love_protocol.py`, `backend/commons.py` | 85/15 gross split (creator 85%, commons 15%), commons categories 40/30/20/10, append-only `love_ledger`, `love_allocations`, and local allocation of the creator-funding bucket to public BEOs that pass the same blueprint gate as matching, weighted by depth × coherence × Love (so Love = 0 receives nothing and higher Love receives proportionally more). The default depth threshold is 10 local depth units; the source specifies no number. Endpoints: `GET /api/love`, `POST /api/beo/{beo_id}/invest`, `GET /api/beo/{beo_id}/investments`. |
| Living Security | `backend/living_security.py`, tables `genomic_keys`, `security_assessments` | Genomic key evolution (L4 digest chain), immune memory, decoy fingerprints, HashDNA fork detection via Akashic chain verification, CRISPR signatures, security assessments, and key rotation. Endpoints: public `GET /api/security/{beo_id}`; `POST /api/security/{beo_id}/rotate` requires an authenticated session and CSRF token. |
| USSD | `backend/ussd.py`, tables `ussd_sessions`, `ussd_accounts`, `ussd_receipts` | Africa's Talking-style state machine for BEO creation, action reporting, BEO checks and the Commons summary. Provider-compatible webhook endpoint `POST /api/ussd` (form fields `phone`, `text`, optional `session_id`) and simulator endpoint `POST /api/ussd/simulate`. |
| Actions API | `POST /api/actions`, `GET /api/feed`, `GET /api/beo/{beo_id}`, `GET /api/beo/directory`, `GET /api/beo/{beo_id}/connections`, `GET /api/beo/{beo_id}/eligibility`, `GET /api/beo/{beo_id}/behavioral-hashes` | Create a witnessed action for your BEO (web CREATE form, SDK or API), list/filter the feed, inspect a BEO profile/Grow view, the public BEO directory, local connection candidates, the automatic-policy evaluation, and reverified L0.1 Behavioral Hashes. |
| L0.4 / L2.7 pipeline | `backend/action_economy.py` (`_trajectory_anomaly`, `_information_conservation_for_action`, `review_trajectory_lock`), `GET/POST /api/beo/{beo_id}/trajectory-anomaly*` | Each action records a local conservation balance and a trajectory anomaly research candidate over the BEO's own prior action vectors. A candidate sets a local `conf_genesis` review lock; the BEO owner can append a `clear` or `maintain` review. Clearing releases growth without changing stored actions. It never invalidates a signal or finds misconduct. |
| L0.2 address clustering | `backend/entity_resolution.py`, `POST /api/entity-resolution/cluster` | Candidate clusters from caller-supplied address evidence using protocol thresholds. No chain indexer runs; `identity_verified` is always false. |
| L0.6 fitness inputs | `backend/fitness.py`, `GET/POST /api/beo/{beo_id}/fitness*` | Fitness stays unavailable until enough local evidence exists. Predictive outcomes are caller-supplied and unverified; efficiency and Love come from the local action ledger. |
| L3 ANIMA local | `backend/anima.py`, `GET/POST /api/beo/{beo_id}/anima*` | Caller-supplied documents stored as digests and token statistics; deterministic lexicon/token analysis and local source-credibility events. No crawler, trained model, or validated 90-day accuracy; ANIMA score stays unavailable. |
| L6–L9 readings | `backend/readings.py`, `backend/calibration.py`, Akashic entries of kind `reading.<kind>`, `GET/POST /api/beo/{beo_id}/readings`, `GET /api/readings/sources` | Persist explicit caller-supplied readings for biological capital, natural liquidity, energy participation, sovereign assessment, cross-species liquidity and biological time. Each entry is digest-bound and labelled `caller_supplied_unverified`; optional caller-supplied reference pairs add a local calibration check. External sources are listed as `not_configured`; the profile returns the latest reading per kind. |
| L4 validator API | `backend/validators.py`, `backend/bft.py`, `GET /api/validators`, `POST /api/validators`, `POST /api/validators/attest`, `GET /api/validators/finality/{root}`, `POST /api/validators/consensus`, incident and dispute routes | Local validator registry (verified with 101+ local records), Ed25519 attestations over a recorded Akashic checkpoint root, HHI and geographic status, slashing incidents, 72-hour disputes, and one in-process diversity-weighted arithmetic round. Local admin reviewers use `TRION_LOCAL_ADMIN_USERNAMES` or `scripts/local_admin.py`. Contracts in `contracts/` are undeployed/uncompiled sketches. This is not a distributed validator network. |
| Comments and media previews | `backend/main.py`, table `creation_comments`, `GET/POST /api/creations/{id}/comments`, `DELETE /api/creations/{id}/comments/{comment_id}` | User-supplied comments on public work records plus photo/video previews on work cards. Comments create world events, audit entries and author notifications; they do not alter witnesses or BEO scores. |
| L2.2 archetype gallery | `backend/main.py` (`GET /api/archetypes`), `frontend/src/witnessWorldViews.jsx` (`ArchetypesView`), `frontend/public/archetypes/` | Returns the eight local prototype vectors and descriptions and displays them with illustrative photos (Picsum/Unsplash, labelled as non-measurement). |
| Demo community seed | `scripts/seed_demo_community.py` | Local fictional demo data: 105 accounts, public profiles, actions, 130 work records with photos/videos, evidence, witnesses and comments, created through the real API routes. Refuses to run twice. |
| Android app | `android/` | Jetpack Compose read-only client with witness feed (including investor counts and funding-candidate markers), BEO directory and BEO Grow/profile screens. It has no account sign-in or write flows. |

## Data model additions (schema version 7)

New tables on both SQLite and TimescaleDB:

- `creation_comments` (version 7)
- `akashic_entries`, `akashic_checkpoints`
- `beo_snapshots`
- `genomic_keys`
- `security_assessments`
- `beo_actions`
- `beo_profiles`
- `beo_investments`
- `love_ledger`
- `love_allocations`
- `moat_snapshots`
- `ussd_sessions`, `ussd_accounts`, `ussd_receipts`, `ussd_callback_nonces`
- validator tables already present in the metadata

Append-only tables are protected by database triggers (SQLite triggers and
PostgreSQL trigger functions on TimescaleDB).

## Integration points

- `POST /api/creations` seeds a BEO genomic key and a silent BEO snapshot for the creation's BEO.
- `POST /api/creations/{id}/witness` records a `witness` action for the creation's BEO.
- Adding creation evidence appends an `evidence.recorded` Akashic entry.
- USSD BEO creation creates an entity, a BEO profile row, a USSD account with a phone digest and short code, and an `identity.created_ussd` Akashic entry.

## Honest limits

- All values are locally computed records from auditable inputs.
- The USSD flow is a local simulator; a live short code requires a telecom operator, public HTTPS callback and provider credentials.
- The Love Protocol allocations are accounting records; no bank transfer, token sale, smart contract or investment contract exists.
- Auto-connect, auto-certify and auto-fund are local policy proposals. No outbound contact, `TRION_VERIFIED_CREATOR` claim, identity verification, payment or value transfer is executed.
- Matching uses only public local BEO records; it does not prove compatibility, trustworthiness or counterparty identity.
- Living Security is a behavioural integrity system, not post-quantum cryptography, a hardware enclave, or proof of erasure from backups.
- Scores, coherence, moat and signals are research candidates, not identity verification, credit scores, or real-world truth.
- L6–L9 readings accept only explicit account inputs. No ecological sensor, order book, sovereign registry or species survey is connected, and no reading changes funding, matching or eligibility decisions.
- Validator attestations prove only that a local registered key signed a recorded checkpoint root. HHI is stake-only when coordination correlations are not measured. Slashing incidents and disputes are local records and do not move funds.
- The trajectory anomaly lock is a local review flag. Its baseline is the BEO's own action history and its expected vector is a local archetype prototype, not a validated historical model.
