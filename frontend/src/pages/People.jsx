import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import { Badge, Card, Input, PageHeader, Spinner } from '../components/ui'

export default function People() {
  const [q, setQ] = useState('')
  const d = useQuery({ queryKey: ['people', q], queryFn: () => api(`/api/people?q=${encodeURIComponent(q)}&limit=100`) })
  return (
    <div>
      <PageHeader title="People" sub="Per-person timeline, baseline, devices, cards, flags." actions={<Input placeholder="Search name or ID" value={q} onChange={e => setQ(e.target.value)} />} />
      {d.isLoading ? <Spinner /> : (
        <Card pad={false}>
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs text-slate-500"><tr><th className="px-3 py-2">Name</th><th>ID</th><th>Role</th><th>Dept</th><th>Group</th><th>Residence</th></tr></thead>
            <tbody>{d.data.map(p => (
              <tr key={p.id} className="border-t border-slate-100 hover:bg-slate-50">
                <td className="px-3 py-1.5"><Link className="font-medium hover:underline" to={`/people/${p.id}`}>{p.name}</Link></td>
                <td className="text-slate-500">{p.external_id}</td><td>{p.role}</td><td>{p.department}</td><td>{p.group_id}</td>
                <td>{p.residence === 'hostel' ? <Badge tone="violet">hostel</Badge> : 'day'}{p.is_minor && <Badge tone="amber" className="ml-1">minor</Badge>}</td>
              </tr>))}</tbody>
          </table>
        </Card>
      )}
    </div>
  )
}
