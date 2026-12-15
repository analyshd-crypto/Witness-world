# Witness World research registry

This registry implements the blueprint's falsifiability workflow as a user controlled research record. It does not decide whether TRION is true, verify a submitted outcome, rank researchers, or issue protocol signals.

## Claim lifecycle

An authenticated author creates a private draft with a testable claim, research area, method, and explicit result that would count against it. Drafts stay private until that author calls the publish action. Published claim text is read-only while public; the author can unpublish it before making changes. Authors can mark a claim open, paused, or archived. Paused and archived claims reject new evidence submissions.

The blueprint mentions “15 ways” TRION might be wrong but does not enumerate those tests. The application does not fabricate or seed such a list. Researchers author claims and failure criteria themselves.

## Evidence lifecycle

Signed-in users can submit observation, dataset, analysis, replication, source, or other reports against an open claim. Each report declares a submitter-reported outcome: `reported_supports`, `reported_refutes`, `inconclusive`, or `not_assessed`. New reports are private by default. A report can be public only when its claim is public. Only its submitter can publish, unpublish, or withdraw it.

Every report receives a deterministic SHA3 complementary-strand content digest over its submitted fields and timestamp. The digest supports later byte-consistency checks. It does not establish authorship, source validity, scientific reproducibility, or truth. Source links are stored but never fetched by the server; only HTTP and HTTPS links without embedded credentials are accepted.

## API

| Method | Path | Access |
| --- | --- | --- |
| `GET` | `/api/research/claims` | Public claims and, when signed in, the caller's own private drafts. Supports `q`, `domain`, `status`, `limit`, and `offset`. |
| `POST` | `/api/research/claims` | Signed-in; always creates a private draft. |
| `GET` | `/api/research/claims/{id}` | Public claim or author's private claim. Includes only public reports and the caller's own private reports. |
| `PUT` | `/api/research/claims/{id}` | Author only; edits a private draft. |
| `POST` | `/api/research/claims/{id}/publish` | Author only; explicitly publishes the claim. |
| `POST` | `/api/research/claims/{id}/unpublish` | Author only; returns the claim to private visibility. |
| `PUT` | `/api/research/claims/{id}/status` | Author only; sets `open`, `paused`, or `archived`. |
| `DELETE` | `/api/research/claims/{id}` | Author only; private claims only. Claims with reports from other contributors must be archived instead. |
| `POST` | `/api/research/claims/{id}/evidence` | Signed-in; private by default. Explicit public submissions require a public claim. |
| `POST` | `/api/research/evidence/{id}/publish` | Report submitter only; claim must be public. |
| `POST` | `/api/research/evidence/{id}/unpublish` | Report submitter only. |
| `DELETE` | `/api/research/evidence/{id}` | Report submitter only. |

Every write uses the app's authenticated session, same-origin validation and CSRF token. IDs are opaque random values and all database queries use bound parameters. The database restricts visibility, status, evidence type and outcome values with check constraints. Both database schemas cascade claims and reports when an account is erased; account export includes the caller's claims and submitted reports.

## Honest boundaries

The registry is suitable for a local research pilot. Public server deployment still needs HTTPS, service operations, backup retention, abuse moderation, independent scientific review, and an explicit data governance process. A public report is a public user statement, not an endorsement by Witness World.
