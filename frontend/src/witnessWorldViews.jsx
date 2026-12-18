import { useEffect, useState } from 'react';
import { createWitnessWorldClient } from '../../sdk/typescript/src/index.ts';
import { Activity, Heart, ShieldCheck, Smartphone } from 'lucide-react';

const client = createWitnessWorldClient();

const ARCHETYPES = ['Steward', 'Builder', 'Witness', 'Weaver', 'Teacher', 'Guardian', 'Healer', 'Explorer'];
const ENTITY_KINDS = ['Person', 'Collective', 'Ecosystem', 'Machine', 'Nation', 'Institution', 'AI Agent', 'Plant', 'Animal', 'Object', 'Place', 'Other'];

function FeedFilters({ filters, setFilters }) {
  const update = (key, value) => setFilters((current) => ({ ...current, [key]: value }));
  return (
    <div className="ww-form ww-policy-filters">
      <label>Archetype
        <select value={filters.archetype} onChange={(event) => update('archetype', event.target.value)}>
          <option value="">Any archetype</option>
          {ARCHETYPES.map((name) => <option key={name} value={name}>{name}</option>)}
        </select>
      </label>
      <label>Entity kind
        <select value={filters.entity_kind} onChange={(event) => update('entity_kind', event.target.value)}>
          <option value="">Any entity</option>
          {ENTITY_KINDS.map((name) => <option key={name} value={name}>{name}</option>)}
        </select>
      </label>
      <label>Domain <input value={filters.domain} onChange={(event) => update('domain', event.target.value)} placeholder="Water, Energy..." /></label>
      <label>Minimum depth <input type="number" min="0" value={filters.min_depth} onChange={(event) => update('min_depth', event.target.value)} /></label>
      <label>Minimum coherence <input type="number" min="0" max="1" step="0.05" value={filters.min_coherence} onChange={(event) => update('min_coherence', event.target.value)} /></label>
    </div>
  );
}

