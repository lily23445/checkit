import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../lib/api'
import { fmtDateTime } from '../lib/format'
import { Button, Card, PageHeader, Select, Spinner, StatusBadge } from '../components/ui'
import EventCalendar from '../components/EventCalendar'

export default function Exceptions() {
  const qc = useQueryClient()
  const [status, setStatus] = useState('pending')
  const d = useQuery({ queryKey: ['exceptions', status], queryFn: () => api(`/api/exceptions${status ? `?status=${status}` : ''}`) })
  const act = async (id, a) => { try { await api(`/api/exceptions/${id}/${a}`, { method: 'POST' }); qc.invalidateQueries() } catch (e) { alert(e.message) } }
  return (
    <div>
      <PageHeader title="Leave, OD & permissions" sub="Approved exceptions suppress matching signals and re-evaluate the affected days automatically."
        actions={<Select value={status} onChange={setStatus} options={[{ value: 'pending', label: 'Pending' }, { value: 'approved', label: 'Approved' }, { value: 'rejected', label: 'Rejected' }, { value: '', label: 'All' }]} />} />
      <div className="mb-4"><EventCalendar canEdit /></div>
      <h2 className="mb-2 text-sm font-semibold">Individual leave and OD</h2>
      {d.isLoading ? <Spinner /> : (
        <Card pad={false}>
          <table className="w-full text-sm">
            <thead className="bg-zinc-50 text-left text-xs text-zinc-500"><tr><th className="px-3 py-2">Person</th><th>Type</th><th>From</th><th>To</th><th>Note</th><th>Status</th><th></th></tr></thead>
            <tbody>{d.data.map(x => (
              <tr key={x.id} className="border-t border-zinc-100">
                <td className="px-3 py-1.5">{x.person}</td><td>{x.type}</td><td>{fmtDateTime(x.start_ts)}</td><td>{fmtDateTime(x.end_ts)}</td>
                <td className="text-xs text-zinc-500">{x.note}</td><td><StatusBadge s={x.status} /></td>
                <td className="space-x-1 pr-3 text-right">{x.status === 'pending' && <><Button size="sm" variant="success" onClick={() => act(x.id, 'approve')}>Approve</Button><Button size="sm" variant="secondary" onClick={() => act(x.id, 'reject')}>Reject</Button></>}</td>
              </tr>))}
              {!d.data.length && <tr><td colSpan={7} className="p-6 text-center text-zinc-500">Nothing {status}.</td></tr>}</tbody>
          </table>
        </Card>
      )}
    </div>
  )
}
