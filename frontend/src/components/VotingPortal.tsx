import { FormEvent, useRef, useState } from 'react';
import { ArrowRight, CircleCheck, Copy, LockKeyhole } from 'lucide-react';
import type { PortalUser } from '../App';
import { Election, BallotReceipt, api } from '../services/api';
import { ClientCrypto } from '../services/crypto';

interface VotingPortalProps {
  election: Election;
  currentUser: PortalUser | null;
  onRequireLogin: () => void;
  onVerify: (id: string) => void;
}

export function VotingPortal({ election, currentUser, onRequireLogin, onVerify }: VotingPortalProps) {
  const [choice, setChoice] = useState<number | null>(null);
  const [review, setReview] = useState(false);
  const [progress, setProgress] = useState('');
  const [receipt, setReceipt] = useState<BallotReceipt | null>(null);
  const [error, setError] = useState('');
  const [copyStatus, setCopyStatus] = useState('');
  const busy = useRef(false);
  const votingOpen = election.status === 'VOTING';

  function handleReview(event: FormEvent) {
    event.preventDefault();
    if (choice !== null && votingOpen) setReview(true);
  }

  async function cast() {
    if (busy.current || choice === null || !review || !votingOpen || !currentUser || receipt) return;
    busy.current = true;
    setError('');
    setProgress('Checking your election credential…');
    try {
      const secret = ClientCrypto.getElectionCredentialSecret(currentUser.id, election.id);
      const salt = ClientCrypto.generateRandomHex(32);
      const commitment = await ClientCrypto.createIdentityCommitment(secret, salt);
      const credential = await api.requestCredential(currentUser.id, election.id, commitment);
      setProgress('Encrypting your ballot and preparing proofs…');
      const payload = await ClientCrypto.generateBallotPayload(
        choice, election.candidates.length, secret, salt, election.id,
        election.public_key.n, credential.authority_signature,
      );
      setProgress('Waiting for ballot confirmation…');
      setReceipt(await api.submitBallot(payload));
      setChoice(null);
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : 'The ballot could not be confirmed.';
      setError(message.includes('already been issued a credential')
        ? 'A credential already exists for this account. Return to the browser and site address where you first registered for this election.'
        : message);
    } finally {
      busy.current = false;
      setProgress('');
    }
  }

  async function copyReceipt(id: string) {
    try {
      await navigator.clipboard.writeText(id);
      setCopyStatus('Receipt ID copied.');
    } catch {
      setCopyStatus('Select and copy the receipt ID below.');
    }
  }

  if (!currentUser) return <section className="portal-panel"><h1>Sign in to vote</h1><button className="portal-button primary" onClick={onRequireLogin}>Sign in</button></section>;

  if (receipt) {
    const onChain = receipt.endorsements.filter(value => value.endsWith(':ENDORSED_ON_CHAIN')).length >= 2;
    return (
      <section className="portal-panel portal-ballot">
        <span className="portal-tile"><CircleCheck size={26} /></span>
        <h1>{onChain ? 'Ballot confirmed' : 'Demo ballot recorded locally'}</h1>
        <p>{onChain ? 'Fabric confirmed your submission. Save this receipt to look up your ballot.' : 'The application issued a local receipt in demo mode.'}</p>
        <div className="portal-receipt"><strong>Receipt ID</strong><code>{receipt.tx_id}</code></div>
        <div className="portal-actions">
          <button className="portal-button secondary" onClick={() => void copyReceipt(receipt.tx_id)}><Copy size={16} /> Copy receipt ID</button>
          <button className="portal-button primary" onClick={() => onVerify(receipt.tx_id)}>Verify inclusion <ArrowRight size={16} /></button>
        </div>
        <p role="status">{copyStatus}</p>
        <details><summary>Receipt details</summary><dl className="portal-proof">
          <dt>Election ID</dt><dd>{receipt.election_id}</dd>
          <dt>Nullifier</dt><dd>{receipt.nullifier}</dd>
          <dt>Merkle root at submission</dt><dd>{receipt.merkle_root}</dd>
        </dl></details>
      </section>
    );
  }

  return (
    <section className="portal-panel portal-ballot" aria-busy={Boolean(progress)}>
      <p className="portal-context">{election.title} · {currentUser.name}</p>
      <h1>{review ? 'Review your ballot' : 'Your ballot'}</h1>
      {!votingOpen && <p className="portal-notice" role="status">Ballot submission is currently unavailable.</p>}
      {error && <p className="portal-notice danger" role="alert">{error}</p>}
      {review && choice !== null ? <>
        <p>You selected</p>
        <div className="portal-choice selected"><strong>{election.candidates[choice]?.name}</strong><span>{election.candidates[choice]?.party}</span></div>
        {progress && <p className="portal-notice" role="status">{progress}</p>}
        <div className="portal-actions">
          <button className="portal-button secondary" onClick={() => { setReview(false); setError(''); }} disabled={Boolean(progress)}>Change selection</button>
          <button className="portal-button primary" onClick={() => void cast()} disabled={Boolean(progress) || !votingOpen}><LockKeyhole size={16} /> Cast encrypted ballot</button>
        </div>
      </> : <form className="portal-form" onSubmit={handleReview}>
        <fieldset disabled={!votingOpen}>
          <legend>Choose one candidate.</legend>
          {election.candidates.map((candidate, index) => (
            <label key={candidate.id} className={'portal-choice' + (choice === index ? ' selected' : '')}>
              <input type="radio" name="candidate" checked={choice === index} onChange={() => setChoice(index)} />
              <span><strong>{candidate.name}</strong><small>{candidate.party}</small></span>
            </label>
          ))}
        </fieldset>
        <button className="portal-button primary" disabled={choice === null || !votingOpen}>Review ballot <ArrowRight size={16} /></button>
      </form>}
    </section>
  );
}
