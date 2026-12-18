import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Fingerprint } from 'lucide-react'
import { api } from '../lib/api'
import { fmtDateTime } from '../lib/format'
import { Button, Card, Input } from './ui'

// Staff view of a student's fingerprint/face lock, with an audited reset (new or lost phone).
export default function PasskeyAdmin({ pid }) {
  const q = useQuery({ queryKey: ['passkeys', pid], queryFn: () => api(`/api/people/${pid}/passkeys`), retry: false })
  const [reason, setReason] = useState('')
  const [msg, setMsg] = useState(null)
  if (q.error) return null
  const reset = async () => {
    try { const r = await api(`/api/people/${pid}/passkeys/reset`, { method: 'POST', body: { reason } }); setMsg({ ok: true, t: `Reset (${r.revoked} removed). They can register their new phone now.` }); setReason(''); q.refetch() }
    catch (e) { setMsg({ ok: false, t: e.message }) }
  }
  const list = q.data || []
  return (
    <Card className="mb-4" title={<span className="flex items-center gap-2"><Fingerprint className="h-4 w-4 text-brand-600" />Fingerprint / face lock</span>}>
      {list.length ? (
        <ul className="space-y-1 text-sm">{list.map(c => (
          <li key={c.id}>{c.label} · registered {fmtDateTime(c.created_at)} · last used {c.last_used_at ? fmtDateTime(c.last_used_at) : 'never'} <span className="text-xs text-zinc-500">({c.site})</span></li>))}</ul>
      ) : <p className="text-sm text-zinc-500">Not registered. Their check-ins are not confirmed by fingerprint or face.</p>}
      {list.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Input placeholder="Reason, e.g. new phone" value={reason} onChange={e => setReason(e.target.value)} className="min-w-0 flex-1 basis-48" />
          <Button variant="secondary" onClick={reset} disabled={!reason.trim()}>Reset</Button>
        </div>
      )}
      <p className="mt-2 text-xs text-zinc-500">Reset only after checking it's really them, ideally in person: whoever registers next controls this student's check-ins. Every reset is in the audit log.</p>
      {msg && <p role="status" className={msg.ok ? 'mt-2 text-sm text-emerald-700' : 'mt-2 text-sm text-rose-700'}>{msg.t}</p>}
    </Card>
  )
}
