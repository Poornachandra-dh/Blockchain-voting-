import { useEffect, useState } from 'react';
import { ArrowLeft, ArrowRight, BadgeCheck, Blocks, Building2, Check, ClipboardCheck, Database, ExternalLink, KeyRound, Layers, LockKeyhole, Maximize, Minimize, RotateCcw, ShieldCheck, Vote } from 'lucide-react';

const steps = [
  {
    title: 'Open the election', icon: Building2, owner: 'Election console → Fabric',
    intro: 'The administrator opens an election with a fresh ID. Votecrest gives the app and Fabric the same public keys before opening the ballot.',
    checks: [
      ['Election ID', 'Defines which candidates, credentials, and ballots belong to this round.'],
      ['Paillier public key', 'Lets the browser encrypt a choice and lets the tally service add encrypted votes.'],
      ['Issuer public key', 'Lets peers verify that a voting credential was signed by the election issuer.'],
    ],
    outcome: 'Fabric records an active election under the new ID.',
  },
  {
    title: 'Approve the voter', icon: BadgeCheck, owner: 'Voter → Election administrator',
    intro: 'The voter creates a campus account and asks to join this election. The administrator checks the campus ID against the voter roll and approves the request.',
    checks: [
      ['Registration', 'The voter can sign in and see a pending request.'],
      ['Approval', 'The backend records the election, reviewer, and decision time.'],
      ['Eligibility', 'The backend checks this election’s approval again before issuing a voting credential.'],
    ],
    outcome: 'The voter can request a credential for this election.',
  },
  {
    title: 'Issue a credential', icon: KeyRound, owner: 'Browser → Credential issuer',
    intro: 'The browser keeps a voter secret for this election and sends the corresponding public key. The issuer signs the election ID and that public key.',
    checks: [
      ['One credential per election', 'The backend enforces one issuance record per approved account and election.'],
      ['Retries', 'The browser can request the existing credential with the same key.'],
      ['Privacy', 'The issuer can link the account to the credential public key. The choice remains encrypted.'],
    ],
    outcome: 'The browser now holds a credential that Fabric can verify.',
  },
  {
    title: 'Prepare the ballot', icon: LockKeyhole, owner: 'Voter’s browser',
    intro: 'Choose a sample candidate. The browser turns the choice into a one-hot vector, encrypts its entries, and prepares the proofs.',
    checks: [
      ['Selection proof', 'Demonstrates that the encrypted entries are bits and sum to one.'],
      ['Credential binding', 'Links the election nullifier to the credential secret and binds the proof to the encrypted ballot.'],
      ['Nullifier', 'The same credential secret produces the same one-use voting code for this election.'],
    ],
    outcome: 'The gateway receives ciphertexts, proofs, and the nullifier.',
  },
  {
    title: 'Endorse the proposal', icon: ShieldCheck, owner: 'Gateway → Fabric peers',
    intro: 'The gateway checks the ballot and sends a proposal to Fabric. Endorsing peers run the chaincode checks against their view of election state.',
    checks: [
      ['Eligibility evidence', 'Verify the issuer signature and proof connecting the credential, nullifier, and encrypted ballot.'],
      ['Ballot rules', 'Check that the election is active, the ballot is valid, and the nullifier is unspent.'],
      ['Endorsement policy', 'Two of the three organizations must sign matching transaction results.'],
    ],
    outcome: 'The endorsed transaction can go to the orderer.',
  },
  {
    title: 'Order and commit', icon: Blocks, owner: 'Orderer → Fabric peers',
    intro: 'The orderer groups endorsed transactions into blocks. The peers check each transaction before applying its changes to their local state.',
    checks: [
      ['Ordering', 'The orderer assigns the transaction a position in the channel history.'],
      ['Validation', 'Peers check the endorsements and whether state read during endorsement has changed.'],
      ['Storage', 'Peers store the block. CouchDB reflects the latest state after valid transactions are applied.'],
    ],
    outcome: 'One valid transaction records the ballot and spends the nullifier together.',
  },
  {
    title: 'Check the receipt', icon: ClipboardCheck, owner: 'Voter → Bulletin board',
    intro: 'The voter saves the Votecrest receipt ID, then uses it to find the encrypted ballot record on the bulletin board.',
    checks: [
      ['Votecrest receipt ID', 'Finds the ballot record on the application’s bulletin board.'],
      ['Merkle root', 'The verifier recomputes a fingerprint from the bulletin board entries to check inclusion.'],
      ['Fabric transaction ID', 'The ledger link opens the actual block when the peer returned a transaction ID.'],
    ],
    outcome: 'The voter can check inclusion. The receipt does not establish which candidate the browser encrypted.',
  },
  {
    title: 'Publish and verify totals', icon: Database, owner: 'Tally service → Fabric → Verifier',
    intro: 'Votecrest aggregates encrypted choices candidate by candidate. The backend decrypts the totals and publishes a proof for each one.',
    checks: [
      ['FinalizeTally', 'Fabric stores the totals and Merkle root and marks the election tallied.'],
      ['Independent tally check', 'The verifier recomputes encrypted aggregates from a peer’s ballot records and checks the published decryption proofs.'],
      ['Trust assumption', 'The verifier needs the complete ballot set. The demo backend holds the tally-key shares.'],
    ],
    outcome: 'An auditor can check the published totals against the supplied encrypted ballots.',
  },
] as const;

