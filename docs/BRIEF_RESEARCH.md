# TRION brief review · from vision to prototype

This review follows the source brief’s major sections in order. The brief is product direction. Its proposed measures, automatic decisions, flows of value, and security protocols are hypotheses until they have evidence, accountable governance, and a working implementation.

## 1. The witnessed world

**Brief:** creation should be seen without a pitch, credential, or gatekeeper.

**Prototype:** work records start private with a short title, story, domain, entity type, and optional place. The creator must explicitly opt in before a record enters the public commons. There is no application review or popularity ranking.

## 2. Behavioral social fabric

**Brief:** the core interaction shifts from likes and followers toward witnessing and co-creation.

**Prototype:** the main actions are save or publish work, add evidence, witness public work, browse records, and request a connection. Witness totals are separate from any BEO field, and the feed sorts by creation time. A witness is not a payment or endorsement.

## 3. BEO for everything

**Brief:** people, plants, animals, ecosystems, nations, and AI agents may have a BEO.

**Prototype:** records have an entity type and a stable SHA3-256 identifier derived from the submitted label and entity type. The identifier is a key, not identity verification. The registry accepts person, collective, plant, animal, ecosystem, AI agent, and other categories. Work records start without scores; BEO action records accumulate locally computed depth and coherence from explicit actions only. Illustrative public work is clearly marked and has zero evidence and witness counts.

**Open question:** the brief names entropy, coherence, depth, love, negative space, and archetype but does not define validated units, measurement procedures, sampling windows, uncertainty bounds, correction, or appeal. The prototype therefore does not infer these from video, location history, keystrokes, or other passive behavior.

## 4. The 15% mechanism and automatic funding

**Brief:** 15% of value circulates through a commons; rules can auto-connect, fund, and certify entities.

**Prototype:** the interface shows the proposed 85/15 example and 40/30/20/10 split, plus actual settled ledger values. Support records are unprocessed intents unless the operator-configured Paystack path verifies settlement. No wallet, money movement, escrow, payment offer, or certification exists. A local Love Protocol records the same 85/15 split in WIT accounting units (not money) and allocates the pooled creator-funding bucket to public BEOs passing the documented local gate.

**Open questions:** the brief does not define the source of value, how it is measured, custody, jurisdiction, recipient eligibility, fraud handling, or recourse. No funding decision should use the sample BEO fields. A real commons would need an independently reviewed economic and governance design before implementation.

## 5. Credentials, capital, and social status

**Brief:** behavior should replace credentials and capital as gatekeepers; contribution should set social status.

**Prototype:** BEO screens show locally computed scores and a deterministic local funding-eligibility gate over local records; these are not identity verification, reputation, or real-money decisions. Co-creator matching scores public local records (coherence, depth, archetype, Love, entropy proxies) with published components, suggests candidates only, and never contacts anyone.

## 6. Agriculture, engineering, living systems, and unexpected work

**Brief:** creators in many regions and nonhuman systems are visible in a shared map.

**Prototype:** the sample commons contains fictional examples covering food systems, repairable water technology, learning, restoration, and ocean observation. The Kano workshop record is anonymized, supervised, and collective; it does not publish a child’s profile or contact details. The ocean and restoration examples are not scientific measurements and do not imply that an ecosystem can consent to funding or representation.

## 7. The five interface actions

| Brief action | Prototype surface |
| --- | --- |
| **Create** | Private-first work form with explicit public-sharing consent |
| **Witness** | Search, domain filters, detail, and one witness record per account and creation |
| **Invest / support** | Optional support intent; it is stored but no transfer or settlement is possible |
| **Connect** | Suggestions from registered owners of public work; recipients can accept or decline in-app |
| **Grow** | Private BEO identity record, visibility, evidence, export and deletion; locally computed depth/coherence/Love/archetype with availability labels |

## 8. Social contract and protocols

**Brief:** Love Protocol, Chameleon Protocol, thermodynamic deletion, Falsifiability Registry, DAO governance, mitochondrial core, HashDNA, and Genomic Key protect the commons.

