import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { QRCodeSVG } from 'qrcode.react'
import { api } from '../lib/api'
import { Button } from '../components/ui'

/** Projector view: rotating signed QR (server clock), live counter. */
export default function Projector() {
  const { sid } = useParams()
  const nav = useNavigate()
  const cfg = useQuery({ queryKey: ['config'], queryFn: () => api('/api/setup/source-config') })
  const code = useQuery({ queryKey: ['qr', sid], queryFn: () => api(`/api/capture/qr/${sid}/code`), refetchInterval: 1000 })
  const [tick, setTick] = useState(0)
  useEffect(() => { const t = setInterval(() => setTick(x => x + 1), 250); return () => clearInterval(t) }, [])
  const base = (cfg.data?.config?.public_base_url || window.location.origin).replace(/\/$/, '')
  const c = code.data
  const url = c ? `${base}/checkin?c=${encodeURIComponent(c.code)}` : ''
  const left = c ? Math.max(0, c.expires_in - ((Date.now() - (code.dataUpdatedAt || Date.now())) / 1000)) : 0
  const stop = async () => { await api(`/api/capture/qr/${sid}/stop`, { method: 'POST' }); nav(`/sessions/${sid}`) }
  void tick
  if (code.error) return (
    <div className="flex h-full flex-col items-center justify-center gap-3 bg-slate-950 text-white">
      <p>{code.error.message}</p><Link to="/capture" className="underline">Back to capture</Link>
    </div>
  )
  return (
    <div className="flex min-h-full flex-col items-center justify-center gap-6 bg-slate-950 p-6 text-white">
      <div className="text-center">
        <div className="text-sm uppercase tracking-widest text-slate-400">Scan with your phone camera to mark attendance</div>
        <div className="mt-1 text-xs text-slate-500">Code changes every {c?.rotation_s || 20}s · screenshots expire · one phone per person</div>
      </div>
      <div className="rounded-2xl bg-white p-5">{c ? <QRCodeSVG value={url} size={Math.min(window.innerHeight * 0.55, 520)} level="M" /> : <div className="h-80 w-80" />}</div>
      <div className="flex items-center gap-8">
        <div className="text-center"><div className="text-5xl font-semibold tabular-nums">{c?.marked ?? 0}<span className="text-2xl text-slate-500">/{c?.enrolled ?? 0}</span></div><div className="text-xs text-slate-400">marked</div></div>
        <div className="h-16 w-16 rounded-full border-4 border-slate-700 text-center text-xl font-semibold leading-[3.5rem] tabular-nums" style={{ borderTopColor: '#34d399' }}>{Math.ceil(left)}</div>
        <div className="text-center"><div className="text-5xl font-semibold tabular-nums text-rose-400">{c?.rejected ?? 0}</div><div className="text-xs text-slate-400">rejected attempts</div></div>
      </div>
      <div className="flex gap-2">
        <Button variant="secondary" onClick={() => navigator.clipboard?.writeText(url)}>Copy link</Button>
        <Button variant="danger" onClick={stop}>End session</Button>
      </div>
      <div className="max-w-xl break-all text-center font-mono text-[10px] text-slate-600">{url}</div>
    </div>
  )
}
