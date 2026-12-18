import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useSearchParams } from 'react-router-dom'
import { CheckCircle2, MapPin, ScanLine, WifiOff, XCircle } from 'lucide-react'
import { api, deviceKey } from '../lib/api'
import { useAuth } from '../lib/auth'
import { fmtTime } from '../lib/format'
import { Button, Card, PageHeader } from '../components/ui'

const QKEY = 'checkit.offlineQueue'

function getGeo(timeout = 4000) {
  return new Promise(resolve => {
    if (!navigator.geolocation || !window.isSecureContext) return resolve(null)
    navigator.geolocation.getCurrentPosition(
      p => resolve({ lat: p.coords.latitude, lng: p.coords.longitude, accuracy: p.coords.accuracy }),
      () => resolve(null), { enableHighAccuracy: true, timeout, maximumAge: 30000 })
  })
}

export default function Checkin() {
  const s = useAuth()
  const [params, setParams] = useSearchParams()
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [scanning, setScanning] = useState(false)
  const done = useRef(new Set())
  const live = useQuery({ queryKey: ['live'], queryFn: () => api('/api/capture/live-sessions'), refetchInterval: 15000 })

  const submit = async (code) => {
    if (done.current.has(code)) return
    done.current.add(code)
    setBusy(true); setResult(null)
    const geo = await getGeo()
    try {
      const r = await api('/api/capture/qr/scan', { method: 'POST', body: { code, device_fp: deviceKey(), geo } })
      setResult(r)
    } catch (e) {
      if (!navigator.onLine || e instanceof TypeError) {
        const q = JSON.parse(localStorage.getItem(QKEY) || '[]')
        q.push({ code, at: new Date().toISOString() }); localStorage.setItem(QKEY, JSON.stringify(q))
        setResult({ ok: false, status: 'offline', message: 'No connection. Your scan is saved on this phone and will be sent automatically.' })
      } else setResult({ ok: false, status: 'error', message: 'Check-in failed', reason: e.message, next_step: 'Try scanning again. If it keeps failing, show this message to your teacher.' })
    } finally { setBusy(false); params.delete('c'); setParams(params, { replace: true }) }
  }

  useEffect(() => { const c = params.get('c'); if (c) submit(c) }, []) // eslint-disable-line
  useEffect(() => {
    const flush = async () => {
      const q = JSON.parse(localStorage.getItem(QKEY) || '[]')
      if (!q.length) return
      localStorage.setItem(QKEY, '[]')
      for (const it of q) {
        try { await api('/api/capture/qr/scan', { method: 'POST', body: { code: it.code, device_fp: deviceKey(), offline_captured_at: it.at } }) } catch { /* expired, recorded */ }
      }
    }
    window.addEventListener('online', flush); flush()
    return () => window.removeEventListener('online', flush)
  }, [])

  const portal = async (sid) => {
    setBusy(true)
    const geo = await getGeo()
    try { setResult(await api('/api/capture/portal/checkin', { method: 'POST', body: { session_id: sid, device_fp: deviceKey(), geo, secure_context: window.isSecureContext } })); live.refetch() }
    catch (e) { setResult({ ok: false, message: 'Check-in failed', reason: e.message, next_step: 'Try again, or scan the QR code instead.' }) } finally { setBusy(false) }
  }

  return (
    <div className="mx-auto max-w-md">
      <PageHeader title={`Hi, ${s.user.name.split(' ')[0]}`} sub="Scan the code on the classroom screen with your phone camera." />
      {busy && <Card><div className="py-6 text-center text-zinc-500">Checking in…</div></Card>}
      {result && (
        <div className={'mb-4 rounded-2xl p-6 text-center ' + (result.ok ? 'bg-emerald-50 text-emerald-800' : result.status === 'offline' ? 'bg-sky-50 text-sky-800' : 'bg-rose-50 text-rose-800')}>
          {result.ok ? <CheckCircle2 className="mx-auto h-14 w-14" /> : result.status === 'offline' ? <WifiOff className="mx-auto h-14 w-14" /> : <XCircle className="mx-auto h-14 w-14" />}
          <div className="mt-2 text-lg font-semibold">{result.message}</div>
          {result.session?.title && <div className="text-sm">{result.session.title}</div>}
          {result.marked_at && result.ok && <div className="text-sm">{fmtTime(result.marked_at)}</div>}
          {!result.ok && (result.reason || result.next_step) && (
            <div className="mt-4 space-y-2 rounded-xl bg-white/70 p-3 text-left text-sm">
              {result.reason && <p><span className="font-semibold">Why: </span>{result.reason}</p>}
              {result.next_step && <p><span className="font-semibold">What to do: </span>{result.next_step}</p>}
            </div>
          )}
        </div>
      )}
      <Card title="Scan inside the app">
        {scanning ? <Scanner onCode={(t) => { setScanning(false); const m = t.match(/[?&]c=([^&]+)/); submit(m ? decodeURIComponent(m[1]) : t) }} onCancel={() => setScanning(false)} />
          : <Button className="w-full" size="lg" onClick={() => setScanning(true)}><ScanLine className="h-5 w-5" />Open scanner</Button>}
        {!window.isSecureContext && <p className="mt-2 text-xs text-zinc-500">In-app camera and location need HTTPS. Your phone's camera app works everywhere.</p>}
      </Card>
      {live.data?.length > 0 && (
        <Card title="Web check-in (without QR)" className="mt-4">
          <p className="mb-3 text-xs text-zinc-500"><MapPin className="inline h-3 w-3" /> For in-person classes it opens only in the last few minutes of class and needs your phone's location on campus. Use the QR code during class.</p>
          <ul className="space-y-3">{live.data.map(x => (
            <li key={x.id} className="flex items-center justify-between gap-3 text-sm">
              <span className="min-w-0">
                <span className="block truncate">{x.title}</span>
                <span className="text-xs text-zinc-500">{x.start}–{x.end}{x.remote_allowed ? ' · remote class' : x.portal_opens ? ` · opens ${x.portal_opens}` : ' · QR only'}</span>
              </span>
              {x.portal_open_now
                ? <Button size="sm" variant="secondary" disabled={busy} onClick={() => portal(x.id)}>Check in</Button>
                : <Button size="sm" variant="secondary" disabled title={x.portal_opens ? `Opens at ${x.portal_opens}` : 'Use the QR code'}>{x.portal_opens ? `Opens ${x.portal_opens}` : 'QR only'}</Button>}
            </li>))}</ul>
        </Card>
      )}
      <p className="mt-4 text-center text-[11px] text-zinc-400">This phone's ID: …{deviceKey().slice(-6)} · one registered phone per person</p>
    </div>
  )
}

function Scanner({ onCode, onCancel }) {
  const ref = useRef(null)
  const [err, setErr] = useState(null)
  useEffect(() => {
    let sc
    let stopped = false
    import('html5-qrcode').then(({ Html5Qrcode }) => {
      if (stopped) return
      sc = new Html5Qrcode('qr-reader')
      sc.start({ facingMode: 'environment' }, { fps: 10, qrbox: 240 }, (t) => { sc.stop().catch(() => {}); onCode(t) }, () => {})
        .catch(e => setErr(String(e)))
    })
    return () => { stopped = true; sc?.stop().catch(() => {}) }
  }, []) // eslint-disable-line
  return (
    <div>
      <div id="qr-reader" ref={ref} className="overflow-hidden rounded-lg" />
      {err && <p className="mt-2 text-xs text-rose-600">{err}</p>}
      <Button variant="ghost" className="mt-2 w-full" onClick={onCancel}>Cancel</Button>
    </div>
  )
}
