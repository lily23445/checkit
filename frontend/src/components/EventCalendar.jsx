import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { CalendarOff, Trash2 } from 'lucide-react'
import { api } from '../lib/api'
import { fmtDate } from '../lib/format'
import { Badge, Button, Card, Input, Select } from './ui'

const KINDS = [['strike', 'Strike / bandh'], ['weather', 'Rain / weather'], ['festival', 'Festival'], ['holiday', 'Holiday'], ['exam', 'Exams'], ['event', 'College event'], ['other', 'Other']]

export default function EventCalendar({ canEdit }) {
  const qc = useQueryClient()
  const cal = useQuery({ queryKey: ['calendar'], queryFn: () => api('/api/calendar') })
  const depts = useQuery({ queryKey: ['groups'], queryFn: () => api('/api/groups') })
  const deptOpts = [...new Set((depts.data || []).map(g => g.department).filter(Boolean))]
  const today = new Date().toISOString().slice(0, 10)
  const [f, setF] = useState({ kind: 'strike', title: '', start_date: today, end_date: today, department: '', effect: 'excuse_absences' })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const set = k => v => setF(x => ({ ...x, [k]: v?.target ? v.target.value : v }))
  const add = async () => {
    setBusy(true); setErr(null)
    try { await api('/api/calendar', { method: 'POST', body: { ...f, department: f.department || null } }); setF(x => ({ ...x, title: '' })); qc.invalidateQueries() }
    catch (e) { setErr(e.message) } finally { setBusy(false) }
  }
  const remove = async id => { if (!confirm('Remove this day from the calendar? Absences that day will count again.')) return; await api(`/api/calendar/${id}`, { method: 'DELETE' }); qc.invalidateQueries() }
  return (
    <Card title="Event calendar" subtitle="Strikes, rain days, festivals and holidays. Absences on these days are excused, so a day everyone missed isn't held against anyone or read as suspicious.">
      {canEdit && (
        <div className="mb-4 space-y-2 rounded-xl bg-zinc-50 p-3">
          <div className="flex flex-wrap items-center gap-2">
            <Select value={f.kind} onChange={set('kind')} options={KINDS.map(([value, label]) => ({ value, label }))} />
            <Input placeholder="What happened, e.g. Central Railway strike" value={f.title} onChange={set('title')} className="min-w-0 flex-1 basis-56" />
          </div>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <Input type="date" value={f.start_date} onChange={set('start_date')} aria-label="From" /> to
            <Input type="date" value={f.end_date} onChange={set('end_date')} aria-label="To" />
            <Select value={f.department} onChange={set('department')} options={[{ value: '', label: 'Whole institution' }, ...deptOpts.map(d => ({ value: d, label: `${d} only` }))]} />
            <Select value={f.effect} onChange={set('effect')} options={[{ value: 'excuse_absences', label: 'Classes ran: excuse absences' }, { value: 'no_classes', label: 'No classes: cancel them' }]} />
            <Button onClick={add} disabled={busy || !f.title.trim()}>{busy ? 'Saving and re-checking…' : 'Add to calendar'}</Button>
          </div>
          {err && <p role="alert" className="text-sm text-rose-700">{err}</p>}
        </div>
      )}
      <ul className="divide-y divide-zinc-100">
        {(cal.data || []).map(c => (
          <li key={c.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2 text-sm">
            <CalendarOff className="h-4 w-4 text-zinc-400" />
            <span className="font-medium">{c.title}</span>
            <Badge>{KINDS.find(k => k[0] === c.kind)?.[1] || c.kind}</Badge>
            <span className="text-zinc-500">{fmtDate(c.start_date)}{c.end_date !== c.start_date ? ` – ${fmtDate(c.end_date)}` : ''} · {c.department || 'whole institution'} · {c.effect === 'no_classes' ? `${c.cancelled_sessions} classes cancelled` : 'absences excused'}</span>
            {canEdit && <button type="button" onClick={() => remove(c.id)} className="ml-auto rounded p-1 text-zinc-400 hover:bg-zinc-100 hover:text-rose-600" aria-label={`Remove ${c.title}`}><Trash2 className="h-4 w-4" /></button>}
          </li>
        ))}
        {cal.data && !cal.data.length && <li className="py-3 text-sm text-zinc-500">No special days yet.</li>}
      </ul>
    </Card>
  )
}
