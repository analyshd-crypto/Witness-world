import { useEffect, useState } from 'react';
import { createWitnessWorldClient } from '../../sdk/typescript/src/index.ts';
import { Heart, ShieldCheck, Smartphone } from 'lucide-react';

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

export function BeoView() {
  const [filters, setFilters] = useState({ archetype: '', entity_kind: '', min_depth: '', min_coherence: '' });
  const [limit, setLimit] = useState(60);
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
            <button key={item.beo_id} className="ww-work-card" onClick={() => setSelected(item.beo_id)}>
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
            <span>Genomic <b>{grow.genomic_signature ? `${String(grow.genomic_signature).slice(0, 12)}...` : 'n/a'}</b></span>
          </div>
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
