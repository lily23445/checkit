import { ruleName } from '../lib/format'
import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { api } from '../lib/api'
import { fmtDate, fmtTime, fmtTimeS, SOURCE_NAMES } from '../lib/format'
import SessionMarks from '../components/SessionMarks'
import { Badge, Card, ErrorBox, PageHeader, SevBadge, Spinner, StatusBadge, StrengthBadge } from '../components/ui'

export default function SessionDetail() {
  const { sid } = useParams()
  const d = useQuery({ queryKey: ['session', sid], queryFn: () => api(`/api/sessions/${sid}/audit`), refetchInterval: 8000 })
  const cfg = useQuery({ queryKey: ['config'], queryFn: () => api('/api/setup/source-config'), staleTime: 60000 })
  if (d.isLoading) return <Spinner />
  if (d.error) return <ErrorBox error={d.error} />
  const { session: s, roster, events, flags, changes } = d.data
  const counts = roster.reduce((a, r) => ({ ...a, [r.status]: (a[r.status] || 0) + 1 }), {})
  return (
    <div>
      <PageHeader title={`${s.course_code} · ${s.course_name}`}
        sub={`${fmtDate(s.start_ts)} ${fmtTime(s.start_ts)}–${fmtTime(s.end_ts)} · ${s.room} (${s.building}) · ${s.capturer || 'no capturer'} · ${s.capture_mode}`}
        actions={<div className="flex gap-1.5">{Object.entries(counts).map(([k, v]) => <span key={k} className="flex items-center gap-1"><StatusBadge s={k} /><span className="text-sm tabular-nums">{v}</span></span>)}</div>} />
      {changes.length > 0 && <div className="mb-3 rounded-lg bg-sky-50 p-2 text-sm text-sky-800">Changes: {changes.map(c => `${c.type} ${c.payload?.note ? '— ' + c.payload.note : ''}`).join('; ')}</div>}
      {flags.length > 0 && (
        <Card title={`Irregularities in this session (${flags.length})`} className="mb-4">
          <ul className="space-y-1.5 text-sm">{flags.map(f => <li key={f.id} className="flex gap-2"><SevBadge s={f.severity} /><span className="text-sm font-medium">{ruleName(f.rule)}</span><span className="flex-1">{f.reason}</span><StatusBadge s={f.status} /></li>)}</ul>
        </Card>
      )}
      <Card title="When people marked" subtitle="Check-ins per minute across the class" className="mb-4">
        <SessionMarks events={events} session={s} earlyMin={cfg.data?.config?.early_minutes ?? 15} graceMin={cfg.data?.config?.grace_minutes ?? 10} />
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title={`Roster (${roster.length})`} pad={false}>
          <div className="max-h-[520px] overflow-y-auto">
            <table className="w-full text-sm">
              <thead className="sticky top-0 bg-zinc-50 text-left text-xs text-zinc-500"><tr><th className="px-3 py-2">Name</th><th>Status</th><th>Evidence</th><th>Signals</th></tr></thead>
              <tbody>{roster.map(r => (
                <tr key={r.person_id} className={'border-t border-zinc-100 ' + (r.flagged ? 'bg-amber-50' : '')}>
                  <td className="px-3 py-1.5"><Link to={`/people/${r.person_id}`} className="hover:underline">{r.name}</Link> <span className="text-[10px] text-zinc-400">{r.external_id}</span></td>
                  <td><StatusBadge s={r.status} /></td>
                  <td><StrengthBadge s={r.strength} /></td>
                  <td className="text-xs text-zinc-500">{r.sources.map(x => SOURCE_NAMES[x] || x).join('+')}{r.signals?.gate === true && ' · gate'}{r.signals?.network === true && ' · campus net'}{r.signals?.network === false && ' · off-net'}</td>
                </tr>))}</tbody>
            </table>
          </div>
        </Card>
        <Card title={`Raw capture log (${events.length})`} pad={false}>
          <div className="max-h-[520px] overflow-y-auto">
            <table className="w-full text-xs">
              <thead className="sticky top-0 bg-zinc-50 text-left text-zinc-500"><tr><th className="px-3 py-2">Time</th><th>Who</th><th>Source</th><th>Device</th><th>From</th><th>Result</th></tr></thead>
              <tbody>{events.map(e => (
                <tr key={e.id} className="border-t border-zinc-100">
                  <td className="px-3 py-1 tabular-nums">{fmtTimeS(e.ts)}</td><td>{e.name}</td><td>{SOURCE_NAMES[e.source] || e.source}</td>
                  <td className="font-mono">{e.device ? '…' + e.device.slice(-6) : '—'}</td>
                  <td>{e.ip || '—'} {e.on_campus_network === false && <Badge tone="amber">off-net</Badge>}{e.geo_distance_m > 1000 && <Badge tone="red">{(e.geo_distance_m / 1000).toFixed(1)} km</Badge>}</td>
                  <td>{e.accepted ? <Badge tone="green">ok</Badge> : <Badge tone="red">{e.reject_reason}</Badge>}</td>
                </tr>))}</tbody>
            </table>
          </div>
        </Card>
      </div>
    </div>
  )
}
