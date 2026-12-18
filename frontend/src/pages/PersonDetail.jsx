import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useParams } from 'react-router-dom'
import { api } from '../lib/api'
import { fmtDateTime } from '../lib/format'
import AttendanceView from '../components/AttendanceView'
import AttendancePlanner from '../components/AttendancePlanner'
import TimesheetCard from '../components/TimesheetCard'
import { useMode } from '../lib/auth'
import PasskeyAdmin from '../components/PasskeyAdmin'
import { Badge, Card, ErrorBox, PageHeader, Spinner } from '../components/ui'

export default function PersonDetail() {
  const { pid } = useParams()
  const qc = useQueryClient()
  const d = useQuery({ queryKey: ['person', pid], queryFn: () => api(`/api/people/${pid}/attendance`) })
  const org = useMode() === 'organization'
  const plan = useQuery({ queryKey: ['person', pid, 'planner'], queryFn: () => api(`/api/people/${pid}/planner`), retry: false, enabled: !org })
  const ts = useQuery({ queryKey: ['person', pid, 'timesheet'], queryFn: () => api(`/api/workforce/people/${pid}`), retry: false, enabled: org })
  if (d.isLoading) return <Spinner />
  if (d.error) return <ErrorBox error={d.error} />
  const x = d.data
  const p = x.person
  const override = async (sid, status) => {
    const note = prompt(`Reason for marking ${status}? (recorded in the audit log)`)
    if (note === null) return
    try { await api(`/api/records/${pid}/${sid}/override`, { method: 'POST', body: { status, note } }); qc.invalidateQueries({ queryKey: ['person', pid] }) }
    catch (e) { alert(e.message) }
  }
  return (
    <div>
      <PageHeader title={p.name} sub={`${p.external_id} · ${p.role} · ${p.department || ''} ${p.group_id || ''}`}
        actions={<>{p.residence === 'hostel' && <Badge tone="violet">hostel resident</Badge>}{p.is_minor && <Badge tone="amber">minor — guardian consent {p.guardian_consent ? 'on file' : 'missing'}</Badge>}</>} />
      {!org && plan.data?.courses?.length > 0 && <div className="mb-4"><AttendancePlanner plan={plan.data} title="Defaulter outlook" /></div>}
      {org && ts.data?.row && <div className="mb-4"><TimesheetCard data={ts.data} title="Timesheet" /></div>}
      {x.person?.role === 'student' || x.person?.role === 'employee' ? <PasskeyAdmin pid={pid} /> : null}
      <AttendanceView data={x} onOverride={override} />
      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card title="Registered devices">
          <ul className="space-y-1 text-xs">{x.devices.map(dv => <li key={dv.device_fp + dv.bound_at}><span className="font-mono">…{dv.device_fp.slice(-8)}</span> <Badge>{dv.reason}</Badge> {dv.unbound_at ? <span className="text-zinc-400">until {fmtDateTime(dv.unbound_at)}</span> : <Badge tone="green">active</Badge>}</li>)}</ul>
        </Card>
        <Card title="ID cards">
          <ul className="space-y-1 text-xs">{x.cards.map(c => <li key={c.card_id}><span className="font-mono">{c.card_id}</span> {c.revoked_reason ? <Badge tone="red">{c.revoked_reason}</Badge> : <Badge tone="green">active</Badge>}</li>)}</ul>
        </Card>
        <Card title="Recent gate scans">
          <ul className="max-h-48 space-y-0.5 overflow-y-auto text-xs">{x.recent_entries.map((e, i) => <li key={i}>{fmtDateTime(e.ts)} · {e.gate} · {e.direction}</li>)}</ul>
        </Card>
      </div>
    </div>
  )
}
