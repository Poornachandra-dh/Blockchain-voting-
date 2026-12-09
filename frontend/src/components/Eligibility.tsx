import { FormEvent, useEffect, useRef, useState } from 'react';
import { api, Election, EligibilityRequest } from '../services/api';

interface RegistrationProps {
  election: Election;
  onSignIn: (accountId?: string) => void;
}

export function Registration({ election, onSignIn }: RegistrationProps) {
  const [account, setAccount] = useState('');
  const [name, setName] = useState('');
  const [campusId, setCampusId] = useState('');
  const [password, setPassword] = useState('');
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const busy = useRef(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy.current) return;
    busy.current = true;
    setPending(true);
    setError('');
    try {
      const result = await api.registerApplication({
        election_id: election.id, campus_id: campusId.trim(), full_name: name.trim(), password,
      });
      setAccount(result.voter_id);
      setPassword('');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Registration failed.');
    } finally {
      setPending(false);
      busy.current = false;
    }
  }

  return <section className="portal-panel portal-signin">
    <p className="portal-context">{election.title}</p>
    <h1>{account ? 'Request submitted' : 'Create a voter account'}</h1>
    {account ? <>
      <p role="status">Your request is pending. Keep your account ID and sign in to check its status.</p>
      <div className="portal-receipt"><strong>Account ID</strong><code>{account}</code></div>
      <button className="portal-button primary" onClick={() => onSignIn(account)}>Sign in</button>
    </> : <>
      <p>An election administrator checks your campus ID before you can vote.</p>
      <form className="portal-form" onSubmit={submit}>
        <label>Full name<input required minLength={2} maxLength={120} autoComplete="name" value={name} onChange={event => setName(event.target.value)} disabled={pending} /></label>
        <label>Campus ID<input required minLength={3} maxLength={32} pattern="[A-Za-z0-9\-]+" autoComplete="off" value={campusId} onChange={event => setCampusId(event.target.value)} disabled={pending} /></label>
        <label>Password <small>(at least 12 characters)</small><input type="password" required minLength={12} maxLength={128} autoComplete="new-password" value={password} onChange={event => setPassword(event.target.value)} disabled={pending} /></label>
        {error && <p role="alert" className="portal-notice danger">{error}</p>}
        <button className="portal-button primary" disabled={pending}>{pending ? 'Submitting…' : 'Request voting access'}</button>
        <button className="portal-button secondary" type="button" onClick={() => onSignIn()}>Already have an account? Sign in</button>
      </form>
    </>}
  </section>;
}

export function EligibilityQueue({ election }: { election: Election }) {
  const [requests, setRequests] = useState<EligibilityRequest[] | null>(null);
  const [selected, setSelected] = useState<{ id: string; decision: 'approved' | 'rejected' } | null>(null);
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);
  const [revision, refresh] = useState(0);
  const busy = useRef(false);
  const open = election.status === 'VOTING' || election.status === 'REGISTRATION';

  useEffect(() => {
    let active = true;
    api.listApplications(election.id).then(data => {
      if (active) { setRequests(data); setError(''); }
    }).catch(cause => { if (active) setError(cause.message); });
    return () => { active = false; };
  }, [election.id, revision]);

  async function decide() {
    if (!selected || busy.current) return;
    busy.current = true;
    setPending(true);
    setError('');
    try {
      await api.decideApplication(election.id, selected.id, selected.decision);
      setSelected(null);
      refresh(value => value + 1);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not save the decision.');
    } finally {
      setPending(false);
      busy.current = false;
    }
  }

  return <section className="portal-queue" aria-label="Voter applications">
    <h2>Voter applications</h2>
    <p>Check each applicant’s campus ID against your institution’s voter roll before approving.</p>
    {election.status === 'VOTING' && <p>Voting is open. Decisions made now take effect for this election and are recorded with your account ID and time.</p>}
    <button className="portal-button secondary" disabled={pending} onClick={() => refresh(value => value + 1)}>Refresh requests</button>
    {error && <p className="portal-notice danger" role="alert">{error}</p>}
    {!requests && !error && <p role="status">Loading requests…</p>}
    {requests?.length === 0 && <p>No requests for this election.</p>}
    {requests?.map(request => <article key={request.voter_id} className="portal-application">
      <div><strong>{request.full_name}</strong><p>{request.voter_id} · {request.status}</p>
      {request.decided_at && <p>Reviewed by {request.decided_by} · {new Date(request.decided_at).toLocaleString()}</p>}</div>
      {request.status === 'pending' && open && (selected?.id === request.voter_id
        ? <div className="portal-actions">
            <button className="portal-button primary" disabled={pending} onClick={() => void decide()}>{selected.decision === 'approved' ? 'Confirm approval' : 'Confirm rejection'}</button>
            <button className="portal-button secondary" disabled={pending} onClick={() => setSelected(null)}>Cancel</button>
          </div>
        : <div className="portal-actions">
            <button className="portal-button primary" disabled={pending} onClick={() => setSelected({ id: request.voter_id, decision: 'approved' })}>Approve</button>
            <button className="portal-button secondary" disabled={pending} onClick={() => setSelected({ id: request.voter_id, decision: 'rejected' })}>Reject</button>
          </div>)}
    </article>)}
  </section>;
}
