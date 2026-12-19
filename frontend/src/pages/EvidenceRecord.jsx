import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { api } from '../lib/api'
import { fmtDateTime } from '../lib/format'
import { Badge, Card, ErrorBox, PageHeader, Spinner } from '../components/ui'

export default function EvidenceRecord() {
  const { kind, id } = useParams()
  const d = useQuery({ queryKey: ['evidence-record', kind, id], queryFn: () => api(`/api/evidence/${kind}/${encodeURIComponent(id)}`) })
  if (d.isLoading) return <Spinner />
  if (d.error) return <ErrorBox error={d.error} />

  const { record, person, session, gate } = d.data
  const metadata = record.source_metadata || {}
  return (
    <div>
      <PageHeader title={kind === 'event' ? 'Attendance event' : 'Gate entry'}
        sub={`${record.source} · ${fmtDateTime(record.ts)}`}
        actions={<>
          {person && <Link to={`/people/${person.id}`} className="text-sm font-medium text-brand-700 hover:underline">{person.name} · {person.external_id}</Link>}
          {session && <Link to={`/sessions/${session.id}`} className="text-sm font-medium text-brand-700 hover:underline">Open session audit</Link>}
        </>} />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Record details">
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
            <dt className="text-zinc-500">Record ID</dt><dd className="break-all font-mono">{record.id}</dd>
            <dt className="text-zinc-500">Source</dt><dd>{record.source}</dd>
            <dt className="text-zinc-500">Timestamp</dt><dd>{fmtDateTime(record.ts)}</dd>
            <dt className="text-zinc-500">Person</dt><dd>{person ? <Link to={`/people/${person.id}`} className="text-brand-700 hover:underline">{person.name} · {person.external_id}</Link> : '—'}</dd>
            <dt className="text-zinc-500">Session</dt><dd>{session ? <Link to={`/sessions/${session.id}`} className="text-brand-700 hover:underline">{session.title || session.id}</Link> : 'Not linked to a session'}</dd>
            {gate && <><dt className="text-zinc-500">Gate</dt><dd>{gate.name}</dd></>}
            {record.device_fp && <><dt className="text-zinc-500">Device</dt><dd className="break-all font-mono">{record.device_fp}</dd></>}
            {metadata.ip && <><dt className="text-zinc-500">IP</dt><dd>{metadata.ip}</dd></>}
            {metadata.on_campus_network != null && <><dt className="text-zinc-500">Network</dt><dd>{metadata.on_campus_network ? 'On campus' : 'Off campus'}</dd></>}
            {metadata.geo && <><dt className="text-zinc-500">Geo</dt><dd>{JSON.stringify(metadata.geo)}</dd></>}
            {metadata.geo_distance_m != null && <><dt className="text-zinc-500">Geo distance</dt><dd>{metadata.geo_distance_m} m</dd></>}
            {'accepted' in record && <><dt className="text-zinc-500">Result</dt><dd><Badge tone={record.accepted ? 'green' : 'red'}>{record.accepted ? 'accepted' : record.reject_reason || 'rejected'}</Badge></dd></>}
          </dl>
        </Card>
        <Card title="Raw database row">
          <pre className="max-h-[70vh] overflow-auto rounded-lg bg-zinc-950 p-4 text-xs leading-relaxed text-zinc-100">{JSON.stringify(record, null, 2)}</pre>
        </Card>
      </div>
    </div>
  )
}
