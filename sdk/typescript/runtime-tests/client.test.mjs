import assert from "node:assert/strict";
import test from "node:test";
import { createWitnessWorldClient, WitnessWorldApiError } from "../src/client.ts";
import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { instantiateTrionCore } from "../src/wasm.ts";

test("write requests send JSON, same-origin credentials, and the CSRF cookie token", async () => {
  let observed;
  const client = createWitnessWorldClient({
    csrfToken: () => "csrf-token-for-test",
    fetchImpl: async (input, init) => {
      observed = {
        url: String(input),
        method: init.method,
        credentials: init.credentials,
        headers: new Headers(init.headers),
        body: init.body,
      };
      return new Response(JSON.stringify({ id: "work-1" }), { status: 201 });
    },
  });

  const result = await client.createCreation({
    title: "Typed client integration record",
    creator: "Witness World",
    domain: "Engineering",
    summary: "A request sent through the typed API client for an SDK runtime check.",
  });

  assert.equal(result.id, "work-1");
  assert.equal(observed.url, "/api/creations");
  assert.equal(observed.method, "POST");
  assert.equal(observed.credentials, "same-origin");
  assert.equal(observed.headers.get("content-type"), "application/json");
  assert.equal(observed.headers.get("x-csrf-token"), "csrf-token-for-test");
  assert.equal(JSON.parse(observed.body).title, "Typed client integration record");
});

test("health requests expose the backend database identity", async () => {
  let observed;
  const client = createWitnessWorldClient({
    fetchImpl: async (input, init) => {
      observed = { url: String(input), method: init.method };
      return new Response(JSON.stringify({
        status: "ok",
        app: "witness-world",
        database: "sqlite_local",
        timescaledb_version: null,
        timescale_schema_version: null,
        rust_integrity_core: "ready",
        signal_processing_core: "ready",
      }), { status: 200 });
    },
  });

  const result = await client.health();
  assert.equal(observed.url, "/api/health");
  assert.equal(observed.method, "GET");
  assert.equal(result.database, "sqlite_local");
  assert.equal(result.status, "ok");
});

test("protocol catalog exposes operation input contracts without sending a CSRF token", async () => {
  let observed;
  const client = createWitnessWorldClient({
    csrfToken: () => "must-not-be-sent-on-GET",
    fetchImpl: async (input, init) => {
      observed = { url: String(input), method: init.method, headers: new Headers(init.headers) };
      return new Response(JSON.stringify({
        callable_operation_count: 53,
        operations: [{ name: "pattern_coherence_ratio", required_inputs: ["pattern_coherences", "theta_pcr"], optional_inputs: [] }],
      }), { status: 200 });
    },
  });

  const catalog = await client.formulaCatalog();
  assert.equal(catalog.callable_operation_count, 53);
  assert.equal(catalog.operations[0].name, "pattern_coherence_ratio");
  assert.equal(observed.url, "/api/protocol/catalog");
  assert.equal(observed.method, "GET");
  assert.equal(observed.headers.has("x-csrf-token"), false);
});

test("protocol formula runs use the authenticated same-origin CSRF-protected API", async () => {
  let observed;
  const client = createWitnessWorldClient({
    csrfToken: () => "protocol-csrf-token",
    fetchImpl: async (input, init) => {
      observed = { url: String(input), init };
      return new Response(JSON.stringify({
        id: "formula-run-1", formula: "pattern_coherence_ratio", result: .5,
        record_hash: "audit-hash", status: "research_candidate", notice: "Caller-supplied inputs only.",
      }), { status: 200 });
    },
  });

  const run = await client.calculateFormula("pattern_coherence_ratio", { pattern_coherences: [.9, .2], theta_pcr: .5 });
  assert.equal(run.result, .5);
  assert.equal(run.status, "research_candidate");
  assert.equal(observed.url, "/api/protocol/calculate");
  assert.equal(observed.init.credentials, "same-origin");
  assert.equal(new Headers(observed.init.headers).get("x-csrf-token"), "protocol-csrf-token");
  assert.deepEqual(JSON.parse(observed.init.body), {
    formula: "pattern_coherence_ratio", inputs: { pattern_coherences: [.9, .2], theta_pcr: .5 },
  });
});

