import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { UserX } from 'lucide-react'
import { api } from '../lib/api'
import { Badge, Button, Card, SevBadge, Spinner } from './ui'

const KIND = { same_name: 'Same name, same class', shared_card: 'One card, several people', shared_device: 'One phone, several people', ghost: 'Possible ghost', similar_roll: 'Near-duplicate roll no.' }

export default function IdentityCheck() {
  const [run, setRun] = useState(false)
  const q = useQuery({ queryKey: ['identity-check'], queryFn: () => api('/api/identity-check'), enabled: run })
  return (
    <Card className="md:col-span-2" title="Duplicate & ghost identities" subtitle="Roster entries that may be the same person, and people marked present who never produced evidence of their own.">
      {!run ? <Button variant="secondary" onClick={() => setRun(true)}><UserX className="h-4 w-4" />Check the roster</Button>
        : q.isLoading ? <Spinner label="Checking the roster…" />
        : q.error ? <p className="text-sm text-rose-700">{q.error.message}</p>
        : (
          <div>
            <p className="text-sm">{q.data.findings.length ? `${q.data.findings.length} thing(s) to check` : 'Nothing suspicious'} among {q.data.checked_people} active people (last {q.data.days} days).</p>
            <ul className="mt-2 divide-y divide-zinc-100">{q.data.findings.map((f, i) => (
              <li key={i} className="py-2 text-sm">
                <div className="flex flex-wrap items-center gap-2"><SevBadge s={f.severity} /><Badge>{KIND[f.kind] || f.kind}</Badge>
                  {f.people.map(p => <Link key={p.id} to={`/people/${p.id}`} className="text-brand-600 hover:underline">{p.name} ({p.roll})</Link>)}</div>
                <p className="mt-0.5 text-xs text-zinc-600">{f.reason}</p>
              </li>))}</ul>
          </div>
        )}
    </Card>
  )
}
