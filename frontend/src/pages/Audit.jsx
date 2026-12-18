import { useQuery } from '@tanstack/react-query'
import { ShieldCheck, ShieldAlert } from 'lucide-react'
import { api } from '../lib/api'
import { fmtDateTime } from '../lib/format'
import { Badge, Card, PageHeader, Spinner } from '../components/ui'

export default function Audit() {
  const log = useQuery({ queryKey: ['audit'], queryFn: () => api('/api/audit?limit=200'), refetchInterval: 10000 })
  const ver = useQuery({ queryKey: ['audit-verify'], queryFn: () => api('/api/audit/verify'), refetchInterval: 10000 })
  return (
    <div>
      <PageHeader title="Audit log" sub="Append-only and hash-chained: every row includes the hash of the previous one, so any edit breaks the chain."
        actions={ver.data && (ver.data.ok
          ? <span className="flex items-center gap-1 text-sm text-emerald-700"><ShieldCheck className="h-4 w-4" />Chain intact · {ver.data.checked} entries</span>
          : <span className="flex items-center gap-1 text-sm text-rose-700"><ShieldAlert className="h-4 w-4" />Chain broken at #{ver.data.broken_at}</span>)} />
      {log.isLoading ? <Spinner /> : (
        <Card pad={false}>
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs text-slate-500"><tr><th className="px-3 py-2">When</th><th>Who</th><th>Action</th><th>Target</th><th>Change</th><th>Note</th><th>Hash</th></tr></thead>
            <tbody>{log.data.map(a => (
              <tr key={a.id} className="border-t border-slate-100">
                <td className="px-3 py-1.5 whitespace-nowrap text-xs">{fmtDateTime(a.at)}</td><td className="text-xs">{a.actor}</td><td><Badge>{a.action}</Badge></td>
                <td className="font-mono text-[11px] text-slate-500">{a.target_id}</td>
                <td className="text-xs">{a.before?.status && `${a.before.status} → `}{a.after?.status || ''}{a.after?.dismiss_reason_code ? ` (${a.after.dismiss_reason_code})` : ''}</td>
                <td className="max-w-xs truncate text-xs text-slate-500">{a.note}</td><td className="font-mono text-[10px] text-slate-400">{a.hash}</td>
              </tr>))}
              {!log.data.length && <tr><td colSpan={7} className="p-6 text-center text-slate-500">No actions yet — review a case to see it here.</td></tr>}</tbody>
          </table>
        </Card>
      )}
    </div>
  )
}
