import { FormEvent, useEffect, useState } from 'react';
import { ArrowLeft, ArrowRight, Blocks, RefreshCw } from 'lucide-react';
import { api, LedgerBlock, LedgerChannel } from '../services/api';

export function LedgerPage({ transactionId }: { transactionId?: string }) {
  const [channel, setChannel] = useState<LedgerChannel | null>(null);
  const [block, setBlock] = useState<LedgerBlock | null>(null);
  const [input, setInput] = useState('');
  const [pending, setPending] = useState(true);
  const [error, setError] = useState('');
  const [query, setQuery] = useState<{ number?: number; transactionId?: string }>({ transactionId });

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      setPending(true);
      setError('');
      setBlock(null);
      try {
        const current = await api.ledgerChannel(controller.signal);
        setChannel(current);
        if (!current.height) return;
        if (query.transactionId) {
          const containingBlock = await api.ledgerTransaction(query.transactionId, controller.signal);
          setInput(String(containingBlock.number));
          setBlock(containingBlock);
          return;
        }
        const number = query.number ?? current.height - 1;
        setInput(String(number));
        if (number >= current.height) throw new Error('This block is above the current ledger height.');
        setBlock(await api.ledgerBlock(number, controller.signal));
      } catch (cause) {
        if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : 'Could not read the Fabric ledger.');
      } finally {
        if (!controller.signal.aborted) setPending(false);
      }
    }
    void load();
    return () => controller.abort();
  }, [query]);

  function inspect(event: FormEvent) {
    event.preventDefault();
    if (input && Number.isSafeInteger(Number(input)) && Number(input) >= 0) {
      setQuery({ number: Number(input) });
    }
  }

  return <section className="portal-panel portal-ledger">
    <span className="portal-tile"><Blocks size={24} /></span>
    <h1>Ledger activity</h1>
    <p>Inspect transactions and validation codes reported by the Fabric peer.</p>
    {channel && <div className="portal-ledger-meta">
      <div><small>Channel</small><strong>{channel.channel}</strong></div>
      <div><small>Channel blocks</small><strong>{channel.height.toLocaleString()}</strong></div>
      <div><small>Latest block</small><strong>{channel.height ? channel.height - 1 : '—'}</strong></div>
    </div>}
    <form className="portal-actions portal-ledger-form" onSubmit={inspect}>
      <label>Block number<input required type="number" value={input} min={0}
        max={channel?.height ? channel.height - 1 : undefined} onChange={event => setInput(event.target.value)} /></label>
      <button className="portal-button primary" disabled={pending}>Inspect block</button>
      <button className="portal-button secondary" type="button" onClick={() => setQuery({})} disabled={pending}><RefreshCw size={15} /> Latest block</button>
    </form>
    {pending && <p role="status">Reading the Fabric peer…</p>}
    {error && <p className="portal-notice danger" role="alert">{error}</p>}
    {channel?.height === 0 && <p>The peer reports no blocks for this channel.</p>}
    {block && <>
      <div className="portal-ledger-toolbar">
        <h2>Block {block.number} <small>{block.transactions.length} {block.transactions.length === 1 ? 'transaction' : 'transactions'}</small></h2>
        <div className="portal-actions">
          <button className="portal-button secondary" onClick={() => setQuery({ number: block.number - 1 })} disabled={block.number === 0}><ArrowLeft size={15} /> Previous</button>
          <button className="portal-button secondary" onClick={() => setQuery({ number: block.number + 1 })} disabled={block.number + 1 >= (channel?.height ?? 0)}>Next <ArrowRight size={15} /></button>
        </div>
      </div>
      <dl className="portal-proof">
        <dt>This block’s hash</dt><dd>{block.block_hash}</dd>
        <dt>Previous block hash</dt><dd>{block.previous_hash || 'Genesis block'}</dd>
        <dt>Transaction data hash</dt><dd>{block.data_hash || 'Unavailable'}</dd>
      </dl>
      <div className="portal-ledger-transactions">{block.transactions.map((transaction, index) => {
        const code = transaction.validation_code;
        const label = code === null || code === 254 ? 'Validation unavailable' : code === 0 ? 'Valid' : 'Invalid (code ' + code + ')';
        return <details className="portal-receipt" key={index} open={query.transactionId === transaction.id ? true : undefined}>
          <summary>{transaction.type} <span className={code === 0 ? 'portal-ledger-valid' : ''}>{label}</span></summary>
          <dl className="portal-proof">
            <dt>Fabric transaction ID</dt><dd>{transaction.id || 'Unavailable'}</dd>
            <dt>Endorsing organizations</dt><dd>{transaction.endorsers.join(', ') || 'Unavailable'}</dd>
            {transaction.timestamp && <><dt>Transaction timestamp</dt><dd><time dateTime={transaction.timestamp}>{new Date(transaction.timestamp).toLocaleString()}</time></dd></>}
          </dl>
        </details>;
      })}</div>
    </>}
  </section>;
}
