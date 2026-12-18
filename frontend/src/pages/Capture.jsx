import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import { Camera, ClipboardList, QrCode } from 'lucide-react'
import { api, deviceKey } from '../lib/api'
import { fmtTime, L } from '../lib/format'
import { useAuth, useMode } from '../lib/auth'
import { Badge, Button, Card, ErrorBox, PageHeader, Select, Spinner, StatusBadge } from '../components/ui'

export default function Capture() {
  const s = useAuth()
  const mode = useMode()
  const nav = useNavigate()
  const qc = useQueryClient()
  const isCap = s.user.role === 'capturer'
  const sessions = useQuery({ queryKey: ['my-sessions'], queryFn: () => api(`/api/sessions?mine=${isCap}`), refetchInterval: 15000 })
  const cat = useQuery({ queryKey: ['catalog'], queryFn: () => api('/api/catalog') })
  const [course, setCourse] = useState('')
  const [room, setRoom] = useState('')
  const [roll, setRoll] = useState(null)
  const [err, setErr] = useState(null)
  const [msg, setMsg] = useState(null)

  const startQr = async (sid) => { try { await api(`/api/capture/qr/${sid}/start`, { method: 'POST' }); nav(`/capture/qr/${sid}`) } catch (e) { setErr(e) } }
  const adhoc = async () => {
    try {
      const ses = await api('/api/sessions/adhoc', { method: 'POST', body: { course_id: course, room_id: room, minutes: 60 } })
      await startQr(ses.id)
    } catch (e) { setErr(e) }
  }
  const upload = async (sid, file) => {
    const f = new FormData(); f.append('file', file)
    try { const r = await api(`/api/capture/register/upload?session_id=${sid}`, { method: 'POST', form: f }); setMsg(r.message) } catch (e) { setErr(e) }
  }
  const change = async (sid) => {
    const note = prompt('Describe the change (e.g. "Gate 2 scanner down, I marked attendance manually"):')
    if (!note) return
    await api(`/api/sessions/${sid}/changes`, { method: 'POST', body: { type: 'note', note } }); setMsg('Change recorded and attached to the session.')
    qc.invalidateQueries({ queryKey: ['my-sessions'] })
  }
  const myCourses = (cat.data?.courses || []).filter(c => !isCap || c.department === s.user.department)
  return (
    <div>
      <PageHeader title="Take attendance" sub={`One scan per ${L(mode, 'session').toLowerCase()}. Your ${L(mode, 'sessions').toLowerCase()} for today are pre-loaded from the timetable.`} />
      <ErrorBox error={err} />
      {msg && <div className="mb-3 rounded-lg bg-sky-50 p-3 text-sm text-sky-800">{msg}</div>}
      <Card title="Start an ad-hoc session now (demo / extra class)" className="mb-4">
        <div className="flex flex-wrap items-center gap-2">
          <Select value={course} onChange={setCourse} options={[{ value: '', label: 'Course…' }, ...myCourses.map(c => ({ value: c.id, label: `${c.code} ${c.name}` }))]} />
          <Select value={room} onChange={setRoom} options={[{ value: '', label: 'Room…' }, ...(cat.data?.rooms || []).map(r => ({ value: r.id, label: r.name }))]} />
          <Button disabled={!course || !room} onClick={adhoc}><QrCode className="h-4 w-4" />Start rotating QR</Button>
        </div>
      </Card>
      <Card title={`Today's ${L(mode, 'sessions').toLowerCase()}`} pad={false}>
        {sessions.isLoading ? <Spinner /> : (
          <table className="w-full text-sm">
            <tbody>{sessions.data.map(x => (
              <tr key={x.id} className="border-t border-zinc-100">
                <td className="px-3 py-2 tabular-nums">{fmtTime(x.start_ts)}–{fmtTime(x.end_ts)}</td>
                <td><Link to={`/sessions/${x.id}`} className="font-medium hover:underline">{x.course_code}</Link> <span className="text-zinc-500">{x.course_name}</span></td>
                <td>{x.room}</td><td><Badge>{x.capture_mode}</Badge></td><td><StatusBadge s={x.status} /></td>
                <td className="space-x-1 py-2 pr-3 text-right">
                  <Button size="sm" onClick={() => startQr(x.id)}><QrCode className="h-3.5 w-3.5" />QR</Button>
                  <Button size="sm" variant="secondary" onClick={() => setRoll(x)}><ClipboardList className="h-3.5 w-3.5" />Roll call</Button>
                  <label className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-zinc-300 px-2.5 py-1 text-xs"><Camera className="h-3.5 w-3.5" />Register photo
                    <input type="file" accept="image/*" capture="environment" className="hidden" onChange={e => e.target.files[0] && upload(x.id, e.target.files[0])} /></label>
                  <Button size="sm" variant="ghost" onClick={() => change(x.id)}>Report change</Button>
                </td>
              </tr>))}
              {!sessions.data.length && <tr><td className="p-6 text-center text-zinc-500">No sessions today. Start an ad-hoc one above.</td></tr>}
            </tbody>
          </table>
        )}
      </Card>
      {roll && <RollCall session={roll} onClose={() => { setRoll(null); qc.invalidateQueries({ queryKey: ['my-sessions'] }) }} />}
    </div>
  )
}

function RollCall({ session, onClose }) {
  const d = useQuery({ queryKey: ['session', session.id], queryFn: () => api(`/api/sessions/${session.id}/audit`) })
  const [sel, setSel] = useState(new Set())
  const [res, setRes] = useState(null)
  const save = async () => {
    const r = await api('/api/capture/manual', { method: 'POST', body: { session_id: session.id, person_ids: [...sel], device_fp: deviceKey() } })
    setRes(`${r.created} marked present.`)
  }
  return (
    <div className="fixed inset-0 z-20 flex items-center justify-center bg-black/40 p-4" onClick={onClose}>
      <div className="max-h-[85vh] w-full max-w-lg overflow-y-auto rounded-xl bg-white p-4" onClick={e => e.stopPropagation()}>
        <h3 className="mb-2 font-semibold">Roll call — {session.course_code}</h3>
        {d.isLoading ? <Spinner /> : (
          <div className="grid grid-cols-2 gap-1 text-sm">
            {d.data.roster.map(r => (
              <label key={r.person_id} className="flex items-center gap-2 rounded px-1 hover:bg-zinc-50">
                <input type="checkbox" checked={sel.has(r.person_id) || ['present', 'late'].includes(r.status)} disabled={['present', 'late'].includes(r.status)}
                  onChange={e => { const n = new Set(sel); e.target.checked ? n.add(r.person_id) : n.delete(r.person_id); setSel(n) }} />{r.name}
              </label>))}
          </div>
        )}
        <div className="mt-3 flex items-center gap-2">
          <Button onClick={save} disabled={!sel.size}>Mark {sel.size} present</Button>
          <Button variant="secondary" onClick={onClose}>Close</Button>
          {res && <span className="text-sm text-emerald-700">{res}</span>}
        </div>
        <p className="mt-2 text-xs text-zinc-500">Manual marks are cross-checked against gate entries and other check-ins; large unsupported batches are reviewed by the Dean.</p>
      </div>
    </div>
  )
}