**Prototype:** these terms are not presented as implemented security guarantees. The app has accounts but no identity proof, no background observer, no DAO, no deletion physics, no certification, and no independent falsifiability registry. SHA3-256 payload digests provide consistency checks; the BEO key cannot prevent impersonation or prove provenance.

## 9. Roadmap and honest risks

The brief’s 20-year adoption and economy forecasts remain vision, not prototype claims. Its risks—witnessing becoming judgment, a commons levy feeling like a tax, BEO becoming social credit, and TRION becoming a state—shape this build: local BEO scores exist but are labelled research records and do not verify identity or worth, money does not move, work is shared intentionally, and automatic eligibility is a local accounting-unit policy only, never a public rank or real-world credential.

Before a public release, the project still needs deployment-grade account controls (including MFA, TLS and verified email delivery), moderation and abuse reporting, privacy and child-safety review, accessibility checks, independent evaluation of any metric, rules for nonhuman representation, transparent governance, and an economic/legal review for real funds. The local account system is implemented but has not had an independent security assessment.

## Research sources

- [React installation and application guidance](https://react.dev/learn/installation) — guides the React client setup. The current production bundle is built with esbuild-wasm.
- [esbuild documentation](https://esbuild.github.io/) — documents the bundler used for the React production bundle.
- [FastAPI deployment concepts](https://fastapi.tiangolo.com/deployment/concepts/) — covers HTTPS, process lifecycle, replication, and resource management that a hosted deployment still needs.
- [TimescaleDB time_bucket](https://docs.timescale.com/api/latest/hyperfunctions/time_bucket/) — reference for the time-bucketed event timeline query.
- [TimescaleDB hypertable unique-index constraints](https://docs.timescale.com/use-timescale/latest/hypertables/hypertables-and-unique-indexes/) — informed the composite primary keys that include each hypertable's time column.
- [Ethereum JSON-RPC API](https://ethereum.org/developers/docs/apis/json-rpc/) and [Ethereum Execution APIs](https://github.com/ethereum/execution-apis) — source references for `eth_chainId`, block/header retrieval, contract-log filtering, and the standardized `safe` / `finalized` block tags used by the optional raw-log indexer.
- [PostgreSQL 17 explicit locking](https://www.postgresql.org/docs/17/explicit-locking.html#ADVISORY-LOCKS) — documents application-defined advisory locks, including session-level locking, used to keep multiple API workers from indexing the same chain concurrently.
- [Docker Desktop Windows requirements](https://docs.docker.com/desktop/setup/install/windows-install/) — documents the hardware virtualization prerequisite blocking the Timescale container on this host.
- [OWASP Session Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) and [CSRF Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html) — reference for opaque server-side tokens, cookie flags, same-origin checks, and CSRF tokens.
- [NIST SP 800-63B Revision 4](https://pages.nist.gov/800-63-4/sp800-63b.html) — current password-verifier guidance, including a 15-character minimum for single-factor passwords, password blocklists, long-password support, and no composition rules. The local account flow applies those controls with a curated local denylist; it does not query a complete breached-password corpus and is not a NIST conformance assessment.
- [OWASP Password Storage Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) and [OWASP ASVS 5.0](https://asvs.owasp.org/) — current references for adaptive password hashing and broader application-security verification. The local scrypt parameters match OWASP's listed scrypt minimum; an independent ASVS review remains outstanding.
- [FastAPI SQL database tutorial](https://fastapi.tiangolo.com/tutorial/sql-databases/) — FastAPI is database-agnostic; SQLite is the local preview path.
- [ICO: data protection by design and default](https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/accountability-and-governance/guide-to-accountability-and-governance/data-protection-by-design-and-by-default/) — motivated explicit sharing and minimal local fields.
- [UNICEF: Guidance on AI and Children, version 3](https://www.unicef.org/innocenti/reports/policy-guidance-ai-children) — highlights child safety, privacy, non-discrimination, transparency, and children’s best interests; this prototype keeps its child-related sample collective and anonymized.
- [ICO: meaningful human review in AI decisions](https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/artificial-intelligence/guidance-on-ai-and-data-protection/how-do-we-ensure-individual-rights-in-our-ai-systems/) — supports keeping sample measures out of consequential funding, education, or access decisions.