test("native signal analysis uses the authenticated research endpoint and discloses its limits", async () => {
  let observed;
  const client = createWitnessWorldClient({
    csrfToken: () => "sensor-csrf-token",
    fetchImpl: async (input, init) => {
      observed = { url: String(input), init };
      return new Response(JSON.stringify({
        sample_count: 64,
        sample_rate_hz: 64,
        rms_amplitude: .707,
        dominant_frequency_hz: 8,
        normalized_spectral_entropy: .12,
        positive_frequency_power: 256,
        sensor_calibration_verified: false,
        status: "research_candidate",
        source: "caller_supplied_frame",
        persisted: false,
        notice: "Caller-supplied frame only; no sensor calibration was verified.",
      }), { status: 200 });
    },
  });

  const frame = { sample_rate_hz: 64, samples: Array.from({ length: 64 }, (_, index) => Math.sin(2 * Math.PI * 8 * index / 64)) };
  const result = await client.analyzeSensorFrame(frame);
  assert.equal(result.dominant_frequency_hz, 8);
  assert.equal(result.sensor_calibration_verified, false);
  assert.equal(result.persisted, false);
  assert.equal(observed.url, "/api/integrations/sensors/analyze");
  assert.equal(observed.init.credentials, "same-origin");
  assert.equal(new Headers(observed.init.headers).get("x-csrf-token"), "sensor-csrf-token");
  assert.deepEqual(JSON.parse(observed.init.body), frame);
});

test("read requests encode entity IDs and do not attach a CSRF header", async () => {
  let observed;
  const client = createWitnessWorldClient({
    csrfToken: () => "must-not-be-sent-on-GET",
    fetchImpl: async (input, init) => {
      observed = { url: String(input), method: init.method, headers: new Headers(init.headers) };
      return new Response("[]", { status: 200 });
    },
  });

  await client.evidence("work/one");
  assert.equal(observed.url, "/api/creations/work%2Fone/evidence");
  assert.equal(observed.method, "GET");
  assert.equal(observed.headers.has("x-csrf-token"), false);
});

test("record integrity is retrieved from the creation's provenance endpoint", async () => {
  let observed;
  const client = createWitnessWorldClient({
    fetchImpl: async (input, init) => {
      observed = { url: String(input), method: init.method, headers: new Headers(init.headers) };
      return new Response(JSON.stringify({
        creation_id: "work-1",
        scope: "public",
        status: "consistent",
        events: [],
        evidence: [],
        notice: "Matching digests show consistency with stored content.",
      }), { status: 200 });
    },
  });

  const result = await client.integrity("work/one");

  assert.equal(result.status, "consistent");
  assert.equal(observed.url, "/api/creations/work%2Fone/integrity");
  assert.equal(observed.method, "GET");
  assert.equal(observed.headers.has("x-csrf-token"), false);
});