const candidates = ['Candidate A', 'Candidate B'];
const blockHashes = ['d721…5ea8', 'b942…aec7'];

export function SimulationPage({ onOpenLedger, presenter = false }: {
  onOpenLedger?: () => void;
  presenter?: boolean;
}) {
  const [index, setIndex] = useState(0);
  const [choice, setChoice] = useState(0);
  const [showRetry, setShowRetry] = useState(false);
  const step = steps[index];
  const StepIcon = step.icon;
  const [fullscreen, setFullscreen] = useState(false);
  const [fullscreenHint, setFullscreenHint] = useState('');

  useEffect(() => {
    if (!presenter) return;
    function handleKey(event: KeyboardEvent) {
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || event.defaultPrevented ||
          (event.target instanceof HTMLElement && event.target.closest('input, textarea, select, [contenteditable]'))) return;
      if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
        event.preventDefault();
        const delta = event.key === 'ArrowRight' ? 1 : -1;
        setIndex(current => Math.max(0, Math.min(steps.length - 1, current + delta)));
      }
    }
    function trackFullscreen() {
      setFullscreen(Boolean(document.fullscreenElement));
    }
    window.addEventListener('keydown', handleKey);
    document.addEventListener('fullscreenchange', trackFullscreen);
    trackFullscreen();
    return () => {
      window.removeEventListener('keydown', handleKey);
      document.removeEventListener('fullscreenchange', trackFullscreen);
    };
  }, [presenter]);

  async function toggleFullscreen() {
    try {
      setFullscreenHint('');
      if (document.fullscreenElement) await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
    } catch {
      setFullscreenHint('Use your browser’s fullscreen command.');
    }
  }


  return (
    <div className={presenter ? "sim sim-presenter" : "sim"}>
      <header className="sim-header">
        <div>
          <p className="sim-label">Interactive simulation</p>
          <h1>Follow a vote</h1>
          <p>Walk through a sample election from registration to the published tally.</p>
        </div>
        <div className="portal-actions">
          {presenter ? <>
            <a className="portal-button hero-secondary" href="?view=ledger" target="_blank" rel="noopener noreferrer"><Blocks size={17} /> Open live ledger</a>
            <button className="portal-button hero-secondary" onClick={() => void toggleFullscreen()}>
              {fullscreen ? <Minimize size={17} /> : <Maximize size={17} />} {fullscreen ? 'Exit fullscreen' : 'Fullscreen'}
            </button>
          </> : <>
            <button className="portal-button hero-secondary" onClick={onOpenLedger}><Blocks size={17} /> Open live ledger</button>
            <a className="portal-button hero-secondary" href="?view=presenter" target="_blank" rel="noopener noreferrer"><ExternalLink size={16} /> Open presenter view</a>
          </>}
        </div>
      </header>

      {presenter && <p className="sim-presenter-hint">
        Use <kbd>←</kbd> and <kbd>→</kbd> to change steps. The diagram uses sample data.
        {fullscreenHint && <span role="status"> {fullscreenHint}</span>}
      </p>}
      <div className="sim-layout">
        <nav className="sim-nav" aria-label="Simulation steps">
          <ol>{steps.map((item, number) => <li key={item.title}>
            <button aria-current={number === index ? 'step' : undefined} onClick={() => setIndex(number)}>
              <span>{number < index ? <Check size={13} /> : number + 1}</span>{item.title}
            </button>
          </li>)}</ol>
          <button className="portal-text-button sim-replay" onClick={() => { setIndex(0); setChoice(0); setShowRetry(false); }}>
            <RotateCcw size={15} /> Restart walkthrough
          </button>
        </nav>

        <section className="sim-stage" aria-labelledby="simulation-stage">
          <div className="sim-stage-header">
            <span className="portal-tile"><StepIcon size={23} /></span>
            <div>
              <p className="sim-stage-owner">{step.owner}</p>
              <h2 id="simulation-stage" aria-live="polite">{step.title}</h2>
            </div>
            <span className="sim-step-count">Step {index + 1} of {steps.length}</span>
          </div>
          <div key={index} className="sim-step-content">
          <p className="sim-intro">{step.intro}</p>
          {index < 3 && <div className="sim-example sim-diagram">
            <div><small>{['Administrator', 'Campus account', 'Voter browser'][index]}</small>
              <strong>{['Open sample election', 'Request voting access', 'Send voter public key'][index]}</strong></div>
            <ArrowRight size={18} aria-hidden="true" />
            <div><small>{['Fabric', 'Election administrator', 'Credential issuer'][index]}</small>
              <strong>{['Election active', 'Approval recorded', 'Election credential signed'][index]}</strong></div>
          </div>}
          {index === 3 && <div className="sim-example">
            <fieldset className="sim-choice">
              <legend>Sample selection</legend>
              {candidates.map((name, candidate) => <label key={name}>
                <input type="radio" name="sim-candidate" checked={choice === candidate} onChange={() => setChoice(candidate)} /> {name}
              </label>)}
            </fieldset>
            <div className="sim-diagram">
              <div><small>In the browser</small><strong>[{choice === 0 ? '1, 0' : '0, 1'}]</strong></div>
              <ArrowRight size={18} aria-hidden="true" />
              <div><small>On submission</small><strong>Two ciphertexts + proofs</strong></div>
            </div>
          </div>}
          {index === 4 && <div className="sim-example sim-peers" aria-label="Example peer endorsements">
            {['Org 1', 'Org 2', 'Org 3'].map((org, number) => <div key={org}>
              <strong>{org}</strong><small>{number < 2 ? 'Endorsed' : 'Unused in this submission'}</small>
            </div>)}
          </div>}
          {index === 5 && <div className="sim-example">
            <div className="sim-diagram">
              <div><small>Block 41 · hash</small><code>{blockHashes[0]}</code></div>
              <ArrowRight size={18} aria-hidden="true" />
              <div><small>Block 42 · previous hash</small><code>{blockHashes[0]}</code><small>Block 42 · hash</small><code>{blockHashes[1]}</code></div>
            </div>
            <p>These sample hashes illustrate the link between adjacent blocks.</p>
            <button className="portal-button secondary" aria-expanded={showRetry} onClick={() => setShowRetry(!showRetry)}>Show what happens if the voter tries again</button>
            {showRetry && <p className="sim-retry" role="status">The nullifier is already spent, so the second ballot cannot update election state. If two proposals overlap, Fabric’s validation allows at most one of them to spend it.</p>}
          </div>}
          {index === 6 && <div className="sim-example sim-diagram">
            <div><small>Sample app receipt</small><code>tx-demo-receipt</code></div>
            <ArrowRight size={18} aria-hidden="true" />
            <div><small>Bulletin board check</small><strong>Encrypted ballot included</strong></div>
          </div>}
          {index === 7 && <div className="sim-example sim-diagram">
            <div><small>Sample encrypted ballots</small><strong>3 ballots</strong></div>
            <Layers size={18} aria-hidden="true" />
            <div><small>Published sample totals</small>
              {candidates.map((name, candidate) => <strong key={name}>{name} · {choice === candidate ? 2 : 1}</strong>)}
            </div>
          </div>}
          <dl className="sim-checks">
            {step.checks.map(([title, detail]) => <div key={title}><dt>{title}</dt><dd>{detail}</dd></div>)}
          </dl>
          <div className="sim-outcome"><Vote size={19} aria-hidden="true" /><p>{step.outcome}</p></div>
          </div>
          <div className="sim-controls">
            <button className="portal-button secondary" disabled={index === 0} onClick={() => setIndex(index - 1)}><ArrowLeft size={16} /> Back</button>
            {index < steps.length - 1
              ? <button className="portal-button primary" onClick={() => setIndex(index + 1)}>Next step <ArrowRight size={16} /></button>
              : presenter
              ? <a className="portal-button primary" href="?view=ledger" target="_blank" rel="noopener noreferrer">Inspect live blocks <ArrowRight size={16} /></a>
              : <button className="portal-button primary" onClick={onOpenLedger}>Inspect live blocks <ArrowRight size={16} /></button>}
          </div>
        </section>
      </div>
    </div>
  );
}
