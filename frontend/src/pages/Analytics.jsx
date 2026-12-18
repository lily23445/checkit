import { ruleName } from '../lib/format'
import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'
import { Badge, Card, PageHeader, Spinner, Stat } from '../components/ui'

export default function Analytics() {
  const ev = useQuery({ queryKey: ['eval'], queryFn: () => api('/api/analytics/eval') })
  const rules = useQuery({ queryKey: ['rules-an'], queryFn: () => api('/api/analytics/rules') })
  if (ev.isLoading || rules.isLoading) return <Spinner />
  const e = ev.data
  return (
    <div>
      <PageHeader title="Accuracy" sub="Measured, not claimed: detection vs. planted ground truth in the demo dataset, and reviewer feedback per rule." />
      {e.available && (
        <>
          <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat label="Planted scenarios caught" value={`${e.scenarios_caught}/${e.scenarios_total}`} sub={`recall ${Math.round(e.recall * 100)}%`} tone="green" />
            <Stat label="Legit look-alikes left alone" value={`${e.legit.filter(l => l.ok).length}/${e.legit.length}`} sub="gate down, hostel, leave, OD, roll call…" />
            <Stat label="Rules / models" value={e.rules.length} />
            <Stat label="Core-rule precision" value={`${Math.round(100 * avg(e.rules.filter(r => ['P2', 'C2', 'C3', 'T1', 'Q2', 'B1', 'C4'].includes(r.rule)).map(r => r.precision)))}%`} sub="P2 C2 C3 T1 Q2 B1 C4" />
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <Card title="Planted proxy scenarios" pad={false}>
              <table className="w-full text-sm"><tbody>{e.scenarios.map((s, i) => (
                <tr key={i} className="border-t border-zinc-100"><td className="px-3 py-1.5"><Badge>{s.scenario}</Badge></td><td className="text-xs">{s.description}</td>
                  <td className="text-xs">{s.caught_by.map(r => <Badge key={r} tone={s.expected_rules.includes(r) ? 'green' : 'slate'} className="mr-0.5">{r}</Badge>)}</td>
                  <td>{s.caught ? <Badge tone="green">caught</Badge> : <Badge tone="red">missed</Badge>}</td></tr>))}</tbody></table>
            </Card>
            <div className="space-y-4">
              <Card title="Legitimate look-alikes (should stay quiet)" pad={false}>
                <table className="w-full text-sm"><tbody>{e.legit.map((l, i) => (
                  <tr key={i} className="border-t border-zinc-100"><td className="px-3 py-1.5"><Badge>{l.scenario}</Badge></td><td className="text-xs">{l.description}</td>
                    <td>{l.ok ? <Badge tone="green">quiet</Badge> : <Badge tone="amber">{l.false_alarms_from.join(',')}</Badge>}</td></tr>))}</tbody></table>
              </Card>
              <Card title="Per-rule precision on demo data" pad={false}>
                <table className="w-full text-sm"><thead className="bg-zinc-50 text-left text-xs text-zinc-500"><tr><th className="px-3 py-1">Rule</th><th>Flags</th><th>Precision</th></tr></thead>
                  <tbody>{e.rules.map(r => <tr key={r.rule} className="border-t border-zinc-100"><td className="px-3 py-1"><span className="text-sm">{ruleName(r.rule)}</span></td><td>{r.flags}</td><td>{r.precision != null ? `${Math.round(r.precision * 100)}%` : '—'}</td></tr>)}</tbody></table>
              </Card>
            </div>
          </div>
        </>
      )}
      <Card title="Reviewer feedback loop (live)" className="mt-4" pad={false}>
        <table className="w-full text-sm">
          <thead className="bg-zinc-50 text-left text-xs text-zinc-500"><tr><th className="px-3 py-1.5">Rule</th><th>Raised</th><th>Open</th><th>Confirmed</th><th>Dismissed</th><th>Suppressed</th><th>Reviewed precision</th><th>Dismiss reasons</th></tr></thead>
          <tbody>{rules.data.map(r => (
            <tr key={r.rule} className="border-t border-zinc-100">
              <td className="px-3 py-1"><span className="text-sm">{ruleName(r.rule)}</span></td><td>{r.raised}</td><td>{r.open}</td><td>{r.confirmed}</td><td>{r.dismissed}</td><td>{r.suppressed}</td>
              <td>{r.reviewed_precision != null ? `${Math.round(r.reviewed_precision * 100)}%` : '—'} {r.needs_tuning && <Badge tone="amber">tune</Badge>}</td>
              <td className="text-xs text-zinc-500">{Object.entries(r.dismiss_reasons).map(([k, v]) => `${k}:${v}`).join(' ')}</td>
            </tr>))}</tbody>
        </table>
      </Card>
    </div>
  )
}

const avg = (a) => { const x = a.filter(v => v != null); return x.length ? x.reduce((s, v) => s + v, 0) / x.length : 0 }