test("research drafts are created privately and publication is an explicit CSRF-protected action", async () => {
  const observed = [];
  const replies = [[], { id: "claim-1", visibility: "private" }, { id: "claim-1", visibility: "public" }];
  const client = createWitnessWorldClient({
    csrfToken: () => "research-csrf-token",
    fetchImpl: async (input, init) => {
      observed.push({ url: String(input), init });
      return new Response(JSON.stringify(replies.shift()), { status: init.method === "POST" ? 201 : 200 });
    },
  });
  const query = await client.researchClaims({ q: "five-plane", status: "open", limit: 12 });
  const payload = {
    title: "The coherence threshold survives held-out testing",
    domain: "Five-plane coherence",
    claim_statement: "The stated coherence threshold separates the pre-registered held-out cases.",
    method: "Use a published data split, fixed weights and an independent replication set.",
    falsification_criteria: "Failure to meet the pre-registered held-out threshold counts against this claim.",
  };
  const draft = await client.createResearchClaim(payload);
  const published = await client.publishResearchClaim(draft.id);

  assert.deepEqual(query, []);
  assert.equal(draft.visibility, "private");
  assert.equal(published.visibility, "public");
  assert.equal(observed[0].url, "/api/research/claims?q=five-plane&status=open&limit=12");
  assert.equal(observed[1].url, "/api/research/claims");
  assert.equal(JSON.parse(observed[1].init.body).claim_statement, payload.claim_statement);
  assert.equal(observed[2].url, "/api/research/claims/claim-1/publish");
  assert.equal(observed[2].init.method, "POST");
  assert.equal(new Headers(observed[2].init.headers).get("x-csrf-token"), "research-csrf-token");
});

test("media uploads send multipart bodies without overriding the browser boundary", async () => {
  let observed;
  const client = createWitnessWorldClient({
    csrfToken: () => "media-csrf-token",
    fetchImpl: async (input, init) => {
      observed = { url: String(input), init };
      return new Response(JSON.stringify({ id: "media-123", media_type: "image", url: "/api/media/media-123" }), { status: 201 });
    },
  });
  const file = new File([new Uint8Array([1, 2, 3])], "evidence.png", { type: "image/png" });

  const result = await client.uploadMedia("work/one", file);

  assert.equal(result.id, "media-123");
  assert.equal(observed.url, "/api/creations/work%2Fone/media");
  assert.equal(observed.init.method, "POST");
  assert.equal(observed.init.credentials, "same-origin");
  assert.ok(observed.init.body instanceof FormData);
  assert.equal(observed.init.body.get("file").name, "evidence.png");
  assert.equal(new Headers(observed.init.headers).get("content-type"), null);
  assert.equal(new Headers(observed.init.headers).get("x-csrf-token"), "media-csrf-token");
});

test("API errors preserve the status and safe server detail", async () => {
  const client = createWitnessWorldClient({
    fetchImpl: async () => new Response(JSON.stringify({ detail: "Sign in first." }), { status: 401 }),
  });

  await assert.rejects(client.authStatus(), (error) => {
    assert.ok(error instanceof WitnessWorldApiError);
    assert.equal(error.status, 401);
    assert.equal(error.message, "Sign in first.");
    return true;
  });
});

test("account recovery uses same-origin JSON requests with typed responses", async () => {
  const observed = [];
  const replies = [
    { authenticated: true, password_recovered: true, user: { id: "member-1", username: "member", role: "member" } },
    { recovery_codes: ["ABCD-EF01"], count: 1 },
  ];
  const client = createWitnessWorldClient({
    csrfToken: () => "recovery-csrf",
    fetchImpl: async (input, init) => {
      observed.push({ url: String(input), init });
      return new Response(JSON.stringify(replies.shift()), { status: 200 });
    },
  });

  const recovered = await client.recoverAccount("member", "ABCD-EF01", "a new password 2030");
  const codes = await client.regenerateRecoveryCodes("current password 2020");

  assert.equal(recovered.password_recovered, true);
  assert.equal(codes.count, 1);
  assert.equal(observed[0].url, "/api/auth/recover");
  assert.equal(observed[1].url, "/api/auth/recovery-codes");
  for (const { init } of observed) {
    assert.equal(init.method, "POST");
    assert.equal(init.credentials, "same-origin");
    assert.equal(new Headers(init.headers).get("x-csrf-token"), "recovery-csrf");
  }
  assert.deepEqual(JSON.parse(observed[0].init.body), {
    username: "member",
    recovery_code: "ABCD-EF01",
    new_password: "a new password 2030",
  });
});

