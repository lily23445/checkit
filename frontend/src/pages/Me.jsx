import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../lib/api'
import AttendanceView from '../components/AttendanceView'
import AttendancePlanner from '../components/AttendancePlanner'
import TimesheetCard from '../components/TimesheetCard'
import { useMode } from '../lib/auth'
import { Button, Card, ErrorBox, Input, PageHeader, Select, Spinner } from '../components/ui'

export default function Me() {
  const qc = useQueryClient()
  const d = useQuery({ queryKey: ['me'], queryFn: () => api('/api/me/attendance') })
  const org = useMode() === 'organization'
  // Colleges: the minimum-attendance planner. Companies: the shift timesheet (late marks, hours, LOP).
  const plan = useQuery({ queryKey: ['me', 'planner'], queryFn: () => api('/api/me/planner'), enabled: !org })
  const ts = useQuery({ queryKey: ['me', 'timesheet'], queryFn: () => api('/api/workforce/me'), enabled: org })
  if (d.isLoading) return <Spinner />
  if (d.error) return <ErrorBox error={d.error} />
  const appeal = async (flagId, text) => { await api(`/api/flags/${flagId}/note`, { method: 'POST', body: { text } }); qc.invalidateQueries({ queryKey: ['me'] }) }
  return (
    <div>
      {org ? <PageHeader title="My timesheet" sub="Your punches, hours, late marks and payable days this month, and the evidence behind every mark." />
        : <PageHeader title="My attendance" sub="Where you stand, what it takes to stay above the minimum, and the evidence behind every mark." />}
      {!org && plan.data && <div className="mb-4"><AttendancePlanner plan={plan.data} /></div>}
      {org && ts.data && <div className="mb-4"><TimesheetCard data={ts.data} /></div>}
      {(plan.error || ts.error) && <ErrorBox error={plan.error || ts.error} />}
      <AttendanceView data={d.data} subjectView onOverride={appeal} />
      <LeaveRequest org={org} onDone={() => qc.invalidateQueries({ queryKey: ['me'] })} exceptions={d.data.exceptions} />
    </div>
  )
}

function LeaveRequest({ org, onDone, exceptions }) {
  const [type, setType] = useState(org ? 'casual' : 'medical')
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')
  const [note, setNote] = useState('')
  const [msg, setMsg] = useState(null)
  const submit = async () => {
    try {
      await api('/api/exceptions', { method: 'POST', body: { type, start_ts: new Date(start).toISOString(), end_ts: new Date(end).toISOString(), note } })
      setMsg('Request sent for approval.'); onDone()
    } catch (e) { setMsg(e.message) }
  }
  return (
    <Card title={org ? 'Request leave / WFH / late permission' : 'Request leave / OD / late permission'} className="mt-4">
      <div className="flex flex-wrap items-center gap-2">
        <Select value={type} onChange={setType} options={org ? [{ value: 'casual', label: 'Casual leave' }, { value: 'sick', label: 'Sick leave' }, { value: 'earned', label: 'Earned leave' }, { value: 'comp_off', label: 'Comp-off' }, { value: 'wfh', label: 'Work from home' }, { value: 'od', label: 'Client visit (on duty)' }, { value: 'late_permitted', label: 'Late permission' }, { value: 'other', label: 'Other (unpaid)' }] : ['medical', 'od', 'sports', 'late_permitted', 'other']} />
        <Input type="datetime-local" value={start} onChange={e => setStart(e.target.value)} />
        <Input type="datetime-local" value={end} onChange={e => setEnd(e.target.value)} />
        <Input placeholder="Reason" value={note} onChange={e => setNote(e.target.value)} className="flex-1" />
        <Button onClick={submit} disabled={!start || !end}>Submit</Button>
      </div>
      {msg && <p className="mt-2 text-sm text-zinc-600">{msg}</p>}
      <ul className="mt-3 space-y-1 text-xs text-zinc-600">{exceptions.map(x => <li key={x.id}>{x.type} · {new Date(x.start_ts).toLocaleDateString()} → {new Date(x.end_ts).toLocaleDateString()} · <b>{x.status}</b> {x.note && `— ${x.note}`}</li>)}</ul>
    </Card>
  )
}
