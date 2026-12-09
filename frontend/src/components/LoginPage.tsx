import { FormEvent, useEffect, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, LockKeyhole } from 'lucide-react';
import type { PortalUser } from '../App';
import { api } from '../services/api';

interface LoginPageProps {
  onLoginSuccess: (user: PortalUser) => void;
  onCancel: () => void;
  onRegister?: () => void;
  initialAccountId?: string;
}

export function LoginPage({ onLoginSuccess, onCancel, onRegister, initialAccountId = '' }: LoginPageProps) {
  const [id, setId] = useState(initialAccountId);
  const [password, setPassword] = useState('');
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const busy = useRef(false);
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy.current || !id.trim()) return;
    busy.current = true;
    const controller = new AbortController();
    request.current = controller;
    setPending(true);
    setError('');
    try {
      const account = await api.loginVoter(id.trim(), password, controller.signal);
      onLoginSuccess({ id: account.voter_id, name: account.full_name, role: account.role });
    } catch (cause) {
      if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : 'Sign-in failed. Try again.');
    } finally {
      busy.current = false;
      setPending(false);
    }
  }

  return (
    <section className="portal-panel portal-signin">
      <button className="portal-text-button" type="button" onClick={onCancel} disabled={pending}><ArrowLeft size={16} /> Overview</button>
      <span className="portal-tile"><LockKeyhole size={24} /></span>
      <h1>Sign in</h1>
      <p>Use the account ID shown after registration, including the CAMPUS- prefix for campus accounts.</p>
      <form onSubmit={submit} className="portal-form">
        <label>Account ID<input autoComplete="username" required value={id} onChange={event => setId(event.target.value)} disabled={pending} /></label>
        <label>Password<input type="password" autoComplete="current-password" required value={password} onChange={event => setPassword(event.target.value)} disabled={pending} /></label>
        {error && <p className="portal-notice danger" role="alert">{error}</p>}
        <button className="portal-button primary" disabled={pending}>{pending ? 'Signing in…' : 'Sign in'} <ArrowRight size={17} /></button>
      </form>
      {onRegister && <button className="portal-button secondary" onClick={onRegister} disabled={pending}>Create voter account</button>}
    </section>
  );
}