test("email verification, resend, and address change use protected auth endpoints", async () => {
  const observed = [];
  const replies = [
    { authenticated: false, email_verification_required: true, verification_email_sent: true, user: { id: "member-1", username: "member", role: "member" }, recovery_codes: [] },
    { verified: true, authenticated: false, message: "Verified." },
    { message: "If this address can be verified, a verification email will be sent." },
    { email: "next@example.org", email_verified: false, verification_required: true, verification_email_sent: true },
  ];
  const client = createWitnessWorldClient({
    csrfToken: () => "email-csrf",
    fetchImpl: async (input, init) => {
      observed.push({ url: String(input), init });
      return new Response(JSON.stringify(replies.shift()), { status: String(input) === "/api/auth/register" ? 201 : 200 });
    },
  });

  const registered = await client.register("member", "a secure password 2040", "member@example.org");
  const verified = await client.verifyEmail("token_abcdefghijklmnopqrstuvwxyz012345");
  const resent = await client.resendEmailVerification("member@example.org");
  const changed = await client.changeEmail("next@example.org", "current password 2040");

  assert.equal(registered.email_verification_required, true);
  assert.equal(verified.verified, true);
  assert.match(resent.message, /If this address/);
  assert.equal(changed.verification_required, true);
  assert.deepEqual(observed.map(({ url, init }) => [url, init.method]), [
    ["/api/auth/register", "POST"],
    ["/api/auth/email/verify", "POST"],
    ["/api/auth/email/resend", "POST"],
    ["/api/auth/email", "PUT"],
  ]);
  assert.deepEqual(JSON.parse(observed[3].init.body), {
    email: "next@example.org",
    current_password: "current password 2040",
  });
  for (const { init } of observed) {
    assert.equal(init.credentials, "same-origin");
    assert.equal(new Headers(init.headers).get("x-csrf-token"), "email-csrf");
  }
});

test("Rust WebAssembly matches the SHA3 complementary-strand contract", async () => {
  const wasmPath = fileURLToPath(new URL("../../../rust/trion-core/target/wasm32-unknown-unknown/release/trion_core.wasm", import.meta.url));
  const core = await instantiateTrionCore(await readFile(wasmPath));
  const payload = new TextEncoder().encode('{"a":1,"b":"x"}');
  const result = core.complementaryStrands(payload);
  const sha3 = (bytes) => createHash("sha3-256").update(bytes).digest();
  const sense = sha3(Buffer.concat([payload, Buffer.from([0x00])]));
  const rawAntisense = sha3(Buffer.concat([payload, Buffer.from([0xff])]));
  const expectedAntisense = Buffer.from(rawAntisense.map((byte, index) => byte ^ (~sense[index] & 0xff)));

  assert.equal(result.sense, sense.toString("hex"));
  assert.equal(result.antisense, expectedAntisense.toString("hex"));
  assert.equal(result.payload_hash, sha3(payload).toString("hex"));
});

