import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Navigate, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { CheckCircle2, Fingerprint, MapPin, ScanLine, WifiOff, XCircle } from 'lucide-react'
import { api, deviceKey } from '../lib/api'
import { confirmWithPasskey, hasBiometric, passkeySupported, registerPasskey } from '../lib/passkey'
import { useAuth, useMode } from '../lib/auth'
import { fmtTime, L } from '../lib/format'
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
  const mode = useMode()
  const loc = useLocation()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [scanning, setScanning] = useState(false)
  const [step, setStep] = useState(null)
  const [bioPasskey, setBioPasskey] = useState(null)
  const bioUnlocked = Boolean(bioPasskey)
  const [bioError, setBioError] = useState(null)
  const done = useRef(new Set())
  const live = useQuery({ queryKey: ['live'], queryFn: () => api('/api/capture/live-sessions'), refetchInterval: 15000 })
  const pk = useQuery({ queryKey: ['passkey'], queryFn: () => api('/api/passkey'), retry: false })
  const needsPasskey = pk.data?.mode !== 'off' && pk.data?.registered_here

  const unlockBiometric = async () => {
    setBioError(null)
    setBusy(true)
    setStep('Verify your fingerprint or face to unlock check-in…')
    try {
      const r = await confirmWithPasskey()
      if (r.error) {
        setBioError(r.error === 'cancelled' ? 'Fingerprint verification was cancelled. Please try again.' : r.error)
        return
      }
      setBioPasskey(r)
    } catch (e) {
      setBioError(e.message || 'Fingerprint verification failed.')
    } finally {
      setBusy(false)
      setStep(null)
    }
  }

  // Reuse the fingerprint assertion captured when unlocking check-in (no second prompt).
  const withPasskey = async () => {
    if (!needsPasskey) return {}
    return bioPasskey ? { passkey: bioPasskey } : {}
  }

  const submit = async (code) => {
    if (done.current.has(code)) return
    done.current.add(code)
    setBusy(true); setResult(null)
    const [geo, pkBody] = await Promise.all([getGeo(), withPasskey()])
    try {
      const r = await api('/api/capture/qr/scan', { method: 'POST', body: { code, device_fp: deviceKey(), geo, ...pkBody } })
      setResult(r)
    } catch (e) {
      if (!navigator.onLine || e instanceof TypeError) {
        const q = JSON.parse(localStorage.getItem(QKEY) || '[]')
        q.push({ code, at: new Date().toISOString() }); localStorage.setItem(QKEY, JSON.stringify(q))
        setResult({ ok: false, status: 'offline', message: 'No connection. Your scan is saved on this phone and will be sent automatically.' })
      } else setResult({ ok: false, status: 'error', message: 'Check-in failed', reason: e.message, next_step: 'Try scanning again. If it keeps failing, show this message to your ' + L(mode, 'capturer').toLowerCase() + '.' })
    } finally { setBusy(false); params.delete('c'); setParams(params, { replace: true }) }
  }

  // Scanned from the phone's camera app while signed in: mark the code automatically.
  useEffect(() => { const c = params.get('c'); if (c && s?.token) submit(c) }, []) // eslint-disable-line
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
    const [geo, pkBody] = await Promise.all([getGeo(), withPasskey()])
    try { setResult(await api('/api/capture/portal/checkin', { method: 'POST', body: { session_id: sid, device_fp: deviceKey(), geo, secure_context: window.isSecureContext, ...pkBody } })); live.refetch() }
    catch (e) { setResult({ ok: false, message: 'Check-in failed', reason: e.message, next_step: 'Try again, or scan the QR code instead.' }) } finally { setBusy(false) }
  }

  // A QR opened in the phone's camera app lands here without a session: sign in first,
  // then come back to this same URL so the code (?c=) is marked automatically.
  if (!s?.token) return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />

  return (
    <div className="mx-auto max-w-md">
      <PageHeader title={`Hi, ${s.user.name.split(' ')[0]}`} sub="Scan the code on the classroom screen with your phone camera." />
      {busy && <Card><div className="py-6 text-center text-zinc-500">{step || 'Checking in…'}</div></Card>}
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
          <div className="mt-5 flex gap-2">
            <Button variant="secondary" className="flex-1" onClick={() => { setResult(null); done.current.clear() }}>Scan another</Button>
            <Button className="flex-1" onClick={() => navigate('/')}>Done</Button>
          </div>
        </div>
      )}
      <BiometricCard pk={pk} />
      {needsPasskey && !bioUnlocked ? (
        <Card title="Verify fingerprint to unlock">
          <p className="mb-3 text-sm text-zinc-600">Confirm your fingerprint or face to access the QR scanner and check-in.</p>
          {bioError && <p className="mb-3 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">{bioError}</p>}
          <Button className="w-full" size="lg" disabled={busy} onClick={unlockBiometric}>
            <Fingerprint className="h-5 w-5" />Verify Fingerprint
          </Button>
        </Card>
      ) : (
        <>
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
        </>
      )}
      <p className="mt-4 text-center text-[11px] text-zinc-400">This phone's ID: …{deviceKey().slice(-6)} · one registered phone per person</p>
    </div>
  )
}

function BiometricCard({ pk }) {
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState(null)
  const [bio, setBio] = useState(null)
  useEffect(() => { hasBiometric().then(setBio) }, [])
  const d = pk.data
  if (!d || d.mode === 'off') return null
  const reg = async () => {
    setBusy(true); setMsg(null)
    try { await registerPasskey(); setMsg({ ok: true, t: 'Done. From now on every check-in asks for your fingerprint or face, so nobody else can mark you.' }); pk.refetch() }
    catch (e) { setMsg({ ok: false, t: e.message }) } finally { setBusy(false) }
  }
  const c = d.credentials?.[0]
  return (
    <Card className="mb-4" title={<span className="flex items-center gap-2"><Fingerprint className="h-4 w-4 text-brand-600" />Fingerprint / face check-in</span>}>
      {d.registered_here ? (
        <p className="text-sm text-emerald-800">On. Every check-in is confirmed with your fingerprint or face on your {c?.label || 'phone'} (registered {c?.created_at ? new Date(c.created_at).toLocaleDateString() : ''}). Nobody else can mark you, even with your password.</p>
      ) : !d.site_ok || !passkeySupported() ? (
        <p className="text-sm text-zinc-600">{d.site_message || 'Open CheckIt from its https:// link in Chrome or Safari to use your fingerprint or face.'}{d.mode === 'required' && ' Your institution requires this before you can check in.'}</p>
      ) : (
        <>
          <p className="text-sm text-zinc-600">{d.mode === 'required' ? 'Required by your institution. ' : ''}Register your own phone once: after that, only your fingerprint or face can mark your attendance. Your fingerprint never leaves your phone.</p>
          {bio === false && <p className="mt-2 text-xs text-amber-700">This browser reports no fingerprint/face sensor. A screen-lock PIN may be used instead.</p>}
          <Button className="mt-3 w-full" onClick={reg} disabled={busy}><Fingerprint className="h-4 w-4" />{busy ? 'Follow the prompt on your phone…' : 'Register fingerprint / face'}</Button>
        </>
      )}
      {msg && <p role="status" className={msg.ok ? 'mt-2 text-sm text-emerald-700' : 'mt-2 text-sm text-rose-700'}>{msg.t}</p>}
    </Card>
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
