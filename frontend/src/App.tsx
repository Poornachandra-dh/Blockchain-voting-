import { useEffect, useState } from 'react';
import { ArrowRight, Building2, CircleCheck, ClipboardCheck, LockKeyhole, ShieldCheck, Vote } from 'lucide-react';
import { LoginPage } from './components/LoginPage';
import { VotingPortal } from './components/VotingPortal';
import { api, Election } from './services/api';
import { ElectionPanel } from './components/ElectionPanel';
import { LedgerPage } from './components/LedgerPage';
import { SimulationPage } from './components/SimulationPage';
import { EligibilityQueue, Registration } from './components/Eligibility';
import './portal.css';

export interface PortalUser { id: string; name: string; role: string }

const navigation = [
  ['landing', 'Overview'], ['simulation', 'Walkthrough'], ['voting', 'Ballot'], ['results', 'Results'],
  ['verifier', 'Verify receipt'], ['ledger', 'Ledger activity'], ['consortium', 'Election console'],
];

export function electionStatus(status: Election['status']) {
  if (status === 'VOTING') return 'Voting open';
  if (status === 'VERIFIED' || status === 'TALLIED') return 'Results published';
  if (status === 'CLOSED') return 'Voting closed';
  return status === 'REGISTRATION' ? 'Registration open' : 'Preparing election';
}

export function App() {
  const view = new URLSearchParams(window.location.search).get('view');
  if (view === 'presenter') {
    return <main className="portal presenter-window"><SimulationPage presenter /></main>;
  }
  return <ElectionApp initialPage={view === 'ledger' ? 'ledger' : 'landing'} />;
}

