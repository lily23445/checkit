import { ruleName } from '../lib/format'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Download, Printer } from 'lucide-react'
import { api, download } from '../lib/api'
import { useAuth } from '../lib/auth'
import { Badge, Button, Card, PageHeader, Select, Spinner, Stat, cx } from '../components/ui'
import MonthlyWrapUp, { DailyDigest } from '../components/MonthlyWrapUp'

export default function Reports() {
  const s = useAuth()
  const [period, setPeriod] = useState('monthly')
  const [group, setGroup] = useState('')
  const [onlyBelow, setOnlyBelow] = useState(false)
  const groups = useQuery({ queryKey: ['groups'], queryFn: () => api('/api/groups') })
  const qs = `period=${period}${group ? `&group_id=${group}` : ''}`
  const att = useQuery({ queryKey: ['rep-att', qs], queryFn: () => api(`/api/reports/attendance?${qs}`) })
  const canFlags = ['reviewer', 'oversight', 'admin'].includes(s.user.role)
  const fl = useQuery({ queryKey: ['rep-flags', period], queryFn: () => api(`/api/reports/flags?period=${period}`), enabled: canFlags })
  const rows = (att.data?.rows || []).filter(r => !onlyBelow || r.below_threshold)
  return (
    <div>
      <PageHeader title="Reports" sub={att.data ? `${att.data.start} → ${att.data.end}` : ''}
        actions={<>
          <Select value={period} onChange={setPeriod} options={[{ value: 'weekly', label: 'Weekly' }, { value: 'monthly', label: 'Monthly' }]} />
          <Select value={group} onChange={setGroup} options={[{ value: '', label: 'All groups' }, ...(groups.data || []).map(g => ({ value: g.group_id, label: g.group_id }))]} />
          <Button variant="secondary" onClick={() => download(`/api/reports/attendance?${qs}&format=csv`, 'attendance.csv')}><Download className="h-4 w-4" />CSV</Button>
          {canFlags && <Button variant="secondary" onClick={() => download(`/api/reports/flags?period=${period}&format=csv`, 'irregularities.csv')}><Download className="h-4 w-4" />Irregularities CSV</Button>}
          <Button variant="secondary" onClick={() => window.print()}><Printer className="h-4 w-4" />PDF</Button>
        </>} />
      {canFlags && (
        <div className="mb-4 space-y-4 print:hidden">
          <MonthlyWrapUp isAdmin={s.user.role === 'admin'} />
          <DailyDigest isAdmin={s.user.role === 'admin'} />
        </div>
      )}
      {att.isLoading ? <Spinner /> : (
        <>
          <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat label="Overall attendance" value={`${att.data.overall_percent}%`} />
            <Stat label="People" value={att.data.people} />
            <Stat label={`Below ${att.data.threshold}%`} value={att.data.below_threshold} tone="red" />
            {fl.data && <Stat label="Irregularities raised" value={fl.data.total} sub={fl.data.by_rule.map(r => `${ruleName(r.rule)}: ${(r.open || 0) + (r.confirmed || 0) + (r.dismissed || 0)}`).slice(0, 6).join(' ')} />}
          </div>
          {fl.data && (
            <Card title="Irregularities by rule and outcome" className="mb-4" pad={false}>
              <table className="w-full text-sm"><thead className="bg-zinc-50 text-left text-xs text-zinc-500"><tr><th className="px-3 py-1.5">Rule</th><th>Open</th><th>Confirmed</th><th>Dismissed</th></tr></thead>
                <tbody>{fl.data.by_rule.map(r => <tr key={r.rule} className="border-t border-zinc-100"><td className="px-3 py-1">{ruleName(r.rule)}</td><td>{r.open || 0}</td><td>{r.confirmed || 0}</td><td>{r.dismissed || 0}</td></tr>)}</tbody></table>
            </Card>
          )}
          <Card title="Attendance summary" actions={<label className="flex items-center gap-1 text-xs"><input type="checkbox" checked={onlyBelow} onChange={e => setOnlyBelow(e.target.checked)} />only below threshold</label>} pad={false}>
            <table className="w-full text-sm">
              <thead className="bg-zinc-50 text-left text-xs text-zinc-500"><tr><th className="px-3 py-1.5">ID</th><th>Name</th><th>Group</th><th>Attended</th><th>%</th><th>Late</th><th>Excused</th><th>Weak-evidence</th></tr></thead>
              <tbody>{rows.slice(0, 600).map(r => (
                <tr key={r.person_id} className="border-t border-zinc-100">
                  <td className="px-3 py-1 text-xs text-zinc-500">{r.person_id}</td><td>{r.name}</td><td>{r.group}</td><td className="tabular-nums">{r.attended}/{r.sessions}</td>
                  <td className={cx('tabular-nums font-medium', r.below_threshold && 'text-rose-600')}>{r.percent}%</td><td>{r.late}</td><td>{r.excused}</td>
                  <td>{r.weak_evidence_marks ? <Badge tone="amber">{r.weak_evidence_marks}</Badge> : 0}</td>
                </tr>))}</tbody>
            </table>
          </Card>
        </>
      )}
    </div>
  )
}
