import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import { fmtTime, L } from '../lib/format'
import { useMode } from '../lib/auth'
import { Badge, Card, ErrorBox, Input, PageHeader, Spinner, StatusBadge } from '../components/ui'

const today = () => new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' })

export default function Sessions() {
  const mode = useMode()
  const [day, setDay] = useState(today())
  const d = useQuery({ queryKey: ['sessions', day], queryFn: () => api(`/api/sessions?day=${day}`), refetchInterval: 10000 })
  return (
    <div>
      <PageHeader title={L(mode, 'sessions')} sub="Per-session audit: who marked, when, from where, with what evidence."
        actions={<Input type="date" value={day} onChange={e => setDay(e.target.value)} />} />
      <ErrorBox error={d.error} />
      {d.isLoading ? <Spinner /> : (
        <Card pad={false}>
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs text-slate-500"><tr>
              <th className="px-3 py-2">Time</th><th>{L(mode, 'session')}</th><th>{L(mode, 'group')}</th><th>Room</th><th>{L(mode, 'capturer')}</th><th>Mode</th><th>Present / absent</th><th>Open flags</th><th>Status</th></tr></thead>
            <tbody>
              {d.data.map(s => (
                <tr key={s.id} className="border-t border-slate-100 hover:bg-slate-50">
                  <td className="px-3 py-2 tabular-nums">{fmtTime(s.start_ts)}–{fmtTime(s.end_ts)}</td>
                  <td><Link className="font-medium hover:underline" to={`/sessions/${s.id}`}>{s.course_code}</Link> <span className="text-slate-500">{s.course_name}</span></td>
                  <td>{s.group_id}</td><td>{s.room}</td><td className="text-slate-600">{s.capturer}</td>
                  <td><Badge>{s.capture_mode}</Badge></td>
                  <td className="tabular-nums">{(s.counts.present || 0) + (s.counts.late || 0) + (s.counts.disputed || 0)} / {s.counts.absent || 0}</td>
                  <td>{s.open_flags ? <Badge tone="amber">{s.open_flags}</Badge> : '—'}</td>
                  <td><StatusBadge s={s.status} /></td>
                </tr>
              ))}
              {!d.data.length && <tr><td colSpan={9} className="p-6 text-center text-slate-500">No sessions on this day.</td></tr>}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  )
}