function ElectionApp({ initialPage }: { initialPage: string }) {
  const [page, setPage] = useState(initialPage);
  const [user, setUser] = useState<PortalUser | null>(null);
  const [elections, setElections] = useState<Election[]>([]);
  const [electionId, setElectionId] = useState('');
  const [error, setError] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [lookup, setLookup] = useState('');
  const [ledgerTx, setLedgerTx] = useState<string>();
  const [registrationAccountId, setRegistrationAccountId] = useState('');
  const [afterSignIn, setAfterSignIn] = useState('voting');
  const election = elections.find(item => item.id === electionId) ?? elections[0];

  useEffect(() => {
    api.logout();
    let active = true;
    async function refresh() {
      try {
        const data = await api.getElections();
        if (active) { setElections(data); setError(false); }
      } catch {
        if (active) setError(true);
      } finally {
        if (active) setLoaded(true);
      }
    }
    void refresh();
    const interval = window.setInterval(refresh, 5000);
    return () => { active = false; window.clearInterval(interval); };
  }, []);

  const authority = user?.role === 'authority' || user?.role === 'admin';
  const registrationOpen = election?.status === 'VOTING' || election?.status === 'REGISTRATION';
  const action = election?.status === 'VOTING'
    ? ['voting', user ? 'Open your ballot' : 'Sign in to vote']
    : ['results', 'View results'];

  function navigate(destination: string) {
    if (destination === 'voting' && !user) setAfterSignIn('voting');
    setPage(destination === 'voting' && !user ? 'login' : destination);
    if (destination === 'verifier') setLookup('');
    if (destination === 'ledger') setLedgerTx(undefined);
  }

  return (
    <div className="portal">
      <a className="portal-skip" href="#portal-main">Skip to content</a>
      <header className="portal-header">
        <div className="portal-header-inner">
          <button className="portal-brand" onClick={() => setPage('landing')}>
            <span className="portal-brand-icon"><ShieldCheck size={22} /></span>
            <span>Votecrest<small>PES College of Engineering</small></span>
          </button>
          <nav aria-label="Main navigation">
            {navigation.map(([id, label]) => <button key={id} aria-current={page === id || (page === 'login' && id === 'voting') ? 'page' : undefined} onClick={() => navigate(id)}>{label}</button>)}
          </nav>
          {user ? <button className="portal-button secondary" onClick={() => { api.logout(); setUser(null); setLookup(''); setPage('landing'); }}>Sign out</button>
            : <button className="portal-button secondary" onClick={() => { setAfterSignIn('voting'); setPage('login'); }}>Sign in <ArrowRight size={15} /></button>}
        </div>
      </header>

      <main id="portal-main" className="portal-main">
        {page === 'simulation' && <SimulationPage onOpenLedger={() => navigate('ledger')} />}
        {page === 'ledger' && <LedgerPage key={ledgerTx ?? 'latest'} transactionId={ledgerTx} />}
        {page !== 'simulation' && error && <p className="portal-notice" role="alert">The election service is unavailable. Check the backend connection.</p>}
        {page !== 'simulation' && !loaded && <p role="status">Loading elections…</p>}
        {page !== 'simulation' && loaded && !error && !election && <p className="portal-notice">No elections are available.</p>}
        {page !== 'simulation' && !!elections.length && elections.length > 1 && <label className="portal-switch">Election
          <select value={election?.id} onChange={event => { setElectionId(event.target.value); setLookup(''); }}>
            {elections.map(item => <option key={item.id} value={item.id}>{item.title} ({item.id})</option>)}
          </select>
        </label>}
        {page === 'landing' && <div className="portal-overview">
          <section className="portal-hero">
            <div className="portal-hero-copy">
              {election && <span className={'portal-status ' + (election.status === 'VOTING' ? 'open' : '')}><span />{electionStatus(election.status)}</span>}
              <h1>Campus elections</h1>
              <p>{election?.title ?? 'PES College of Engineering'}</p>
              <div className="portal-actions">
                {election && <button className="portal-button primary" onClick={() => navigate(authority ? 'consortium' : action[0])}>{authority ? 'Election console' : action[1]} <ArrowRight size={17} /></button>}
                {!user && registrationOpen && <button className="portal-button hero-secondary" onClick={() => setPage('register')}>Create voter account</button>}
                <button className="portal-button hero-secondary" onClick={() => navigate('verifier')}>Verify a receipt</button>
              </div>
            </div>
            <div className="portal-hero-art" aria-hidden="true">
              <div className="portal-art-ballot"><span><Vote size={41} strokeWidth={1.3} /></span><i /><i /><i /><CircleCheck className="portal-art-check" size={46} strokeWidth={1.5} /></div>
            </div>
          </section>
          <section className="portal-guide">
            <h2>How voting works</h2>
            <div className="portal-guide-grid">
              <article><Building2 /><h3>Sign in</h3><p>Use your voter account to request a credential for this election.</p></article>
              <article><LockKeyhole /><h3>Review and cast</h3><p>Choose one candidate. Your browser encrypts your ballot before sending it.</p></article>
              <article><ClipboardCheck /><h3>Check your receipt</h3><p>Save your receipt ID and look it up on the election bulletin board.</p></article>
            </div>
          </section>
        </div>}
        {page === 'login' && <LoginPage initialAccountId={registrationAccountId} onLoginSuccess={account => {
          setRegistrationAccountId('');
          setUser(account);
          setPage(['authority', 'admin'].includes(account.role) ? 'consortium' : afterSignIn);
        }} onCancel={() => setPage('landing')} onRegister={!user && registrationOpen ? () => setPage('register') : undefined} />}
        {page === 'register' && election && <Registration key={election.id} election={election} onSignIn={accountId => {
          setRegistrationAccountId(accountId ?? '');
          setAfterSignIn('voting');
          setPage('login');
        }} />}
        {election && page === 'consortium' && authority &&
          <EligibilityQueue key={election.id + ':' + user?.id} election={election} />}
        {election && page === 'voting' && <VotingPortal key={election.id + ':' + user?.id} election={election} currentUser={user} onRequireLogin={() => setPage('login')} onVerify={id => { setLookup(id); setPage('verifier'); }} onViewLedger={id => { setLedgerTx(id); setPage('ledger'); }} />}
        {election && ['results', 'verifier', 'consortium'].includes(page) &&
          <ElectionPanel key={election.id + ':' + page} election={election} mode={page} authority={authority} lookup={lookup}
            onNextElection={next => {
              setElections(items => items.some(item => item.id === next.id) ? items : [...items, next]);
              setElectionId(next.id);
              setLookup('');
            }} onSignIn={() => { setAfterSignIn('consortium'); setPage('login'); }} />}
      </main>
      <footer className="portal-footer"><span>Votecrest</span><span>PES College of Engineering, Mandya · Research demonstration</span></footer>
    </div>
  );
}

export default App;