function useFetch(initialer, deps = []) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [reloadKey, setReloadKey] = useState(0);
  const reload = () => setReloadKey((key) => key + 1);
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    Promise.resolve()
      .then(initialer)
      .then((result) => {
        if (!cancelled) setData(result);
      })
      .catch((err) => {
        if (!cancelled) setError(err.message || String(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [...deps, reloadKey]);
  return { data, loading, error, reload };
}

function Loading({ children }) {
  return <div className="ww-loading"><span className="ww-loader" />{children}</div>;
}

export function WitnessFeedView() {
  const [filters, setFilters] = useState({ archetype: '', entity_kind: '', domain: '', min_depth: '', min_coherence: '' });
  const [limit, setLimit] = useState(50);
  const { data, loading, error, reload } = useFetch(
    () => client.feed({
      limit,
      archetype: filters.archetype || undefined,
      entity_kind: filters.entity_kind || undefined,
      domain: filters.domain.trim() || undefined,
      min_depth: filters.min_depth === '' ? undefined : Number(filters.min_depth),
      min_coherence: filters.min_coherence === '' ? undefined : Number(filters.min_coherence),
    }),
    [filters, limit]
  );
  const items = Array.isArray(data) ? data : [];
  return (
    <section className="ww-section">
      <div className="ww-section-heading">
        <div>
          <span className="ww-eyebrow">WITNESS FEED</span>
          <h2>Behaviours witnessed in the world</h2>
          <p>Actions recorded through the Witness World action economy.</p>
        </div>
        <span className="ww-count">{items.length} actions</span>
      </div>
      <FeedFilters filters={filters} setFilters={setFilters} />
      {loading && <Loading>Loading the witness feed.</Loading>}
      {!loading && error && (
        <div>
          <p className="ww-error">{error}</p>
          <button type="button" className="ww-button" onClick={reload}>Retry</button>
        </div>
      )}
      {!loading && !error && items.length ? (
        <div className="ww-feed-grid">
          {items.map((item) => (
            <article key={item.id} className="ww-work-card">
              <div className="ww-work-body">
                <div className="ww-work-overline">
                  <span>{item.action_type || 'action'}</span>
                  <time>{item.occurred_at || 'recent'}</time>
                </div>
                <b>{item.title}</b>
                <p>{item.detail || 'No detail recorded.'}</p>
                <div className="ww-detail-stats">
                  <span>Coherence <b>{Number(item.coherence || 0).toFixed(2)}</b></span>
                  <span>Step <b>{Number(item.depth_delta || 0).toFixed(2)}</b></span>
                  <span>BEO depth <b>{Number(item.profile_depth || 0).toFixed(2)}</b></span>
                  <span>Love <b>{Number(item.love_score || 0).toFixed(2)}</b></span>
                </div>
                <div className="ww-work-overline">
                  <span>{item.archetype || 'unclassified'} · {item.entity_kind || 'entity'}</span>
                  <span>{item.domain || 'no linked domain'}</span>
                </div>
                <p className="ww-muted">
                  {item.creation_witnesses != null ? `${item.creation_witnesses} witnesses · ` : ''}
                  {item.investor_count || 0} investors ({item.investment_units || 0} local units)
                  {item.local_funding_candidate ? ' · local funding candidate' : ''}
                </p>
              </div>
            </article>
          ))}
        </div>
      ) : (!loading && !error ? (
        <p className="ww-muted">No witnessed actions yet.</p>
      ) : null)}
      {!loading && !error && items.length >= limit && limit < 100 && (
        <button type="button" className="ww-button" onClick={() => setLimit((current) => Math.min(100, current + 50))}>Show more</button>
      )}
    </section>
  );
}

export function BeoView({ auth }) {
  const [filters, setFilters] = useState({ archetype: '', entity_kind: '', min_depth: '', min_coherence: '' });
  const [limit, setLimit] = useState(60);
  const [reviewNote, setReviewNote] = useState('');
  const [reviewMessage, setReviewMessage] = useState(null);
  const [reviewBusy, setReviewBusy] = useState(false);
  const directory = useFetch(
    () => client.beoDirectory({
      limit,
      archetype: filters.archetype || undefined,
      entity_kind: filters.entity_kind || undefined,
      min_depth: filters.min_depth === '' ? undefined : Number(filters.min_depth),
      min_coherence: filters.min_coherence === '' ? undefined : Number(filters.min_coherence),
    }),
    [filters, limit]
  );
  const [selected, setSelected] = useState(null);
  const profile = useFetch(
    () => (selected ? client.beoProfile(selected) : Promise.resolve(null)),
    [selected]
  );
  const items = Array.isArray(directory.data) ? directory.data : [];
  const record = profile.data;
  const eligibility = record?.funding_eligibility;
  const policy = record?.automatic_policy;
  const grow = record?.grow || {};
  const latest = record?.latest_action || {};
  const latestFeatures = latest.features || grow.latest_features || {};
  const reviewLock = async (decision) => {
    if (!selected) return;
    setReviewBusy(true);
    setReviewMessage(null);
    try {
      const result = await client.reviewTrajectoryAnomaly(selected, { decision, note: reviewNote });
      setReviewMessage(
        result.lock_cleared
          ? `Lock cleared. conf_genesis is ${Number(result.conf_genesis || 0).toFixed(4)} and can grow again.`
          : `Lock maintained at conf_genesis ${Number(result.conf_genesis || 0).toFixed(4)}.`
      );
      setReviewNote('');
      profile.reload();
    } catch (err) {
      setReviewMessage(err.message || String(err));
    } finally {
      setReviewBusy(false);
    }
  };
  return (
    <section className="ww-section">
      <div className="ww-section-heading">
        <div>
          <span className="ww-eyebrow">BEO DIRECTORY</span>
          <h2>Behavioral Entity Objects</h2>
          <p>Public BEO records with locally computed values.</p>
        </div>
      </div>
      <div className="ww-form ww-policy-filters">
        <label>Archetype
          <select value={filters.archetype} onChange={(event) => setFilters({ ...filters, archetype: event.target.value })}>
            <option value="">Any archetype</option>
            {ARCHETYPES.map((name) => <option key={name} value={name}>{name}</option>)}
          </select>
        </label>
        <label>Entity kind
          <select value={filters.entity_kind} onChange={(event) => setFilters({ ...filters, entity_kind: event.target.value })}>
            <option value="">Any entity</option>
            {ENTITY_KINDS.map((name) => <option key={name} value={name}>{name}</option>)}
          </select>
        </label>
        <label>Minimum depth <input type="number" min="0" value={filters.min_depth} onChange={(event) => setFilters({ ...filters, min_depth: event.target.value })} /></label>
        <label>Minimum coherence <input type="number" min="0" max="1" step="0.05" value={filters.min_coherence} onChange={(event) => setFilters({ ...filters, min_coherence: event.target.value })} /></label>
      </div>
      {directory.loading && <Loading>Loading the BEO directory.</Loading>}
      {!directory.loading && directory.error && (
        <div>
          <p className="ww-error">{directory.error}</p>
          <button type="button" className="ww-button" onClick={directory.reload}>Retry</button>
        </div>
      )}
      {!directory.loading && !directory.error && items.length ? (
        <div className="ww-feed-grid">
          {items.map((item) => (
            <button key={item.beo_id} className="ww-beo-card-row" onClick={() => setSelected(item.beo_id)}>
              {ARCHETYPES.includes(item.archetype) && <img className="ww-beo-thumb" src={`/assets/archetypes/${String(item.archetype).toLowerCase()}.jpg`} alt="" decoding="async" />}
              <b>{item.display_name}</b>
              <p>{item.archetype || 'Unclassified'} · {item.action_count || 0} actions</p>
              <p className="ww-muted">
                Depth {Number(item.depth || 0).toFixed(2)} · Coherence {Number(item.coherence || 0).toFixed(2)}
                {item.funding_eligibility?.eligible ? ' · local funding candidate' : ''}
              </p>
            </button>
          ))}
        </div>
      ) : (!directory.loading && !directory.error ? (
        <p className="ww-muted">No public BEOs yet.</p>
      ) : null)}
      {!directory.loading && !directory.error && items.length >= limit && limit < 100 && (
        <button type="button" className="ww-button" onClick={() => setLimit((current) => Math.min(100, current + 40))}>Show more</button>
      )}
      {selected && profile.loading && <Loading>Loading BEO profile.</Loading>}
      {selected && profile.error && <p className="ww-error">{profile.error}</p>}
      {selected && record && (
        <div className="ww-panel">
          <div className="ww-panel-title">
            <span className="ww-eyebrow">BEO PROFILE</span>
            <h3>{record.entity?.display_name || record.display_name || selected}</h3>
          </div>
          <p>BEO: <code>{selected}</code></p>
          <p>Depth: {Number(record.stats?.depth || 0).toFixed(2)} · Coherence: {Number(record.stats?.coherence || 0).toFixed(2)} · Love: {Number(record.stats?.love_score || 0).toFixed(2)}</p>
          <p>Signal: {grow.signal_type || record.snapshot?.signal_type || latest.signal_type || 'SILENCE'}</p>
          <div className="ww-detail-stats">
            <span>Entropy <b>{grow.entropy == null ? 'n/a' : Number(grow.entropy).toFixed(2)}</b></span>
            <span>Negative space <b>{Number(grow.negative_space ?? record.stats?.negative_space ?? latest.negative_space ?? 0).toFixed(2)}</b></span>
            <span>BRT phase <b>{grow.brt_phase || 'n/a'}</b></span>
            <span>Archetype <b>{latest.archetype || record.profile?.archetype || 'unclassified'}</b></span>
            <span>Funded units <b>{grow.funded_units ?? record.profile?.funded_units ?? 0}</b></span>
            <span>conf_genesis <b>{Number(record.conf_genesis || 0).toFixed(4)}</b></span>
            <span>Genomic <b>{grow.genomic_signature ? `${String(grow.genomic_signature).slice(0, 12)}...` : 'n/a'}</b></span>
          </div>
          {(grow.trajectory_anomaly || grow.trajectory_review) && (
            <div className="ww-panel">
              <h4>Trajectory anomaly review lock</h4>
              <p>
                Status: <b>{grow.trajectory_anomaly?.status || 'no action history'}</b>
                {' · '}conf_genesis lock: <b>{grow.conf_genesis_locked ? 'locked for review' : 'clear'}</b>
              </p>
              {grow.trajectory_anomaly?.kl_divergence != null && (
                <p className="ww-muted">
                  KL divergence {Number(grow.trajectory_anomaly.kl_divergence).toFixed(4)}
                  {grow.trajectory_anomaly.threshold != null ? ` · threshold ${Number(grow.trajectory_anomaly.threshold).toFixed(4)}` : ''}
                  {grow.trajectory_anomaly.matched_archetype ? ` · matched ${grow.trajectory_anomaly.matched_archetype}` : ''}
                  {' · '}A candidate is a review flag only, not a misconduct finding.
                </p>
              )}
              {grow.trajectory_review && (
                <p className="ww-muted">
                  Latest owner review: <b>{grow.trajectory_review.decision}</b>
                  {grow.trajectory_review.reviewed_at ? ` at ${String(grow.trajectory_review.reviewed_at).slice(0, 19)}` : ''}
                  {grow.trajectory_review.note ? ` — ${grow.trajectory_review.note}` : ''}
                </p>
              )}
              {grow.conf_genesis_locked && (auth?.authenticated ? (
                <div className="ww-form">
                  <label>Owner review note
                    <textarea rows="2" maxLength="500" value={reviewNote} onChange={(event) => setReviewNote(event.target.value)} placeholder="Why should conf_genesis growth resume or stay locked?" />
                  </label>
                  <div>
                    <button type="button" className="ww-button" disabled={reviewBusy} onClick={() => reviewLock('clear')}>{reviewBusy ? 'Recording...' : 'Clear lock'}</button>{' '}
                    <button type="button" className="ww-button" disabled={reviewBusy} onClick={() => reviewLock('maintain')}>Maintain lock</button>
                  </div>
                </div>
              ) : (
                <p className="ww-muted">Sign in as the BEO owner to review this lock.</p>
              ))}
              {reviewMessage && <p className="ww-muted">{reviewMessage}</p>}
            </div>
          )}
          {record.readings && Object.keys(record.readings).length > 0 && (
            <div>
              <h4>Latest explicit L6–L9 readings</h4>
              {Object.entries(record.readings).map(([kind, item]) => (
                <p key={kind} className="ww-muted">
                  {item?.label || kind}: {item?.score == null ? 'no scalar score' : Number(item.score).toFixed(4)}
                  {' · '}{item?.availability || 'unverified'}
                  {item?.calibration ? ` · local calibration ${item.calibration.status}` : ''}
                </p>
              ))}
            </div>
          )}
          <p className="ww-muted">
            Provenance: {grow.provenance_digest ? <code>{String(grow.provenance_digest).slice(0, 16)}...</code> : 'not recorded'}
            {' · '}Reflexivity: {grow.reflexivity_flag ? 'flagged' : grow.reflexivity_availability === 'caller_supplied_unvalidated' ? 'not flagged in latest snapshot' : 'not assessed'}
            {latestFeatures.novelty != null ? ` · Latest novelty ${Number(latestFeatures.novelty).toFixed(2)} · diversity ${Number(latestFeatures.diversity || 0).toFixed(2)}` : ''}
          </p>
          {Object.keys(latestFeatures).length > 0 && (
            <div>
              <h4>Latest witnessed action features</h4>
              <ul>
                {Object.entries(latestFeatures).map(([name, value]) => (
                  <li key={name}>{name.replaceAll('_', ' ')}: {Number(value).toFixed(2)}</li>
                ))}
              </ul>
            </div>
          )}
          {record.archetype_matches?.length > 0 && (
            <p className="ww-muted">
              Closest archetype matches: {record.archetype_matches.map((match) => `${match.archetype} ${Number(match.similarity).toFixed(2)}`).join(' · ')}
            </p>
          )}
          {record.snapshot?.plane_breakdown && (
            <div>
              <h4>Five-plane breakdown</h4>
              <ul>
                {Object.entries(record.snapshot.plane_breakdown).map(([name, value]) => (
                  <li key={name}>{name}: {typeof value === 'number' ? value.toFixed(2) : String(value)}</li>
                ))}
              </ul>
            </div>
          )}
          {eligibility && (
            <div className="ww-detail-stats">
              <span>Funding gate <b>{eligibility.eligible ? 'local candidate' : 'not yet eligible'}</b></span>
              <span>Label <b>{eligibility.certification_label || 'none'}</b></span>
              <span>Claim <b>{eligibility.certification_status}</b></span>
            </div>
          )}
          {eligibility && (
            <ul>
              {Object.entries(eligibility.checks).map(([name, passed]) => (
                <li key={name}>{passed ? '✓' : '✗'} {name.replaceAll('_', ' ')}</li>
              ))}
            </ul>
          )}
          {policy?.proposals?.length ? (
            <div>
              <h4>Automatic policy proposals</h4>
              {policy.proposals.map((proposal) => (
                <p key={proposal.action}><b>{proposal.action}</b>: {proposal.status} · {proposal.execution}</p>
              ))}
              <p className="ww-muted">{policy.notice}</p>
            </div>
          ) : (
            <p className="ww-muted">No automatic policy proposals: the blueprint gate is not met.</p>
          )}
          {policy?.matches?.length ? (
            <div>
              <h4>Suggested co-creators, buyers, partners and investors</h4>
              <p className="ww-muted">Local candidate suggestions only. No contact or contract is created.</p>
              {policy.matches.map((match) => (
                <p key={match.beo_id}>
                  <b>{match.display_name || match.beo_id}</b> · score {Number(match.score || 0).toFixed(2)}
                  {' · '}{match.suggested_roles?.join(', ')}
                  {match.entropy != null ? ` · entropy ${Number(match.entropy).toFixed(2)}` : ''}
                </p>
              ))}
            </div>
          ) : null}
          <p className="ww-muted">{record.notice}</p>
        </div>
      )}
    </section>
  );
}

const ACTION_TYPE_OPTIONS = [
  ['observe', 'Observe'], ['document', 'Document'], ['build', 'Build'], ['repair', 'Repair'],
  ['restore', 'Restore'], ['share', 'Share'], ['teach', 'Teach'], ['care', 'Care'],
  ['verify', 'Verify'], ['connect', 'Connect'], ['witness', 'Witness'], ['governance', 'Governance'],
];

export function CreateActionView({ beoId }) {
  const [target, setTarget] = useState(beoId || '');
  const [actionType, setActionType] = useState('build');
  const [title, setTitle] = useState('');
  const [detail, setDetail] = useState('');
  const [creationId, setCreationId] = useState('');
  const [evidenceUri, setEvidenceUri] = useState('');
  const [isPublic, setIsPublic] = useState(true);
  const [message, setMessage] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (beoId) setTarget(beoId);
  }, [beoId]);
  const submit = async (event) => {
    event.preventDefault();
    if (!target.trim()) {
      setMessage('Enter your BEO identifier first.');
      return;
    }
    setBusy(true);
    setMessage(null);
    try {
      const result = await client.createAction({
        beo_id: target.trim(),
        action_type: actionType,
        title: title.trim(),
        detail: detail.trim(),
        creation_id: creationId.trim() || undefined,
        evidence_uri: evidenceUri.trim() || undefined,
        source: 'web',
        is_public: isPublic,
      });
      setMessage(
        `Witnessed: coherence ${Number(result.coherence || 0).toFixed(2)} · depth step ${Number(result.depth_delta || 0).toFixed(2)} · ${result.archetype || ''} · ${result.signal_type || ''}`
      );
      setTitle('');
      setDetail('');
    } catch (err) {
      setMessage(err.message || String(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="ww-section">
      <div className="ww-section-heading">
        <div>
          <span className="ww-eyebrow">CREATE</span>
          <h2>Record a behavioural action</h2>
          <p>Capture what you built. The record is anchored locally and scored from auditable inputs; it does not verify real-world impact.</p>
        </div>
      </div>
      <form className="ww-form" onSubmit={submit}>
        <label>BEO identifier <input required value={target} onChange={(e) => setTarget(e.target.value)} placeholder="beo_..." /></label>
        <label>Action type
          <select value={actionType} onChange={(e) => setActionType(e.target.value)}>
            {ACTION_TYPE_OPTIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <label>Title <input required minLength="3" maxLength="140" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="What did you build or do?" /></label>
        <label>Detail <textarea rows="4" value={detail} onChange={(e) => setDetail(e.target.value)} placeholder="Method, context and evidence you can stand behind" /></label>
        <label>Linked work identifier (optional) <input value={creationId} onChange={(e) => setCreationId(e.target.value)} placeholder="Creation ID if this action belongs to existing work" /></label>
        <label>Evidence URI (optional) <input value={evidenceUri} onChange={(e) => setEvidenceUri(e.target.value)} placeholder="https://... or local reference" /></label>
        <label><input type="checkbox" checked={isPublic} onChange={(e) => setIsPublic(e.target.checked)} /> Share this action publicly</label>
        <button disabled={busy} type="submit" className="ww-button">{busy ? 'Witnessing...' : 'Witness action'}</button>
      </form>
      {message && <p className="ww-muted">{message}</p>}
    </section>
  );
}

export function InvestView({ beoId }) {
  const [target, setTarget] = useState(beoId || '');
  const [amount, setAmount] = useState('100');
  const [message, setMessage] = useState(null);
  const [busy, setBusy] = useState(false);
  const [idemKey, setIdemKey] = useState(() => `inv-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`);
  useEffect(() => {
    if (beoId) setTarget(beoId);
  }, [beoId]);
  useEffect(() => {
    setIdemKey(`inv-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`);
  }, [target, amount]);
  const send = async () => {
    if (!target) {
      setMessage('Enter a BEO identifier first.');
      return;
    }
    setBusy(true);
    try {
      const result = await client.beoInvest(target.trim(), {
        beo_id: target.trim(),
        amount_units: Number(amount),
        idempotency_key: idemKey,
      });
      setMessage(result.split ? `Creator ${result.split.creator_units} · Commons ${result.split.commons_units}` : 'Investment recorded.');
      setIdemKey(`inv-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`);
    } catch (err) {
      setMessage(err.message || String(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="ww-section">
      <div className="ww-section-heading">
        <div>
          <span className="ww-eyebrow">INVESTMENT</span>
          <h2>Record a local investment</h2>
          <p>Local WIT accounting units. No money moves.</p>
        </div>
      </div>
      <div className="ww-form">
        <label>BEO identifier <input value={target} onChange={(e) => setTarget(e.target.value)} placeholder="beo_..." /></label>
        <label>Amount units <input type="number" min="1" required value={amount} onChange={(e) => setAmount(e.target.value)} /></label>
        <button type="button" className="ww-button" disabled={busy} onClick={send}>{busy ? 'Working.' : 'Record investment'}</button>
      </div>
      {message && <p className="ww-muted">{message}</p>}
    </section>
  );
}

export function UssdView() {
  const [phone, setPhone] = useState('+254700000000');
  const [output, setOutput] = useState(null);
  const [busy, setBusy] = useState(false);
  const simulate = async () => {
    setBusy(true);
    setOutput(null);
    const responses = [];
    try {
      const session_id = 'ussd-ui-' + Date.now();
      const steps = ['', '1', 'USSD Test', '1', '1234', '1234'];
      for (const text of steps) {
        const result = await client.ussdSimulate({ phone, text, session_id });
        responses.push(result.response || '');
        setOutput(responses.join('\n'));
      }
    } catch (err) {
      responses.push(`Error: ${err.message || String(err)}`);
      setOutput(responses.join('\n'));
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="ww-section">
      <div className="ww-section-heading">
        <div>
          <span className="ww-eyebrow">USSD SIMULATOR</span>
          <h2>Create a BEO by USSD</h2>
          <p>Local gateway simulation. No phone call is made.</p>
        </div>
      </div>
      <div className="ww-form">
        <label>Phone <input value={phone} onChange={(e) => setPhone(e.target.value)} /></label>
        <button type="button" className="ww-button" disabled={busy} onClick={simulate}><Smartphone size={15} /> {busy ? 'Running.' : 'Simulate USSD flow'}</button>
      </div>
      {output && <pre className="ww-mono">{output}</pre>}
    </section>
  );
}

export function SecurityView({ beoId }) {
  const [target, setTarget] = useState(beoId || '');
  const [lookup, setLookup] = useState(beoId || null);
  const [rotateMessage, setRotateMessage] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (beoId) {
      setTarget(beoId);
      setLookup(beoId);
    }
  }, [beoId]);
  const status = useFetch(
    () => (lookup ? client.securityStatus(lookup) : Promise.resolve(null)),
    [lookup]
  );
  const [akashic, setAkashic] = useState(null);
  const [akashicMessage, setAkashicMessage] = useState(null);
  useEffect(() => {
    client.akashicStatus().then(setAkashic).catch(() => setAkashic(null));
  }, []);
  const verifyAkashic = async () => {
    try {
      const result = await client.akashicVerify(5000);
      setAkashicMessage(
        result.valid
          ? `Akashic chain valid · ${result.total_entries ?? result.checked ?? ''} entries checked`
          : `Akashic chain invalid: ${result.reason || 'see API response'}`
      );
    } catch (err) {
      setAkashicMessage(err.message || String(err));
    }
  };
  const rotate = async () => {
    if (!lookup) return;
    setBusy(true);
    setRotateMessage(null);
    try {
      const result = await client.securityRotate(lookup);
      setRotateMessage(`Key rotated to generation ${result.generation}.`);
      status.reload();
    } catch (err) {
      setRotateMessage(err.message || String(err));
    } finally {
      setBusy(false);
    }
  };
  const record = status.data || {};
  return (
    <section className="ww-section">
      <div className="ww-section-heading">
        <div>
          <span className="ww-eyebrow">LIVING SECURITY</span>
          <h2>Genomic key status</h2>
          <p>Local digest history only. Not a real cryptographic key agreement.</p>
        </div>
      </div>
      <div className="ww-form">
        <label>BEO identifier <input value={target} onChange={(e) => setTarget(e.target.value)} placeholder="beo_..." /></label>
        <button type="button" className="ww-button" disabled={!target} onClick={() => setLookup(target.trim())}><ShieldCheck size={15} /> Load security status</button>
        <button type="button" className="ww-button" disabled={busy || !lookup} onClick={rotate}>{busy ? 'Rotating.' : 'Rotate key'}</button>
      </div>
      {status.loading && <Loading>Loading security status.</Loading>}
      {status.error && <p className="ww-error">{status.error}</p>}
      {lookup && !status.loading && !status.error && (
        <div className="ww-panel">
          <p>Generation: {record.generation ?? record.assessment?.generation ?? 'n/a'}</p>
          <p>Key: <code>{(record.key_digest || record.key_history?.[0]?.key_digest || 'none').slice(0, 16)}</code></p>
          <p>Living security: {record.assessment ? record.assessment.living_security : 'n/a'}</p>
          <p>CRISPR: <code>{(record.crispr_signature || 'none').slice(0, 16)}</code></p>
        </div>
      )}
      {rotateMessage && <p className="ww-muted">{rotateMessage}</p>}
      <div className="ww-panel">
        <h3>Akashic Index</h3>
        <p>Entries: {akashic?.entries ?? 'n/a'} · Chain head: <code>{akashic?.chain_head ? `${String(akashic.chain_head).slice(0, 16)}...` : 'n/a'}</code></p>
        <button type="button" className="ww-button" onClick={verifyAkashic}>Verify chain</button>
        {akashicMessage && <p className="ww-muted">{akashicMessage}</p>}
      </div>
    </section>
  );
}

const INCIDENT_CONDITIONS = [
  ['UPTIME_FAILURE', 'Uptime failure'],
  ['SUSTAINED_LOW_ACCURACY', 'Sustained low accuracy'],
  ['HARDWARE_SECURITY_FAILURE', 'Hardware security failure'],
  ['SYBIL_CLUSTER_CONFIRMED', 'Sybil cluster confirmed'],
  ['COORDINATED_ATTACK_CONFIRMED', 'Coordinated attack confirmed'],
];

export function ValidatorsView({ auth, onAskAuth }) {
  const network = useFetch(() => client.validators(), []);
  const signedIn = Boolean(auth?.authenticated);
  const incidents = useFetch(() => (signedIn ? client.validatorIncidents() : Promise.resolve([])), [signedIn, auth?.user?.id]);
  const disputes = useFetch(() => (signedIn ? client.validatorDisputes() : Promise.resolve([])), [signedIn, auth?.user?.id]);
  const [registerForm, setRegisterForm] = useState({ display_name: '', public_key_hex: '', stake: '100', continent: 'AF', region: 'West Africa', jurisdiction: 'NG', endpoint: '' });
  const [incidentForm, setIncidentForm] = useState({ validator_id: '', condition: 'UPTIME_FAILURE', below_threshold_days: '0', uptime_shortfall_days: '10', note: '' });
  const [disputeForm, setDisputeForm] = useState({ incident_id: '', bond: '5', reviewers: '' });
  const [resolveForm, setResolveForm] = useState({ dispute_id: '', outcome: 'upheld', reviewers: '' });
  const [message, setMessage] = useState(null);
  const [busy, setBusy] = useState(false);
  const run = async (action) => {
    setBusy(true);
    setMessage(null);
    try {
      const result = await action();
      setMessage(result);
      network.reload();
      incidents.reload();
      disputes.reload();
    } catch (err) {
      setMessage({ error: err.message || String(err) });
    } finally {
      setBusy(false);
    }
  };
  const status = network.data || {};
  const validators = status.validators || [];
  const incidentRows = Array.isArray(incidents.data) ? incidents.data : [];
  const disputeRows = Array.isArray(disputes.data) ? disputes.data : [];
  return (
    <section className="ww-section">
      <div className="ww-section-heading">
        <div>
          <span className="ww-eyebrow">LOCAL VALIDATOR REGISTRY</span>
          <h2>Validators, incidents and disputes</h2>
          <p>Local registry and reviewer records only. No distributed network or funds move.</p>
        </div>
      </div>
      <div className="ww-panel">
        <h3>Network status</h3>
        {network.loading && <Loading>Loading validators.</Loading>}
        {network.error && <p className="ww-error">{network.error}</p>}
        {!network.loading && !network.error && (
          <>
            <p>Active validators: <b>{status.active_count ?? 0}</b> · Continents: <b>{status.continent_count ?? 0}</b> · Stake-only HHI: <b>{status.hhi == null ? 'n/a' : Number(status.hhi).toFixed(0)}</b></p>
            <p className="ww-muted">{status.note}</p>
            {validators.slice(0, 25).map((item) => (
              <p key={item.validator_id} className="ww-muted">
                <b>{item.display_name}</b> · {item.validator_id} · stake {Number(item.stake || 0).toFixed(2)} · {item.continent}/{item.region}/{item.jurisdiction}
              </p>
            ))}
          </>
        )}
      </div>
      {!signedIn && (
        <div className="ww-panel ww-signin-panel">
          <p className="ww-muted">Sign in to register a validator, view your incidents or file a dispute.</p>
          <button type="button" className="ww-button" onClick={onAskAuth}>Sign in</button>
        </div>
      )}
      {signedIn && (
        <>
          <div className="ww-panel">
            <h3>Register a local validator</h3>
            <p className="ww-muted">Paste an Ed25519 public key as 64 hex characters. Attestation signatures are made separately with the private key.</p>
            <div className="ww-form">
              <label>Display name <input value={registerForm.display_name} onChange={(e) => setRegisterForm({ ...registerForm, display_name: e.target.value })} /></label>
              <label>Public key (64 hex) <input value={registerForm.public_key_hex} onChange={(e) => setRegisterForm({ ...registerForm, public_key_hex: e.target.value })} /></label>
              <label>Stake units <input type="number" min="0" step="1" value={registerForm.stake} onChange={(e) => setRegisterForm({ ...registerForm, stake: e.target.value })} /></label>
              <label>Continent <input value={registerForm.continent} onChange={(e) => setRegisterForm({ ...registerForm, continent: e.target.value })} /></label>
              <label>Region <input value={registerForm.region} onChange={(e) => setRegisterForm({ ...registerForm, region: e.target.value })} /></label>
              <label>Jurisdiction <input value={registerForm.jurisdiction} onChange={(e) => setRegisterForm({ ...registerForm, jurisdiction: e.target.value })} /></label>
              <button type="button" className="ww-button" disabled={busy} onClick={() => run(() => client.registerValidator({ ...registerForm, stake: Number(registerForm.stake), endpoint: registerForm.endpoint || undefined }))}>Register validator</button>
            </div>
          </div>
          <div className="ww-panel">
            <h3>Slashing incidents</h3>
            <p className="ww-muted">Local admin reviewers can open a proposed incident. Set TRION_LOCAL_ADMIN_USERNAMES to your local username, or use scripts/local_admin.py grant.</p>
            <div className="ww-form">
              <label>Validator ID <input value={incidentForm.validator_id} onChange={(e) => setIncidentForm({ ...incidentForm, validator_id: e.target.value })} placeholder="val_..." /></label>
              <label>Condition
                <select value={incidentForm.condition} onChange={(e) => setIncidentForm({ ...incidentForm, condition: e.target.value })}>
                  {INCIDENT_CONDITIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
              </label>
              <label>Below-threshold days <input type="number" min="0" value={incidentForm.below_threshold_days} onChange={(e) => setIncidentForm({ ...incidentForm, below_threshold_days: e.target.value })} /></label>
              <label>Uptime shortfall days <input type="number" min="0" value={incidentForm.uptime_shortfall_days} onChange={(e) => setIncidentForm({ ...incidentForm, uptime_shortfall_days: e.target.value })} /></label>
              <label>Evidence note <textarea rows="2" value={incidentForm.note} onChange={(e) => setIncidentForm({ ...incidentForm, note: e.target.value })} /></label>
              <button type="button" className="ww-button" disabled={busy} onClick={() => run(() => client.createValidatorIncident({ validator_id: incidentForm.validator_id.trim(), condition: incidentForm.condition, below_threshold_days: Number(incidentForm.below_threshold_days || 0), uptime_shortfall_days: Number(incidentForm.uptime_shortfall_days || 0), evidence: { note: incidentForm.note } }))}>Open incident</button>
            </div>
            {incidents.error && <p className="ww-error">{incidents.error}</p>}
            {incidentRows.map((item) => (
              <p key={item.id} className="ww-muted">
                <b>{item.id}</b> · {item.validator_id} · {item.condition} · status <b>{item.status}</b> · proposed slash {Number(item.amount || 0).toFixed(2)} · deadline {String(item.challenge_deadline || '').slice(0, 19)}
              </p>
            ))}
          </div>
          <div className="ww-panel">
            <h3>Disputes</h3>
            <p className="ww-muted">A validator owner can dispute inside the 72-hour window. An admin reviewer resolves it; a local record never moves funds.</p>
            <div className="ww-form">
              <label>Incident ID <input value={disputeForm.incident_id} onChange={(e) => setDisputeForm({ ...disputeForm, incident_id: e.target.value })} placeholder="inc_..." /></label>
              <label>Challenge bond units <input type="number" min="0" step="1" value={disputeForm.bond} onChange={(e) => setDisputeForm({ ...disputeForm, bond: e.target.value })} /></label>
              <label>Owner reviewers (comma separated) <input value={disputeForm.reviewers} onChange={(e) => setDisputeForm({ ...disputeForm, reviewers: e.target.value })} /></label>
              <button type="button" className="ww-button" disabled={busy} onClick={() => run(() => client.disputeValidatorIncident(disputeForm.incident_id.trim(), { bond: Number(disputeForm.bond), reviewers: disputeForm.reviewers.split(',').map((v) => v.trim()).filter(Boolean) }))}>File dispute</button>
              <label>Dispute ID <input value={resolveForm.dispute_id} onChange={(e) => setResolveForm({ ...resolveForm, dispute_id: e.target.value })} placeholder="dsp_..." /></label>
              <label>Reviewer outcome
                <select value={resolveForm.outcome} onChange={(e) => setResolveForm({ ...resolveForm, outcome: e.target.value })}>
                  <option value="upheld">Upheld (reverse slash)</option>
                  <option value="rejected">Rejected (slash stands)</option>
                </select>
              </label>
              <label>Resolution reviewers (comma separated) <input value={resolveForm.reviewers} onChange={(e) => setResolveForm({ ...resolveForm, reviewers: e.target.value })} /></label>
              <button type="button" className="ww-button" disabled={busy} onClick={() => run(() => client.resolveValidatorDispute(resolveForm.dispute_id.trim(), { outcome: resolveForm.outcome, reviewers: resolveForm.reviewers.split(',').map((v) => v.trim()).filter(Boolean) }))}>Resolve dispute (local admin)</button>
            </div>
            {disputes.error && <p className="ww-error">{disputes.error}</p>}
            {disputeRows.map((item) => (
              <p key={item.id} className="ww-muted">
                <b>{item.id}</b> · incident {item.incident_id} · {item.validator_id} · bond {Number(item.bond || 0).toFixed(2)} · status <b>{item.status}</b>
              </p>
            ))}
          </div>
          {message && <pre className="ww-mono">{message.error ? `Error: ${message.error}` : JSON.stringify(message, null, 2)}</pre>}
        </>
      )}
    </section>
  );
}

const CLUSTER_EXAMPLE = JSON.stringify([
  { address: '0xaaa0000000000000000000000000000000000001', chain: 'ethereum', funded_by: '0xfunder', controls: ['0xcontract1'], activity_signature: [1, 2, 3, 4, 5, 4, 3, 2], behavior_vector: [0.9, 0.8, 0.7, 0.6] },
  { address: '0xaaa0000000000000000000000000000000000002', chain: 'ethereum', funded_by: '0xfunder', controls: ['0xcontract1'], activity_signature: [1, 2, 3, 4, 5, 4, 3, 2], behavior_vector: [0.9, 0.8, 0.7, 0.6] },
], null, 2);
const LIQUIDITY_EXAMPLE = JSON.stringify({ depth_entropy: 0.8, origin: 0.5, consistency: 0.9, stress_resilience: 0.8 }, null, 2);

export function LabView({ auth, beoId }) {
  const [clusterText, setClusterText] = useState(CLUSTER_EXAMPLE);
  const [clusterResult, setClusterResult] = useState(null);
  const [clusterError, setClusterError] = useState(null);
  const [docForm, setDocForm] = useState({ source: 'local-notes', title: 'Field report', text: '' });
  const [animaResult, setAnimaResult] = useState(null);
  const [animaMessage, setAnimaMessage] = useState(null);
  const [outcomeForm, setOutcomeForm] = useState({ predicted: '0.8', realized: '0.75', note: '' });
  const fitness = useFetch(() => (beoId ? client.beoFitness(beoId) : Promise.resolve(null)), [beoId]);
  const [readingForm, setReadingForm] = useState({ kind: 'liquidity', inputs: LIQUIDITY_EXAMPLE, calibration: '', note: '', is_public: true });
  const [readingResult, setReadingResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const run = async (action, setter = setMessage) => {
    setBusy(true);
    setter(null);
    try {
      setter(await action());
    } catch (err) {
      setter({ error: err.message || String(err) });
    } finally {
      setBusy(false);
    }
  };
  const cluster = () => run(async () => {
    setClusterError(null);
    let addresses;
    try {
      addresses = JSON.parse(clusterText);
    } catch (err) {
      setClusterError('Addresses must be a valid JSON list.');
      return null;
    }
    return client.entityResolutionCluster(addresses);
  }, setClusterResult);
  const addDocument = () => run(async () => {
    await client.addAnimaDocuments(beoId, [{ source: docForm.source, title: docForm.title, text: docForm.text, language: 'en' }]);
    const result = await client.beoAnima(beoId);
    setAnimaResult(result);
    return result;
  }, setAnimaMessage);
  const addOutcome = () => run(async () => {
    const result = await client.recordFitnessOutcome(beoId, { predicted: Number(outcomeForm.predicted), realized: Number(outcomeForm.realized), note: outcomeForm.note });
    fitness.reload();
    return result;
  });
  const recordReading = () => run(async () => {
    let inputs;
    let calibration;
    try {
      inputs = JSON.parse(readingForm.inputs || '{}');
      calibration = readingForm.calibration.trim() ? JSON.parse(readingForm.calibration) : undefined;
    } catch (err) {
      return { error: 'Inputs and calibration must be valid JSON.' };
    }
    return client.recordReading(beoId, { kind: readingForm.kind, inputs, calibration, note: readingForm.note, is_public: readingForm.is_public });
  }, setReadingResult);
  return (
    <section className="ww-section">
      <div className="ww-section-heading">
        <div>
          <span className="ww-eyebrow">LOCAL TRION LAB</span>
          <h2>Entity resolution, fitness, ANIMA and readings</h2>
          <p>Local deterministic tools with explicit labels. No external data source, crawler or trained model is connected.</p>
        </div>
      </div>
      <div className="ww-panel">
        <h3>L0.2 Address clustering</h3>
        <div className="ww-form">
          <label>Address records (JSON list)<textarea rows="6" value={clusterText} onChange={(e) => setClusterText(e.target.value)} /></label>
          <button type="button" className="ww-button" disabled={busy} onClick={cluster}>Cluster candidate addresses</button>
        </div>
        {clusterError && <p className="ww-error">{clusterError}</p>}
        {clusterResult && <pre className="ww-mono">{clusterResult.error ? `Error: ${clusterResult.error}` : JSON.stringify(clusterResult, null, 2)}</pre>}
      </div>
      <div className="ww-panel">
        <h3>L0.6 Validated fitness inputs</h3>
        <p className="ww-muted">Predictive outcomes are caller-supplied and unverified. Fitness stays unavailable until enough local evidence exists.</p>
        {fitness.loading && <Loading>Loading fitness inputs.</Loading>}
        {fitness.error && <p className="ww-error">{fitness.error}</p>}
        {fitness.data && (
          <pre className="ww-mono">{JSON.stringify({ status: fitness.data.status, fitness: fitness.data.fitness, inputs: fitness.data.inputs }, null, 2)}</pre>
        )}
        <div className="ww-form">
          <label>Predicted [0,1] <input type="number" min="0" max="1" step="0.01" value={outcomeForm.predicted} onChange={(e) => setOutcomeForm({ ...outcomeForm, predicted: e.target.value })} /></label>
          <label>Realized [0,1] <input type="number" min="0" max="1" step="0.01" value={outcomeForm.realized} onChange={(e) => setOutcomeForm({ ...outcomeForm, realized: e.target.value })} /></label>
          <label>Note <input value={outcomeForm.note} onChange={(e) => setOutcomeForm({ ...outcomeForm, note: e.target.value })} /></label>
          <button type="button" className="ww-button" disabled={busy} onClick={addOutcome}>Record outcome</button>
        </div>
        {message && <pre className="ww-mono">{message.error ? `Error: ${message.error}` : JSON.stringify(message, null, 2)}</pre>}
      </div>
      <div className="ww-panel">
        <h3>L3 ANIMA documents</h3>
        <p className="ww-muted">Stores only a text digest and token statistics. No network fetch and no trained NLP model runs.</p>
        <div className="ww-form">
          <label>Source <input value={docForm.source} onChange={(e) => setDocForm({ ...docForm, source: e.target.value })} /></label>
          <label>Title <input value={docForm.title} onChange={(e) => setDocForm({ ...docForm, title: e.target.value })} /></label>
          <label>Text <textarea rows="4" maxLength="20000" value={docForm.text} onChange={(e) => setDocForm({ ...docForm, text: e.target.value })} /></label>
          <button type="button" className="ww-button" disabled={busy || !docForm.text.trim()} onClick={addDocument}>Ingest and evaluate</button>
        </div>
        {animaMessage && animaMessage.error && <p className="ww-error">{animaMessage.error}</p>}
        {animaResult && <pre className="ww-mono">{JSON.stringify({ document_count: animaResult.document_count, pattern_coherence_ratio: animaResult.pattern_coherence_ratio, cross_source_agreement: animaResult.cross_source_agreement, anima: animaResult.anima, trained_model: animaResult.trained_model }, null, 2)}</pre>}
      </div>
      <div className="ww-panel">
        <h3>L6–L9 explicit reading with optional local calibration</h3>
        <div className="ww-form">
          <label>Kind
            <select value={readingForm.kind} onChange={(e) => setReadingForm({ ...readingForm, kind: e.target.value })}>
              {['liquidity', 'biological_capital', 'energy', 'sovereign', 'species', 'rhythm'].map((kind) => <option key={kind} value={kind}>{kind}</option>)}
            </select>
          </label>
          <label>Inputs (JSON)<textarea rows="6" value={readingForm.inputs} onChange={(e) => setReadingForm({ ...readingForm, inputs: e.target.value })} /></label>
          <label>Calibration reference pairs (optional JSON)<textarea rows="3" value={readingForm.calibration} onChange={(e) => setReadingForm({ ...readingForm, calibration: e.target.value })} placeholder='{"reference_pairs":[{"measured":0.8,"reference":0.78}],"tolerance":0.1}' /></label>
          <label>Note <input value={readingForm.note} onChange={(e) => setReadingForm({ ...readingForm, note: e.target.value })} /></label>
          <button type="button" className="ww-button" disabled={busy} onClick={recordReading}>Record reading</button>
        </div>
        {readingResult && <pre className="ww-mono">{readingResult.error ? `Error: ${readingResult.error}` : JSON.stringify({ kind: readingResult.kind, score: readingResult.score, availability: readingResult.availability, calibration: readingResult.calibration }, null, 2)}</pre>}
      </div>
    </section>
  );
}

export function ArchetypesView() {
  const { data, loading, error, reload } = useFetch(() => client.archetypes(), []);
  const catalog = data || {};
  const entries = Array.isArray(catalog.archetypes) ? catalog.archetypes : [];
  return (
    <section className="ww-section">
      <div className="ww-section-heading">
        <div>
          <span className="ww-eyebrow">L2.2 ARCHETYPE LIBRARY</span>
          <h2>Eight behavioural archetypes</h2>
          <p>Local scoring prototypes from the TRION action-economy pathway. They describe patterns of action, not people.</p>
        </div>
        <span className="ww-count">{entries.length} archetypes</span>
      </div>
      {loading && <Loading>Loading the archetype library.</Loading>}
      {!loading && error && (
        <div>
          <p className="ww-error">{error}</p>
          <button type="button" className="ww-button" onClick={reload}>Retry</button>
        </div>
      )}
      {!loading && !error && entries.length > 0 && (
        <div className="ww-archetype-grid">
          {entries.map((item) => (
            <article className="ww-archetype-card" key={item.name}>
              <img src={item.image_url} alt={`${item.name} archetype illustrative photo`} decoding="async" />
              <div className="ww-archetype-body">
                <span className="ww-eyebrow">{item.slug} · prototype vector</span>
                <h3>{item.name}</h3>
                <p>{item.description}</p>
                <div className="ww-archetype-vector">
                  {(item.prototype_vector || []).map((value, index) => (
                    <i key={index} style={{ height: `${Math.max(6, Number(value) * 100)}%` }} title={`${(item.feature_order || [])[index] || 'feature'}: ${value}`} />
                  ))}
                </div>
                <small>{item.basis || 'local scoring prototype'}</small>
              </div>
            </article>
          ))}
        </div>
      )}
      {!loading && !error && (
        <p className="ww-footnote"><ShieldCheck size={14} />{catalog.image_notice || 'Archetype images are illustrative only.'}<br />{catalog.note || 'Archetype vectors are local scoring conventions, not measurements of real-world people.'}</p>
      )}
    </section>
  );
}

export function LoveView() {
  const { data, loading, error } = useFetch(() => client.loveSummary());
  if (loading) return <Loading>Loading the Love Protocol.</Loading>;
  if (error) return <p className="ww-error">{error}</p>;
  const record = data || {};
  return (
    <section className="ww-section">
      <div className="ww-section-heading">
        <div>
          <span className="ww-eyebrow">LOVE PROTOCOL</span>
          <h2>15% Commons accounting</h2>
          <p><Heart size={14} /> Local accounting units. No payment is settled.</p>
        </div>
      </div>
      <div className="ww-panel">
        <p>Gross: {record.totals?.gross_units ?? record.totals?.gross ?? 0} WIT · Commons: {record.totals?.commons_units ?? record.totals?.commons ?? 0} WIT</p>
        <p>Investments: {record.totals?.investments ?? 0} · Creator-funding bucket: {record.totals?.creator_funding_units ?? 0} WIT · Auto-funded: {record.totals?.auto_funded_units ?? 0} WIT</p>
        {record.currency_label && <p className="ww-muted">{record.currency_label}</p>}
      </div>
    </section>
  );
}
