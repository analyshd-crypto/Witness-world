/** Typed browser client for the local Witness World FastAPI service. */

export type EntityKind = "Person" | "Collective" | "Plant" | "Animal" | "Ecosystem" | "Nation" | "AI Agent" | "Object" | "Place" | "Other";
export type Visibility = "private" | "public" | "unlisted";
export type ProfileVisibility = "private" | "unlisted" | "public";
export type DatabaseKind = "sqlite_local" | "timescaledb";

export interface HealthStatus {
  status: "ok";
  app: "witness-world";
  database: DatabaseKind;
  timescaledb_version: string | null;
  timescale_schema_version: number | null;
  rust_integrity_core: "ready" | "unavailable_python_fallback";
  signal_processing_core: "ready" | "unavailable_sensor_only";
  payment_processing: "ready" | "not_configured" | "misconfigured";
}

export interface ApiErrorBody {
  detail?: string | readonly unknown[];
  message?: string;
}

export class WitnessWorldApiError extends Error {
  readonly status: number;
  readonly body: unknown;

  constructor(message: string, status: number, body: unknown) {
    super(message);
    this.name = "WitnessWorldApiError";
    this.status = status;
    this.body = body;
  }
}

export interface UserSummary {
  id: string;
  username: string;
  role: string;
  profile_id?: string;
  email?: string | null;
  email_verified?: boolean;
}

export interface AuthResult {
  authenticated: boolean;
  user: UserSummary;
  email_verification_required?: boolean;
  verification_email_sent?: boolean | null;
  recovery_codes?: readonly string[];
}

export interface EmailVerificationResult {
  verified: true;
  authenticated: false;
  message: string;
}

export interface EmailVerificationResendResult {
  message: string;
}

export interface EmailChangeResult {
  email: string;
  email_verified: boolean;
  verification_required: boolean;
  verification_email_sent?: boolean;
}

export interface RecoveryResult {
  authenticated: true;
  password_recovered: true;
  user: UserSummary;
}

export interface RecoveryCodesResult {
  recovery_codes: readonly string[];
  count: number;
}

export interface AuthStatus {
  authenticated: boolean;
  user: UserSummary | null;
  registration_available: boolean;
  email_verification_required: boolean;
  account_count: number;
  session_hours: number;
  database: DatabaseKind;
  local_only: boolean;
}

export interface Profile {
  id: string;
  beo_id: string;
  display_name: string;
  entity_kind: EntityKind;
  location: string;
  visibility: ProfileVisibility;
  created_at?: string;
  username?: string;
  creations?: number;
  witnesses_given?: number;
  witnesses_received?: number;
  evidence_records?: number;
  scores?: null;
}

export interface Creation {
  id: string;
  entity_id?: string;
  beo_id: string;
  title: string;
  creator: string;
  location: string;
  domain: string;
  entity_kind: EntityKind;
  summary: string;
  archetype: string;
  depth: number | null;
  coherence: number | null;
  evidence_count: number;
  witnesses: number;
  witnessed_cents: number;
  accent: string;
  glyph: string;
  created_at: string;
  tags: readonly string[];
  is_sample: boolean;
  visibility: Visibility;
  is_owner?: boolean;
  payout_ready?: boolean;
  event_hash?: string;
  record_status?: "public_by_explicit_consent" | "private_by_creator_choice";
}

export interface Evidence {
  id: string;
  creation_id?: string;
  evidence_type: "observation" | "field_note" | "measurement" | "design" | "learning" | "source";
  title: string;
  detail: string;
  source_uri: string | null;
  visibility: Visibility;
  provenance_hash: string;
  event_hash?: string;
  created_at?: string;
}

export interface EvidenceCreated {
  id: string;
  provenance_hash: string;
  event_hash: string;
  visibility: Visibility;
}

export interface CreationIntegrityEvent {
  event_type: string;
  occurred_at: string;
  digest: string;
  protocol_version: string;
  matches: boolean;
}

export interface CreationIntegrityEvidence {
  title: string;
  visibility: Visibility;
  created_at: string;
  digest: string;
  matches: boolean;
}

export interface CreationIntegrity {
  creation_id: string;
  scope: "owner" | "public" | "illustrative_example";
  status: "consistent" | "mismatch" | "partial" | "no_history" | "illustrative_example";
  events: readonly CreationIntegrityEvent[];
  evidence: readonly CreationIntegrityEvidence[];
  truncated?: boolean;
  notice: string;
}