test("payment SDK uses hosted checkout, payout confirmation, and verified return endpoints", async () => {
  const observed = [];
  const replies = [
    { id: "support-1", creation_id: "work-1", amount_cents: 2500, currency: "NGN", status: "pending", payment_processed: false, checkout_url: "https://checkout.paystack.com/opaque", allocation_preview: {}, message: "Continue to checkout." },
    { provider: "paystack", status: "ready", currency: "NGN", hosted_checkout: true, verified_webhooks: true, creator_split: { creator_pct: 85, commons_pct: 15 }, notice: "Configured." },
    { account_name: "Example Member", bank_code: "058", last4: "1234", currency: "NGN", confirmation_required: true },
    { provider: "paystack", status: "ready", currency: "NGN", account_last4: "1234", connected: true },
    { reference: "ww-ref-12345678", status: "settled", payment_processed: true, message: "Verified." },
  ];
  const client = createWitnessWorldClient({
    csrfToken: () => "payment-csrf",
    fetchImpl: async (input, init) => {
      observed.push({ url: String(input), init });
      return new Response(JSON.stringify(replies.shift()), { status: String(input).includes("/support") ? 201 : 200 });
    },
  });
  const support = await client.support("work-1", { amount_cents: 2500, currency: "NGN", idempotency_key: "stable-payment-key-1234" });
  const status = await client.paymentIntegrationStatus();
  const resolved = await client.resolvePayoutAccount({ settlement_bank: "058", account_number: "0000001234", currency: "NGN" });
  const connected = await client.connectPayoutAccount({ settlement_bank: "058", account_number: "0000001234", currency: "NGN", confirm_account_name: resolved.account_name });
  const returned = await client.paymentReturn("ww-ref-12345678");

  assert.equal(support.checkout_url, "https://checkout.paystack.com/opaque");
  assert.equal(status.verified_webhooks, true);
  assert.equal(resolved.confirmation_required, true);
  assert.equal(connected.account_last4, "1234");
  assert.equal(returned.payment_processed, true);
  assert.deepEqual(observed.map(({ url, init }) => [url.split("?")[0], init.method]), [
    ["/api/creations/work-1/support", "POST"],
    ["/api/integrations/payments/status", "GET"],
    ["/api/payments/accounts/resolve", "POST"],
    ["/api/payments/accounts", "POST"],
    ["/api/payments/return", "GET"],
  ]);
  for (const index of [0, 2, 3]) {
    assert.equal(new Headers(observed[index].init.headers).get("x-csrf-token"), "payment-csrf");
  }
});

test("trajectory review, validator incident and lab methods use documented routes", async () => {
  const observed = [];
  const replies = [
    { conf_genesis_locked: true, lock: { action_id: "act_1" }, reviews: [] },
    { review_id: "rev_1", lock_cleared: true, conf_genesis_locked: false, conf_genesis: 0.42 },
    [{ incident_id: "inc_1", status: "pending_dispute" }],
    { dispute_id: "dsp_1", status: "open" },
    { dispute_id: "dsp_1", incident_status: "reversed", bond_returned: true },
    { candidate_only: true, clusters: [] },
    { document_count: 1 },
    { fitness: null, status: "unavailable_insufficient_validated_inputs" },
  ];
  const client = createWitnessWorldClient({
    csrfToken: () => "lab-csrf",
    fetchImpl: async (input, init) => {
      observed.push({ url: String(input), init });
      return new Response(JSON.stringify(replies.shift()), { status: init.method === "POST" ? 201 : 200 });
    },
  });
  const state = await client.beoTrajectoryAnomaly("beo_demo");
  const cleared = await client.reviewTrajectoryAnomaly("beo_demo", { decision: "clear", note: "reviewed" });
  const incidents = await client.validatorIncidents({ limit: 5 });
  const dispute = await client.disputeValidatorIncident("inc_1", { bond: 3, reviewers: ["owner"] });
  const resolved = await client.resolveValidatorDispute("dsp_1", { outcome: "upheld", reviewers: ["reviewer"] });
  await client.entityResolutionCluster([{ address: "0xaaa1" }, { address: "0xaaa2" }]);
  await client.addAnimaDocuments("beo_demo", [{ source: "notes", text: "example text" }]);
  await client.beoFitness("beo_demo");
  assert.equal(state.conf_genesis_locked, true);
  assert.equal(cleared.lock_cleared, true);
  assert.equal(incidents[0].incident_id, "inc_1");
  assert.equal(dispute.dispute_id, "dsp_1");
  assert.equal(resolved.incident_status, "reversed");
  assert.deepEqual(observed.map(({ url, init }) => [url, init.method]), [
    ["/api/beo/beo_demo/trajectory-anomaly", "GET"],
    ["/api/beo/beo_demo/trajectory-anomaly/review", "POST"],
    ["/api/validators/incidents?limit=5", "GET"],
    ["/api/validators/incidents/inc_1/dispute", "POST"],
    ["/api/validators/disputes/dsp_1/resolve", "POST"],
    ["/api/entity-resolution/cluster", "POST"],
    ["/api/beo/beo_demo/anima/documents", "POST"],
    ["/api/beo/beo_demo/fitness", "GET"],
  ]);
  assert.equal(new Headers(observed[1].init.headers).get("x-csrf-token"), "lab-csrf");
  assert.equal(new Headers(observed[0].init.headers).get("x-csrf-token"), null);
});

