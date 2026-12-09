import { FormEvent, useEffect, useRef, useState } from 'react';
import { api, Election, ElectionAuditReport } from '../services/api';
import { electionStatus } from '../App';

interface Props {
  election: Election;
  mode: string;
  authority: boolean;
  lookup: string;
  onSignIn: () => void;
  onNextElection: (election: Election) => void;
}

async function bulletinRoot(leaves: string[]) {
  let level = leaves;
  const encoder = new TextEncoder();
  while (level.length > 1) {
    const parents: string[] = [];
    for (let index = 0; index < level.length; index += 2) {
      const pair = level[index] + (level[index + 1] ?? level[index]);
      const digest = await crypto.subtle.digest('SHA-256', encoder.encode(pair));
      parents.push(Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join(''));
    }
    level = parents;
  }
  return level[0];
}

export function ElectionPanel({ election, mode, authority, lookup, onSignIn, onNextElection }: Props) {
  const [query, setQuery] = useState(lookup);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  const [confirmNext, setConfirmNext] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [audit, setAudit] = useState<ElectionAuditReport | null>(null);
  const [result, setResult] = useState<Awaited<ReturnType<typeof api.getTally>>>(null);
  const busy = useRef(false);

  useEffect(() => {
    if (mode !== 'results' || !['TALLIED', 'VERIFIED'].includes(election.status)) return;
    let active = true;
    api.getTally(election.id).then(value => {
      if (active) {
        setResult(value);
        setError(value ? '' : 'The results could not be loaded.');
      }
    }).catch(() => { if (active) setError('The results could not be loaded.'); });
    return () => { active = false; };
  }, [election.id, election.status, mode]);

  async function run(task: () => Promise<void>) {
    if (busy.current) return;
    busy.current = true;
    setError('');
    setMessage('');
    setPending(true);
    try { await task(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'The request could not be completed.'); }
    finally { busy.current = false; setPending(false); }
  }

  function verify(event: FormEvent) {
    event.preventDefault();
    const id = query.trim().toLowerCase();
    if (!id) return;
    void run(async () => {
      const bulletin = await api.getBulletinBoard(election.id);
      const entries: Array<{ tx_id: string; nullifier: string; leaf_hash: string }> = bulletin.bulletin_entries;
      const match = entries.some(entry => entry.tx_id.toLowerCase() === id || entry.nullifier.toLowerCase() === id);
      if (!match) {
        setMessage('This receipt was not found for the selected election.');
        return;
      }
      const leaves = entries.map(entry => entry.leaf_hash);
      const root = String(bulletin.merkle_root).toLowerCase();
      if (entries.length !== bulletin.total_ballots || !leaves.every(leaf => /^[0-9a-f]{64}$/.test(leaf)) ||
          await bulletinRoot(leaves) !== root) {
        throw new Error('The bulletin board could not be verified against its published Merkle root.');
      }
      setMessage('Your encrypted ballot is included in the bulletin board’s published Merkle root.');
    });
  }

  return <section className="portal-panel portal-ballot">
    <p className="portal-context">{election.title}</p>
    <h1>{mode === 'verifier' ? 'Verify a receipt' : mode === 'results' ? 'Election results' : 'Election console'}</h1>
    {error && <p className="portal-notice danger" role="alert">{error}</p>}
    {message && <p className="portal-notice" role="status">{message}</p>}
    {mode === 'verifier' && <>
      <form className="portal-form" onSubmit={verify}>
        <label>Receipt ID or nullifier<input value={query} onChange={event => { setQuery(event.target.value); setMessage(''); }} required disabled={pending} /></label>
        <button className="portal-button primary" disabled={pending || !query.trim()}>{pending ? 'Checking…' : 'Verify inclusion'}</button>
      </form>
      {['TALLIED', 'VERIFIED'].includes(election.status) && <details><summary>Audit report</summary>
        <p>The backend generates this report from its simulated auditor components.</p>
        <button className="portal-button secondary" disabled={pending} onClick={() => void run(async () => setAudit(await api.runConsortiumAudit(election.id)))}>Load audit report</button>
        {audit && <dl className="portal-proof"><dt>Accepted ballots</dt><dd>{audit.total_accepted_ballots}</dd><dt>Reported status</dt><dd>{audit.universal_verifiability_status}</dd><dt>Merkle root</dt><dd>{audit.merkle_root}</dd></dl>}
      </details>}
    </>}
    {mode === 'results' && <>
      {!['TALLIED', 'VERIFIED'].includes(election.status) ? <p>Totals will appear after the election authority publishes the tally.</p>
        : !result && !error ? <p role="status">Loading results…</p> : null}
      {result && <><p>{result.total_ballots} ballots tallied</p><div className="portal-results">
        {result.candidate_results.map((candidate: { candidate_id: number; name: string; party: string; votes: number; percentage: number }) =>
          <div key={candidate.candidate_id} className="portal-result"><div><strong>{candidate.name}</strong><span>{candidate.votes} votes · {candidate.percentage}%</span></div>
            <progress max={100} value={candidate.percentage} aria-label={candidate.name + ' vote share'} /></div>)}
      </div></>}
    </>}
    {mode === 'consortium' && <>
      <div className="portal-receipt"><strong>{electionStatus(election.status)}</strong><span>{election.accepted_ballot_count} accepted ballots</span></div>
      <p>Two of the three Fabric organizations are required to endorse a voting transaction.</p>
      {!authority ? <button className="portal-button secondary" onClick={onSignIn}>Sign in as an election authority</button>
        : ['TALLIED', 'VERIFIED'].includes(election.status)
        ? confirmNext ? <div className="portal-notice">
          <p>Open a fresh Fabric election with the same candidates. Voters will need approval for the new round.</p>
          <div className="portal-actions">
            <button className="portal-button secondary" disabled={pending} onClick={() => setConfirmNext(false)}>Cancel</button>
            <button className="portal-button primary" disabled={pending} onClick={() => void run(async () => {
              onNextElection(await api.startNextElection(election.id));
            })}>{pending ? 'Opening election…' : 'Open next election'}</button>
          </div>
        </div> : <button className="portal-button primary" onClick={() => setConfirmNext(true)}>Start next election</button>
        : confirm ? <div className="portal-notice"><p>This closes voting in the application and starts tallying. Continue once voting is complete.</p>
          <div className="portal-actions"><button className="portal-button secondary" disabled={pending} onClick={() => setConfirm(false)}>Cancel</button>
            <button className="portal-button primary" disabled={pending || election.status !== 'VOTING' || election.accepted_ballot_count === 0} onClick={() => void run(async () => {
              await api.executeTally(election.id);
              setConfirm(false);
              setMessage('Tally completed. Open Results to see the totals.');
            })}>{pending ? 'Tallying…' : 'Confirm and tally'}</button></div></div>
        : <button className="portal-button primary" disabled={election.status !== 'VOTING' || election.accepted_ballot_count === 0} onClick={() => setConfirm(true)}>Close voting and tally</button>}
    </>}
  </section>;
}