export interface CreationMedia {
  id: string;
  name: string;
  media_type: "image" | "video";
  mime_type: "image/jpeg" | "image/png" | "image/webp" | "video/mp4" | "video/webm";
  byte_size: number;
  sha256: string;
  created_at: string;
  url: string;
  event_hash?: string;
  record_status?: "stored_unverified_media";
}

export interface Entity {
  id: string;
  entity_id: string;
  beo_id: string;
  title: string;
  creator: string;
  display_name?: string;
  entity_kind: EntityKind;
  location: string;
  domain: string;
  summary: string;
  depth: number | null;
  coherence: number | null;
  evidence_count: number;
  witnesses: number;
  witnessed_cents: number;
  tags: readonly string[];
  created_at: string;
  visibility: Visibility;
  is_sample: boolean;
  is_owner: boolean;
  record_type: "creation" | "profile";
}

export interface ConnectionCandidate {
  id: string;
  entity_id: string;
  name: string;
  role: string;
  location: string;
  domain: string;
  creation_title: string;
  why: string;
  initials: string;
  color: "peach" | "lilac" | "mint" | "gold" | "blue";
  shared_topics: readonly string[];
  resonance: { formula: "L0.3"; communicates: boolean };
  requested: boolean;
}

export interface ConnectionRequest {
  id: number;
  created_at: string;
  status: "pending" | "accepted" | "declined";
  partner_id: string;
  entity_name: string;
  entity_kind: EntityKind;
  requester: string;
}

export interface Notification {
  id: string;
  event_type: string;
  actor_id: string | null;
  creation_id: string | null;
  payload: Readonly<Record<string, unknown>>;
  is_read: boolean;
  created_at: string;
  actionable: boolean;
}

export interface AccountDataExport {
  account: { username: string; created_at: string };
  world_events: readonly { event_hash: string; payload_json: string; payload: Readonly<Record<string, unknown>> }[];
  research_claims?: readonly ResearchClaim[];
  research_evidence?: readonly ResearchEvidence[];
  [key: string]: unknown;
}

export type ResearchClaimStatus = "open" | "paused" | "archived";
export type ResearchEvidenceType = "observation" | "dataset" | "analysis" | "replication" | "source" | "other";
export type ReportedOutcome = "reported_supports" | "reported_refutes" | "inconclusive" | "not_assessed";

export interface ResearchClaim {
  id: string;
  title: string;
  domain: string;
  claim_statement: string;
  method: string;
  falsification_criteria: string;
  author_name: string;
  visibility: "private" | "public";
  status: ResearchClaimStatus;
  created_at: string;
  updated_at: string;
  published_at: string | null;
  evidence_count: number;
  is_owner: boolean;
}

export interface ResearchEvidence {
  id: string;
  evidence_type: ResearchEvidenceType;
  reported_outcome: ReportedOutcome;
  title: string;
  detail: string;
  source_uri: string | null;
  visibility: "private" | "public";
  provenance_hash: string;
  created_at: string;
  can_withdraw: boolean;
}

export interface ResearchClaimInput {
  title: string;
  domain: string;
  claim_statement: string;
  method: string;
  falsification_criteria: string;
}

export interface ResearchEvidenceInput {
  evidence_type?: ResearchEvidenceType;
  reported_outcome: ReportedOutcome;
  title: string;
  detail: string;
  source_uri?: string | null;
  visibility?: "private" | "public";
}

export interface Dashboard {
  profile: (Profile & { creations: number; witnesses_given: number; witnesses_received: number }) | null;
  commons: {
    creator_funding_pct: number;
    infrastructure_pct: number;
    negative_space_pct: number;
    falsifiability_pct: number;
    settled_gross_cents: number;
    settled_commons_cents: number;
    creator_funding_cents: number;
    infrastructure_cents: number;
    negative_space_cents: number;
    falsifiability_cents: number;
    payment_provider: string;
    payment_currency: string | null;
  };
  network: {
    records: number;
    witnesses: number;
    settled_support_cents: number;
    world_events: number;
    sample_records: number;
  };
  notice: string;
}

export interface Timeline {
  database: DatabaseKind;
  days: number;
  buckets: readonly { date: string; event_type: string; count: number }[];
}

export interface CommonsStatus {
  policy_version: string;
  proposed_creator_share_pct: 85;
  proposed_commons_share_pct: 15;
  commons_allocation_pct: { creator_funding: 40; infrastructure: 30; negative_space: 20; falsifiability: 10 };
  settled: Readonly<Record<string, number>>;
  pending_intents: { count: number; amount_cents: number };
  currency: string | null;
  payment_processing: "ready" | "not_configured" | "misconfigured";
  notice: string;
}

