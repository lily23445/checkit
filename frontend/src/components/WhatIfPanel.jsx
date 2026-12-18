import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { FlaskConical } from 'lucide-react'
import { api } from '../lib/api'
import { ruleName } from '../lib/format'
import { Badge, Button, Card, Input, Select, cx } from './ui'

// Try threshold changes on recent real data before applying them. Nothing is saved until "Apply".
export default function WhatIfPanel({ rules }) {
  const qc = useQueryClient()
  const params = Object.entries(rules).flatMap(([id, r]) => Object.entries(r).filter(([k, v]) => k !== 'enabled' && typeof v === 'number').map(([k, v]) => ({ id, k, v })))
  const [draft, setDraft] = useState({})
  const [days, setDays] = useState('7')
  const [res, setRes] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const proposed = () => {
    const out = {}
    for (const [key, v] of Object.entries(draft)) {
      const [id, k] = key.split('.')
      if (v === '' || v == null) continue
      out[id] = { ...(out[id] || {}), [k]: Number(v) }
    }
    return { rules: out }
  }
  const run = async () => {
    setBusy(true); setErr(null)
    try { setRes(await api('/api/whatif', { method: 'POST', body: { config: proposed(), days: Number(days) } })) } catch (e) { setErr(e.message) } finally { setBusy(false) }
  }
  const apply = async () => {
    await api('/api/setup/source-config', { method: 'POST', body: { config: proposed() } })
    setDraft({}); setRes(null); qc.invalidateQueries({ queryKey: ['config'] })
  }
  const changed = Object.values(draft).some(v => v !== '' && v != null)
  return (
    <Card className="md:col-span-2" title="What-if: test a threshold before changing it" subtitle="Re-runs the checks on recent real days with your numbers and shows how many flags would change. Nothing is saved until you apply.">
      <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
        {params.map(({ id, k, v }) => (
          <label key={`${id}.${k}`} className="flex items-center justify-between gap-2 rounded-lg bg-zinc-50 px-2 py-1.5 text-xs">
            <span className="flex min-w-0 items-center gap-1.5"><Badge>{id}</Badge><span className="truncate text-zinc-600" title={ruleName(id)}>{k.replace(/_/g, ' ')}</span></span>
            <Input type="number" step="any" placeholder={`now ${v}`} value={draft[`${id}.${k}`] ?? ''} onChange={e => setDraft(d => ({ ...d, [`${id}.${k}`]: e.target.value }))} className="h-8 w-24" aria-label={`${id} ${k}`} />
          </label>
        ))}
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
        Test on the last <Select value={days} onChange={setDays} options={['3', '7', '14'].map(x => ({ value: x, label: `${x} days` }))} />
        <Button onClick={run} disabled={busy || !changed}><FlaskConical className="h-4 w-4" />{busy ? 'Re-running checks…' : 'Preview'}</Button>
        {res && changed && <Button variant="secondary" onClick={apply}>Apply these settings</Button>}
      </div>
      {err && <p role="alert" className="mt-2 text-sm text-rose-700">{err}</p>}
      {res && (
        <div className="mt-3">
          <p className="text-sm">Over {res.days} days ({res.from} to {res.to}): <b className="tabular-nums">{res.current_total}</b> flags now → <b className={cx('tabular-nums', res.proposed_total < res.current_total ? 'text-emerald-700' : res.proposed_total > res.current_total ? 'text-rose-700' : '')}>{res.proposed_total}</b> with your settings.</p>
          <div className="overflow-x-auto"><table className="keep-table mt-2 w-full text-sm">
            <thead className="text-left text-xs text-zinc-500"><tr><th className="py-1">Check</th><th>Now</th><th>Proposed</th><th>People affected</th></tr></thead>
            <tbody>{res.rules.filter(r => r.change !== 0).map(r => (
              <tr key={r.rule} className="border-t border-zinc-100"><td className="py-1">{ruleName(r.rule)}</td><td className="tabular-nums">{r.current}</td>
                <td className={cx('tabular-nums font-medium', r.change < 0 ? 'text-emerald-700' : 'text-rose-700')}>{r.proposed} ({r.change > 0 ? '+' : ''}{r.change})</td>
                <td className="tabular-nums">{r.people_current} → {r.people_proposed}</td></tr>))}
              {!res.rules.some(r => r.change !== 0) && <tr><td colSpan={4} className="py-2 text-zinc-500">No change on these days.</td></tr>}</tbody>
          </table></div>
        </div>
      )}
    </Card>
  )
}