test("comments and archetype methods use documented routes", async () => {
  const observed = [];
  const replies = [
    [{ id: "comment-1", body: "hello" }],
    { id: "comment-2", body: "new note" },
    { deleted: true, id: "comment-2" },
    { archetypes: [{ name: "Steward" }] },
  ];
  const client = createWitnessWorldClient({
    csrfToken: () => "comment-csrf",
    fetchImpl: async (input, init) => {
      observed.push({ url: String(input), init });
      return new Response(JSON.stringify(replies.shift()), { status: init.method === "POST" ? 201 : 200 });
    },
  });
  const listed = await client.creationComments("work_demo");
  const added = await client.addComment("work_demo", "new note");
  const removed = await client.deleteComment("work_demo", "comment-2");
  const archetypes = await client.archetypes();
  assert.equal(listed[0].id, "comment-1");
  assert.equal(added.id, "comment-2");
  assert.equal(removed.deleted, true);
  assert.equal(archetypes.archetypes[0].name, "Steward");
  assert.deepEqual(observed.map(({ url, init }) => [url, init.method]), [
    ["/api/creations/work_demo/comments", "GET"],
    ["/api/creations/work_demo/comments", "POST"],
    ["/api/creations/work_demo/comments/comment-2", "DELETE"],
    ["/api/archetypes", "GET"],
  ]);
  assert.equal(new Headers(observed[0].init.headers).get("x-csrf-token"), null);
  assert.equal(new Headers(observed[1].init.headers).get("x-csrf-token"), "comment-csrf");
  assert.deepEqual(JSON.parse(observed[1].init.body), { body: "new note" });
});

test("readings and validator methods use the documented routes", async () => {
  const observed = [];
  const replies = [
    [{ reading_id: "rdg_1", kind: "liquidity", score: 0.288, digest_verified: true }],
    { reading_id: "rdg_2", kind: "rhythm", score: null, digest_verified: true },
    { active_count: 1, continent_count: 1, hhi: 10000 },
  ];
  const client = createWitnessWorldClient({
    csrfToken: () => "reading-csrf",
    fetchImpl: async (input, init) => {
      observed.push({ url: String(input), init });
      return new Response(JSON.stringify(replies.shift()), { status: init.method === "POST" ? 201 : 200 });
    },
  });
  const listed = await client.beoReadings("beo_demo", { kind: "liquidity", limit: 10 });
  const created = await client.recordReading("beo_demo", {
    kind: "rhythm",
    inputs: { timestamp: 1700000000 },
    note: "clock",
  });
  const network = await client.validators();
  assert.equal(listed[0].reading_id, "rdg_1");
  assert.equal(created.kind, "rhythm");
  assert.equal(network.active_count, 1);
  assert.deepEqual(observed.map(({ url, init }) => [url, init.method]), [
    ["/api/beo/beo_demo/readings?kind=liquidity&limit=10", "GET"],
    ["/api/beo/beo_demo/readings", "POST"],
    ["/api/validators", "GET"],
  ]);
  assert.equal(observed[0].init.headers.get?.("x-csrf-token") ?? new Headers(observed[0].init.headers).get("x-csrf-token"), null);
  assert.equal(new Headers(observed[1].init.headers).get("x-csrf-token"), "reading-csrf");
  assert.deepEqual(JSON.parse(observed[1].init.body), {
    kind: "rhythm",
    inputs: { timestamp: 1700000000 },
    note: "clock",
  });
});