export interface SupportCheckoutResult {
  id: string;
  creation_id: string;
  amount_cents: number;
  currency: string;
  status: string;
  payment_processed: boolean;
  checkout_url?: string | null;
  allocation_preview: Readonly<Record<string, number | string | boolean>>;
  message: string;
}

export interface PaymentReturnResult {
  reference: string;
  status: "settled" | "pending" | "failed";
  payment_processed: boolean;
  message: string;
}

export interface PayoutAccountResolution {
  account_name: string;
  bank_code: string;
  last4: string;
  currency: string;
  confirmation_required: true;
}

export interface PayoutAccountResult {
  provider: "paystack";
  status: "ready";
  currency: string;
  account_last4: string;
  connected: true;
}

export interface PayoutAccountStatus {
  payment_processing: "ready" | "not_configured" | "misconfigured";
  connected: boolean;
  currency: string | null;
  account_last4: string | null;
}

export interface FormulaOperationContract {
  name: string;
  required_inputs: readonly string[];
  optional_inputs: readonly string[];
}

export interface FormulaCatalog {
  specification: string;
  formula_count_claimed_by_source: number;
  callable_operation_count: number;
  formula_count_note: string;
  operations: readonly FormulaOperationContract[];
  calculators: readonly string[];
  signal_types: readonly string[];
  weight_profiles: readonly string[];
  asset_profiles: readonly string[];
  layers: readonly Readonly<Record<string, unknown>>[];
  proofs_claimed_by_source: number;
  proofs_independently_verified: number;
  deployment_state: string;
}

export interface FormulaRun<T = unknown> {
  id: string;
  formula: string;
  result: T;
  record_hash: string;
  status: "research_candidate";
  notice: string;
}

export interface FormulaHistoryItem<T = unknown> {
  id: string;
  formula: string;
  inputs: Readonly<Record<string, unknown>>;
  result: T;
  created_at: string;
  record_hash: string;
}

export interface SensorFrameInput {
  sample_rate_hz: number;
  samples: readonly number[];
}

export interface SpectralAnalysis {
  sample_count: number;
  sample_rate_hz: number;
  rms_amplitude: number;
  dominant_frequency_hz: number;
  normalized_spectral_entropy: number;
  positive_frequency_power: number;
  sensor_calibration_verified: false;
  status: "research_candidate";
  source: "caller_supplied_frame";
  persisted: false;
  notice: string;
}

export interface CreationInput {
  title: string;
  creator: string;
  location?: string;
  domain: string;
  entity_kind?: EntityKind;
  summary: string;
  tags?: readonly string[];
  public?: boolean;
}

export interface EvidenceInput {
  evidence_type?: Evidence["evidence_type"];
  title: string;
  detail: string;
  source_uri?: string | null;
  visibility?: Visibility;
}

export interface SupportIntentInput {
  amount_cents: number;
  currency?: string;
  idempotency_key: string;
}

export interface WitnessWorldClientOptions {
  /** Omit for same-origin browser use. */
  baseUrl?: string;
  fetchImpl?: typeof fetch;
  csrfToken?: () => string | undefined;
}

function browserCsrfToken(): string | undefined {
  if (typeof document === "undefined") return undefined;
  const cookie = document.cookie.split(";").map((part) => part.trim()).find((part) => part.startsWith("trion_csrf="));
  if (!cookie) return undefined;
  try {
    return decodeURIComponent(cookie.slice("trion_csrf=".length));
  } catch {
    return undefined;
  }
}

function responseMessage(body: unknown): string | undefined {
  if (!body || typeof body !== "object") return undefined;
  const record = body as ApiErrorBody;
  if (typeof record.detail === "string") return record.detail;
  if (Array.isArray(record.detail)) {
    const parts = record.detail.map((entry) => {
      if (!entry || typeof entry !== "object") return undefined;
      const item = entry as { loc?: readonly unknown[]; msg?: unknown };
      const where = Array.isArray(item.loc) ? item.loc.filter((part) => part !== "body").join(".") : "";
      const msg = typeof item.msg === "string" ? item.msg : undefined;
      return where && msg ? `${where}: ${msg}` : msg;
    }).filter(Boolean);
    if (parts.length) return parts.join("; ");
  }
  if (typeof record.message === "string") return record.message;
  return undefined;
}

