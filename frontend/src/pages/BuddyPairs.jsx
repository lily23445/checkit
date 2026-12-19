import { useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import { Badge, Card, PageHeader, Spinner, StatusBadge } from '../components/ui'

function Graph({ nodes, edges, communities }) {
  const W = 720, H = 420
  const pos = useMemo(() => {
    // each community gets its own cell; members sit on a small circle inside it
    const groups = communities.length ? communities : [nodes.map(n => n.id)]
    const cols = Math.ceil(Math.sqrt(groups.length)), rows = Math.ceil(groups.length / cols)
    const cw = W / cols, ch = H / rows, p = {}
    groups.forEach((g, gi) => {
      const cx0 = cw * (gi % cols) + cw / 2, cy0 = ch * Math.floor(gi / cols) + ch / 2
      const r = g.length === 1 ? 0 : Math.min(cw, ch) * 0.28
      g.forEach((id, i) => { const a = (2 * Math.PI * i) / g.length - Math.PI / 2; p[id] = { x: cx0 + r * Math.cos(a) - 30, y: cy0 + r * Math.sin(a) } })
    })
    nodes.forEach((n, i) => { if (!p[n.id]) p[n.id] = { x: 40 + (i * 60) % (W - 80), y: H - 20 } })
    return p
  }, [nodes, communities])
  const comm = {}
  communities.forEach((c, i) => c.forEach(id => { comm[id] = i }))
  const colors = ['#fb7185', '#a78bfa', '#22d3ee', '#fbbf24', '#34d399', '#818cf8', '#f472b6']
  const name = Object.fromEntries(nodes.map(n => [n.id, n.name]))
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="max-h-[420px] w-full rounded-xl bg-zinc-50">
      {edges.map((e, i) => <line key={i} x1={pos[e.a]?.x} y1={pos[e.a]?.y} x2={pos[e.b]?.x} y2={pos[e.b]?.y} stroke={e.flag ? 'var(--chart-err)' : 'var(--chart-guide)'} strokeWidth={Math.min(6, 1 + e.lift / 3)} opacity={0.7} />)}
      {nodes.map(n => <g key={n.id}><circle cx={pos[n.id].x} cy={pos[n.id].y} r={7} fill={colors[(comm[n.id] ?? 0) % colors.length]} /><text x={pos[n.id].x + 9} y={pos[n.id].y + 3} fontSize="10" fill="var(--chart-label)">{name[n.id]}</text></g>)}
    </svg>
  )
}

export default function BuddyPairs() {
  const d = useQuery({ queryKey: ['buddies'], queryFn: () => api('/api/buddy-pairs') })
  if (d.isLoading) return <Spinner label="Analysing co-attendance…" />
  const { edges, nodes, communities } = d.data
  return (
    <div>
      <PageHeader title="Buddy pairs" sub="A's mark lands right next to B's (different phone) on days A never entered campus — but rarely on A's normal days. Friends who always sit together have lift ≈ 1 and do not appear." />
      <div className="grid gap-6 2xl:grid-cols-5">
        <Card className="2xl:col-span-2" title={`Co-attendance network (${nodes.length} people, ${communities.filter(c => c.length >= 3).length} group(s) of 3+)`}>
          {nodes.length ? <Graph nodes={nodes} edges={edges} communities={communities} /> : <p className="text-sm text-zinc-500">No suspicious pairs.</p>}
          <p className="mt-2 text-xs text-zinc-500">Red edges are already flagged (rule B1). Colours = Louvain communities (possible proxy rings).</p>
        </Card>
        <Card className="2xl:col-span-3" title="Pairs" subtitle="Lift = how much more often they mark together on no-entry days than normally" pad={false}>
          <table className="w-full text-sm">
            <thead className="bg-zinc-50 text-left text-xs text-zinc-500"><tr><th className="px-3 py-1.5">Marked without evidence</th><th>Next to</th><th>Days</th><th>Together on those</th><th>Normally</th><th>Lift</th><th></th></tr></thead>
            <tbody>{edges.map((e, i) => (
              <tr key={i} className="border-t border-zinc-100">
                <td className="px-3 py-1.5"><Link to={`/people/${e.a}`} className="hover:underline">{e.a_name}</Link></td>
                <td><Link to={`/people/${e.b}`} className="hover:underline">{e.b_name}</Link></td>
                <td>{e.support_days}</td><td>{Math.round(e.concentration * 100)}%</td><td>{Math.round(e.baseline * 100)}%</td>
                <td><Badge tone={e.lift >= 6 ? 'red' : 'amber'}>{e.lift}×</Badge></td>
                <td>{e.flag?.case_id
                  ? <Link to={`/flags?case=${encodeURIComponent(e.flag.case_id)}`} className="inline-flex items-center gap-1.5 hover:underline"><StatusBadge s={e.flag.status} />Case</Link>
                  : e.examples?.[0]?.session_id
                    ? <Link to={`/sessions/${e.examples[0].session_id}`} className="text-xs text-brand-700 hover:underline">Session evidence</Link>
                    : <span className="text-xs text-zinc-400">watch</span>}</td>
              </tr>))}</tbody>
          </table>
        </Card>
      </div>
    </div>
  )
}