export function createWitnessWorldClient(options: WitnessWorldClientOptions = {}) {
  const fetchImpl = options.fetchImpl ?? globalThis.fetch.bind(globalThis);
  const csrfToken = options.csrfToken ?? browserCsrfToken;

  async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const method = (init.method ?? "GET").toUpperCase();
    const headers = new Headers(init.headers);
    headers.set("Accept", "application/json");
    if (init.body != null && typeof init.body === "string" && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
      const token = csrfToken();
      if (token && !headers.has("X-CSRF-Token")) headers.set("X-CSRF-Token", token);
    }

    const url = options.baseUrl ? new URL(path, options.baseUrl).toString() : path;
    const response = await fetchImpl(url, {
      ...init,
      method,
      headers,
      credentials: init.credentials ?? "same-origin",
    });
    const raw = await response.text();
    let body: unknown = {};
    if (raw) {
      try {
        body = JSON.parse(raw) as unknown;
      } catch {
        body = { message: raw };
      }
    }
    if (!response.ok) {
      if (response.status === 401 && !path.startsWith("/api/auth/") && typeof dispatchEvent === "function") {
        dispatchEvent(new Event("trion-unauthorized"));
      }
      throw new WitnessWorldApiError(responseMessage(body) ?? "The request could not be completed.", response.status, body);
    }
    return body as T;
  }

  const json = <T>(path: string, payload: unknown, method = "POST") =>
    request<T>(path, { method, body: JSON.stringify(payload) });

  return {
    request,
    health: () => request<HealthStatus>("/api/health"),
    authStatus: () => request<AuthStatus>("/api/auth/status"),
    register: (username: string, password: string, email?: string) => json<AuthResult>("/api/auth/register", { username, password, ...(email ? { email } : {}) }),
    verifyEmail: (token: string) => json<EmailVerificationResult>("/api/auth/email/verify", { token }),
    resendEmailVerification: (email: string) => json<EmailVerificationResendResult>("/api/auth/email/resend", { email }),
    changeEmail: (email: string, current_password: string) => json<EmailChangeResult>("/api/auth/email", { email, current_password }, "PUT"),
    login: (username: string, password: string) => json<AuthResult>("/api/auth/login", { username, password }),
    recoverAccount: (username: string, recovery_code: string, new_password: string) => json<RecoveryResult>("/api/auth/recover", { username, recovery_code, new_password }),
    regenerateRecoveryCodes: (current_password: string) => json<RecoveryCodesResult>("/api/auth/recovery-codes", { current_password }),
    logout: () => json<{ authenticated: false }>("/api/auth/logout", {}),
    changePassword: (current_password: string, new_password: string) => json<{ authenticated: true; password_changed: true }>("/api/auth/password", { current_password, new_password }),
    deleteAccount: (current_password: string) => json<{ deleted: true; message: string }>("/api/auth/account", { current_password }, "DELETE"),
    dashboard: () => request<Dashboard>("/api/dashboard"),
    formulaCatalog: () => request<FormulaCatalog>("/api/protocol/catalog"),
    calculateFormula: <T = unknown>(formula: string, inputs: Readonly<Record<string, unknown>>) =>
      json<FormulaRun<T>>("/api/protocol/calculate", { formula, inputs }),
    formulaHistory: () => request<FormulaHistoryItem[]>("/api/protocol/history"),
    analyzeSensorFrame: (payload: SensorFrameInput) =>
      json<SpectralAnalysis>("/api/integrations/sensors/analyze", payload),
    creations: (filters: { domain?: string; q?: string } = {}) => {
      const query = new URLSearchParams();
      if (filters.domain) query.set("domain", filters.domain);
      if (filters.q) query.set("q", filters.q);
      const suffix = query.size ? `?${query.toString()}` : "";
      return request<Creation[]>(`/api/creations${suffix}`);
    },
    createCreation: (payload: CreationInput) => json<Creation>("/api/creations", payload),
    evidence: (creationId: string) => request<Evidence[]>(`/api/creations/${encodeURIComponent(creationId)}/evidence`),
    integrity: (creationId: string) => request<CreationIntegrity>(`/api/creations/${encodeURIComponent(creationId)}/integrity`),
    addEvidence: (creationId: string, payload: EvidenceInput) => json<EvidenceCreated>(`/api/creations/${encodeURIComponent(creationId)}/evidence`, payload),
    researchClaims: (filters: { q?: string; domain?: string; status?: ResearchClaimStatus; limit?: number; offset?: number } = {}) => {
      const query = new URLSearchParams();
      for (const [key, value] of Object.entries(filters)) if (value !== undefined && value !== "") query.set(key, String(value));
      return request<ResearchClaim[]>(`/api/research/claims${query.size ? `?${query.toString()}` : ""}`);
    },
    researchClaim: (claimId: string) => request<{ claim: ResearchClaim; evidence: ResearchEvidence[] }>(`/api/research/claims/${encodeURIComponent(claimId)}`),
    createResearchClaim: (payload: ResearchClaimInput) => json<ResearchClaim>("/api/research/claims", payload),
    updateResearchClaim: (claimId: string, payload: ResearchClaimInput) => json<ResearchClaim>(`/api/research/claims/${encodeURIComponent(claimId)}`, payload, "PUT"),
    publishResearchClaim: (claimId: string) => json<ResearchClaim>(`/api/research/claims/${encodeURIComponent(claimId)}/publish`, {}),
    unpublishResearchClaim: (claimId: string) => json<ResearchClaim>(`/api/research/claims/${encodeURIComponent(claimId)}/unpublish`, {}),
    updateResearchClaimStatus: (claimId: string, status: ResearchClaimStatus) => json<ResearchClaim>(`/api/research/claims/${encodeURIComponent(claimId)}/status`, { status }, "PUT"),
    deleteResearchClaim: (claimId: string) => request<{ deleted: true; id: string }>(`/api/research/claims/${encodeURIComponent(claimId)}`, { method: "DELETE" }),
    addResearchEvidence: (claimId: string, payload: ResearchEvidenceInput) => json<ResearchEvidence>(`/api/research/claims/${encodeURIComponent(claimId)}/evidence`, payload),
    publishResearchEvidence: (evidenceId: string) => json<ResearchEvidence>(`/api/research/evidence/${encodeURIComponent(evidenceId)}/publish`, {}),
    unpublishResearchEvidence: (evidenceId: string) => json<ResearchEvidence>(`/api/research/evidence/${encodeURIComponent(evidenceId)}/unpublish`, {}),
    deleteResearchEvidence: (evidenceId: string) => request<{ deleted: true; id: string }>(`/api/research/evidence/${encodeURIComponent(evidenceId)}`, { method: "DELETE" }),
    media: (creationId: string) => request<CreationMedia[]>(`/api/creations/${encodeURIComponent(creationId)}/media`),
    uploadMedia: (creationId: string, file: File) => {
      const form = new FormData();
      form.append("file", file, file.name);
      return request<CreationMedia>(`/api/creations/${encodeURIComponent(creationId)}/media`, { method: "POST", body: form });
    },
    deleteMedia: (mediaId: string) => request<{ deleted: true; id: string }>(`/api/media/${encodeURIComponent(mediaId)}`, { method: "DELETE" }),
    creationComments: (creationId: string) => request<unknown[]>(`/api/creations/${encodeURIComponent(creationId)}/comments`),
    addComment: (creationId: string, body: string) => json<unknown>(`/api/creations/${encodeURIComponent(creationId)}/comments`, { body }),
    deleteComment: (creationId: string, commentId: string) => request<{ deleted: true; id: string }>(`/api/creations/${encodeURIComponent(creationId)}/comments/${encodeURIComponent(commentId)}`, { method: "DELETE" }),
    archetypes: () => request<unknown>("/api/archetypes"),
    witness: (creationId: string, note = "") => json<{ creation?: Creation; witnessed: true; already_recorded: boolean; event_hash?: string; message: string }>(`/api/creations/${encodeURIComponent(creationId)}/witness`, { note }),
    support: (creationId: string, payload: SupportIntentInput) => json<SupportCheckoutResult>(`/api/creations/${encodeURIComponent(creationId)}/support`, payload),
    paymentIntegrationStatus: () => request<{ provider: "paystack"; status: "ready" | "not_configured" | "misconfigured"; currency: string | null; hosted_checkout: boolean; verified_webhooks: boolean; creator_split: { creator_pct: number; commons_pct: number }; notice: string }>("/api/integrations/payments/status"),
    paymentBanks: (currency: string) => request<{ name: string; code: string }[]>(`/api/payments/banks?currency=${encodeURIComponent(currency)}`),
    payoutAccount: () => request<PayoutAccountStatus>("/api/payments/accounts/me"),
    resolvePayoutAccount: (payload: { settlement_bank: string; account_number: string; currency: string }) => json<PayoutAccountResolution>("/api/payments/accounts/resolve", payload),
    connectPayoutAccount: (payload: { settlement_bank: string; account_number: string; currency: string; confirm_account_name: string }) => json<PayoutAccountResult>("/api/payments/accounts", payload),
    paymentReturn: (reference: string) => request<PaymentReturnResult>(`/api/payments/return?reference=${encodeURIComponent(reference)}`),
    entities: () => request<Entity[]>("/api/entities"),
    connections: () => request<ConnectionCandidate[]>("/api/connections"),
    requestConnection: (partnerId: string) => json<{ id: number; partner_id: string; requested: true; status: string; already_recorded?: boolean; message: string }>("/api/connections", { partner_id: partnerId }),
    receivedConnectionRequests: () => request<ConnectionRequest[]>("/api/connections/requests"),
    respondToConnection: (requestId: number, decision: "accepted" | "declined") => json<{ id: number; status: "accepted" | "declined"; responded_at: string }>(`/api/connections/requests/${requestId}/respond`, { decision }),
    profile: () => request<Profile>("/api/profile"),
    updateProfile: (payload: { display_name: string; location: string; visibility: ProfileVisibility }) => json<Profile>("/api/profile", payload, "PUT"),
    timeline: (days = 30) => request<Timeline>(`/api/world/timeline?days=${encodeURIComponent(String(days))}`),
    commons: () => request<CommonsStatus>("/api/commons"),
    notifications: () => request<Notification[]>("/api/notifications"),
    markNotificationRead: (notificationId: number | string) => json<{ read: true }>(`/api/notifications/${encodeURIComponent(String(notificationId))}/read`, {}),
    feed: (filters: {
      limit?: number;
      action_type?: string;
      archetype?: string;
      min_depth?: number;
      min_coherence?: number;
      domain?: string;
      entity_kind?: string;
    } = {}) => {
      const query = new URLSearchParams();
      if (filters.limit) query.set("limit", String(filters.limit));
      if (filters.action_type) query.set("action_type", filters.action_type);
      if (filters.archetype) query.set("archetype", filters.archetype);
      if (filters.min_depth !== undefined) query.set("min_depth", String(filters.min_depth));
      if (filters.min_coherence !== undefined) query.set("min_coherence", String(filters.min_coherence));
      if (filters.domain) query.set("domain", filters.domain);
      if (filters.entity_kind) query.set("entity_kind", filters.entity_kind);
      const suffix = query.size ? `?${query.toString()}` : "";
      return request<unknown[]>(`/api/feed${suffix}`);
    },
    createAction: (payload: Record<string, unknown>) => json<unknown>("/api/actions", payload),
    beoDirectory: (filters: {
      limit?: number;
      entity_kind?: string;
      archetype?: string;
      min_depth?: number;
      min_coherence?: number;
    } = {}) => {
      const query = new URLSearchParams();
      if (filters.limit) query.set("limit", String(filters.limit));
      if (filters.entity_kind) query.set("entity_kind", filters.entity_kind);
      if (filters.archetype) query.set("archetype", filters.archetype);
      if (filters.min_depth !== undefined) query.set("min_depth", String(filters.min_depth));
      if (filters.min_coherence !== undefined) query.set("min_coherence", String(filters.min_coherence));
      const suffix = query.size ? `?${query.toString()}` : "";
      return request<unknown[]>(`/api/beo/directory${suffix}`);
    },
    beoProfile: (beoId: string) => request<unknown>(`/api/beo/${encodeURIComponent(beoId)}`),
    beoBehavioralHashes: (beoId: string, limit = 100) =>
      request<unknown>(`/api/beo/${encodeURIComponent(beoId)}/behavioral-hashes?limit=${encodeURIComponent(String(limit))}`),
    beoConnections: (beoId: string, filters: { limit?: number; entity_kind?: string; archetype?: string; domain?: string } = {}) => {
      const query = new URLSearchParams();
      if (filters.limit) query.set("limit", String(filters.limit));
      if (filters.entity_kind) query.set("entity_kind", filters.entity_kind);
      if (filters.archetype) query.set("archetype", filters.archetype);
      if (filters.domain) query.set("domain", filters.domain);
      const suffix = query.size ? `?${query.toString()}` : "";
      return request<unknown[]>(`/api/beo/${encodeURIComponent(beoId)}/connections${suffix}`);
    },
    beoEligibility: (beoId: string) => request<unknown>(`/api/beo/${encodeURIComponent(beoId)}/eligibility`),
    beoInvest: (beoId: string, payload: Record<string, unknown>) => json<unknown>(`/api/beo/${encodeURIComponent(beoId)}/invest`, payload),
    beoInvestments: (beoId: string) => request<unknown[]>(`/api/beo/${encodeURIComponent(beoId)}/investments`),
    beoReadings: (beoId: string, filters: { kind?: string; limit?: number } = {}) => {
      const query = new URLSearchParams();
      if (filters.kind) query.set("kind", filters.kind);
      if (filters.limit) query.set("limit", String(filters.limit));
      const suffix = query.size ? `?${query.toString()}` : "";
      return request<unknown[]>(`/api/beo/${encodeURIComponent(beoId)}/readings${suffix}`);
    },
    recordReading: (
      beoId: string,
      payload: {
        kind: string;
        inputs: Record<string, unknown>;
        note?: string;
        is_public?: boolean;
        calibration?: Record<string, unknown>;
      }
    ) => json<unknown>(`/api/beo/${encodeURIComponent(beoId)}/readings`, payload),
    beoTrajectoryAnomaly: (beoId: string) =>
      request<unknown>(`/api/beo/${encodeURIComponent(beoId)}/trajectory-anomaly`),
    reviewTrajectoryAnomaly: (beoId: string, payload: { decision: "clear" | "maintain"; note?: string }) =>
      json<unknown>(`/api/beo/${encodeURIComponent(beoId)}/trajectory-anomaly/review`, payload),
    beoFitness: (beoId: string) => request<unknown>(`/api/beo/${encodeURIComponent(beoId)}/fitness`),
    recordFitnessOutcome: (beoId: string, payload: { predicted: number; realized: number; note?: string }) =>
      json<unknown>(`/api/beo/${encodeURIComponent(beoId)}/fitness/outcomes`, payload),
    beoAnima: (beoId: string) => request<unknown>(`/api/beo/${encodeURIComponent(beoId)}/anima`),
    addAnimaDocuments: (beoId: string, documents: Record<string, unknown>[]) =>
      json<unknown>(`/api/beo/${encodeURIComponent(beoId)}/anima/documents`, { documents }),
    addAnimaSourceEvent: (beoId: string, payload: { source: string; event: string; note?: string }) =>
      json<unknown>(`/api/beo/${encodeURIComponent(beoId)}/anima/source-events`, payload),
    entityResolutionCluster: (addresses: Record<string, unknown>[]) =>
      json<unknown>("/api/entity-resolution/cluster", { addresses }),
    readingSources: () => request<unknown>("/api/readings/sources"),
    validators: () => request<unknown>("/api/validators"),
    registerValidator: (payload: {
      display_name: string;
      public_key_hex: string;
      stake: number;
      continent: string;
      region: string;
      jurisdiction: string;
      endpoint?: string;
    }) => json<unknown>("/api/validators", payload),
    validatorConsensusRound: (payload: Record<string, unknown>) =>
      json<unknown>("/api/validators/consensus", payload),
    validatorIncidents: (filters: { validator_id?: string; limit?: number } = {}) => {
      const query = new URLSearchParams();
      if (filters.validator_id) query.set("validator_id", filters.validator_id);
      if (filters.limit) query.set("limit", String(filters.limit));
      const suffix = query.size ? `?${query.toString()}` : "";
      return request<unknown[]>(`/api/validators/incidents${suffix}`);
    },
    validatorDisputes: (filters: { incident_id?: string; validator_id?: string; limit?: number } = {}) => {
      const query = new URLSearchParams();
      if (filters.incident_id) query.set("incident_id", filters.incident_id);
      if (filters.validator_id) query.set("validator_id", filters.validator_id);
      if (filters.limit) query.set("limit", String(filters.limit));
      const suffix = query.size ? `?${query.toString()}` : "";
      return request<unknown[]>(`/api/validators/disputes${suffix}`);
    },
    createValidatorIncident: (payload: {
      validator_id: string;
      condition: string;
      evidence?: Record<string, unknown>;
      below_threshold_days?: number;
      uptime_shortfall_days?: number;
    }) => json<unknown>("/api/validators/incidents", payload),
    disputeValidatorIncident: (incidentId: string, payload: { bond: number; reviewers?: string[] }) =>
      json<unknown>(`/api/validators/incidents/${encodeURIComponent(incidentId)}/dispute`, payload),
    resolveValidatorDispute: (disputeId: string, payload: { outcome: "upheld" | "rejected"; reviewers?: string[] }) =>
      json<unknown>(`/api/validators/disputes/${encodeURIComponent(disputeId)}/resolve`, payload),
    loveSummary: () => request<unknown>("/api/love"),
    falsifiability: () => request<unknown>("/api/falsifiability"),
    governance: () => request<unknown>("/api/governance"),
    getSignal: async (beoId: string): Promise<Record<string, unknown>> => {
      const profile = (await request<Record<string, any>>(
        `/api/beo/${encodeURIComponent(beoId)}`
      )) as Record<string, any>;
      const snapshot = (profile.snapshot ?? {}) as Record<string, unknown>;
      const signalType =
        (profile.grow?.signal_type as string | undefined) ??
        (snapshot.signal_type as string | undefined) ??
        "SILENCE";
      return {
        ...snapshot,
        entity_id: beoId,
        signal_type: signalType,
        candidate_only: true,
        source: "beo_snapshot_research_candidate",
        confidence_interval: snapshot.confidence_interval ?? null,
        grow: profile.grow ?? null,
        latest_action: profile.latest_action ?? null,
      };
    },
    verifySignal: async (signal: Record<string, any>): Promise<{ valid: boolean; provenance_chain_depth: number; all_BH_retrievable: boolean; genomic_valid: boolean }> => {
      const beoId = String(signal.entity_id ?? "");
      const [profile, chain] = await Promise.all([
        request<Record<string, any>>(`/api/beo/${encodeURIComponent(beoId)}`),
        request<Record<string, any>>("/api/akashic/verify?max_entries=5000"),
      ]);
      const snapshotGenomic = (profile.snapshot?.genomic_signature as string | undefined) ?? null;
      const signalGenomic = (signal.genomic_signature as string | undefined) ?? null;
      const genomicValid = Boolean(snapshotGenomic && signalGenomic && snapshotGenomic === signalGenomic);
      return {
        valid: Boolean(chain.valid) && genomicValid,
        provenance_chain_depth: Number(chain.total_entries ?? chain.checked ?? 0),
        all_BH_retrievable: Boolean(chain.valid),
        genomic_valid: genomicValid,
      };
    },
    subscribe: (
      beoId: string,
      handler: (signal: Record<string, unknown>) => void,
      options: { types?: string[]; minCoherence?: number; onSilence?: "EMIT" | "SUPPRESS"; intervalMs?: number } = {}
    ): (() => void) => {
      const intervalMs = options.intervalMs ?? 2000;
      let stopped = false;
      let lastVersion: string | undefined;
      const tick = async () => {
        if (stopped) return;
        try {
          const profile = (await request<Record<string, any>>(
            `/api/beo/${encodeURIComponent(beoId)}`
          )) as Record<string, any>;
          const snapshot = (profile.snapshot ?? {}) as Record<string, unknown>;
          const signal: Record<string, any> = {
            ...snapshot,
            entity_id: beoId,
            signal_type:
              (profile.grow?.signal_type as string | undefined) ??
              (snapshot.signal_type as string | undefined) ??
              "SILENCE",
            candidate_only: true,
            source: "beo_snapshot_research_candidate",
          };
          const version = String(signal.signal_type ?? "") + ":" + String((signal as any).computed_at ?? "");
          const type = String(signal.signal_type ?? "");
          const silenceSuppressed = type === "SILENCE" && options.onSilence === "SUPPRESS";
          const coherence = Number((signal as any).coherence ?? 0);
          const typeOk = !options.types?.length || options.types.includes(type);
          const coherenceOk = options.minCoherence === undefined || coherence >= options.minCoherence || type === "SILENCE";
          if (!silenceSuppressed && typeOk && coherenceOk && version !== lastVersion) {
            lastVersion = version;
            handler(signal);
          }
        } catch {
          // Polling continues on transient failures; callers can unsubscribe.
        }
      };
      void tick();
      const timer = setInterval(() => { void tick(); }, intervalMs);
      return () => { stopped = true; clearInterval(timer); };
    },
    akashicStatus: () => request<unknown>("/api/akashic/status"),
    akashicEntries: (beoId?: string) => {
      const suffix = beoId ? `?beo_id=${encodeURIComponent(beoId)}` : "";
      return request<unknown[]>(`/api/akashic/entries${suffix}`);
    },
    akashicVerify: (max_entries?: number) => {
      const suffix = max_entries ? `?max_entries=${encodeURIComponent(String(max_entries))}` : "";
      return request<unknown>(`/api/akashic/verify${suffix}`);
    },
    securityStatus: (beoId: string) => request<unknown>(`/api/security/${encodeURIComponent(beoId)}`),
    securityRotate: (beoId: string) => json<unknown>(`/api/security/${encodeURIComponent(beoId)}/rotate`, {}),
    ussdSimulate: (payload: { phone: string; text?: string; session_id?: string }) => json<unknown>("/api/ussd/simulate", payload),
    exportAccountData: () => request<AccountDataExport>("/api/privacy/export"),
  };
}

export type WitnessWorldClient = ReturnType<typeof createWitnessWorldClient>;
