import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../lib/api'
import WhatIfPanel from '../components/WhatIfPanel'
import IdentityCheck from '../components/IdentityCheck'
import { Badge, Button, Card, ErrorBox, Input, PageHeader, Select, Spinner } from '../components/ui'

const RULE_HELP = {
  P2: 'One phone marks several people', C1: 'Present but no gate entry', C2: 'Impossible travel', C3: 'Overlapping sessions',
  T1: 'Capturer marks far above evidence', Q2: 'Late code from off campus', B1: 'Buddy pattern', ML1: 'Baseline shift', C4: 'Far from campus',
}

export default function Setup() {
  const qc = useQueryClient()
  const cfg = useQuery({ queryKey: ['config'], queryFn: () => api('/api/setup/source-config') })
  const dq = useQuery({ queryKey: ['dq'], queryFn: () => api('/api/setup/data-quality') })
  const st = useQuery({ queryKey: ['setup-status'], queryFn: () => api('/api/setup/status'), refetchInterval: 3000 })
  const [msg, setMsg] = useState(null)
  const [err, setErr] = useState(null)
  if (cfg.isLoading) return <Spinner />
  const c = cfg.data.config
  const save = async (config, extra = {}) => {
    try { await api('/api/setup/source-config', { method: 'POST', body: { config, ...extra } }); qc.invalidateQueries(); setMsg('Saved.') } catch (e) { setErr(e) }
  }
  const run = async (path, body) => { try { const r = await api(path, { method: 'POST', ...(body ? { body } : {}) }); setMsg(JSON.stringify(r)); qc.invalidateQueries() } catch (e) { setErr(e) } }
  const upload = async (path, file) => {
    const f = new FormData(); f.append('file', file)
    try { const r = await api(path, { method: 'POST', form: f }); setMsg(`Imported: ${JSON.stringify(r).slice(0, 300)}`); qc.invalidateQueries() } catch (e) { setErr(e) }
  }
  const useMyLocation = () => navigator.geolocation?.getCurrentPosition(
    p => run('/api/setup/campus-location', { lat: p.coords.latitude, lng: p.coords.longitude, radius_m: c.campus.radius_m }),
    e => setErr(new Error('Location unavailable: ' + e.message + ' (needs HTTPS)')))
  return (
    <div>
      <PageHeader title="Setup" sub="Timetable, roster, sources, thresholds. Everything here is audit-logged." />
      <ErrorBox error={err} />
      {msg && <div className="mb-3 break-all rounded-lg bg-emerald-50 p-2 text-xs text-emerald-800">{msg}</div>}
      <div className="grid gap-4 lg:grid-cols-2 [&>*]:min-w-0">
        <Card title="Institution">
          <div className="space-y-2 text-sm">
            <div className="flex flex-wrap items-center gap-2">Mode
              <Select value={cfg.data.tenant.mode} onChange={v => save({}, { mode: v })} options={[{ value: 'education', label: 'Education (students, classes)' }, { value: 'organization', label: 'Organization (employees, shifts)' }]} />
            </div>
            <p className="text-xs text-zinc-500">Same proxy-detection engine. Education uses the minimum-attendance (defaulter) rule per course; Organization uses shift timesheets: late marks, half days, overtime, loss of pay and a payroll export.</p>
            <div className="flex flex-wrap items-center gap-2">Public URL for QR codes
              <Input defaultValue={c.public_base_url || ''} placeholder={window.location.origin} onBlur={e => save({ public_base_url: e.target.value })} className="min-w-0 flex-1 basis-56" />
            </div>
            <p className="text-xs text-zinc-500">Set this to your HTTPS tunnel or LAN address (e.g. http://192.168.1.20:5173) so phones can open the check-in link.</p>
          </div>
        </Card>
        <Card title="Uploads (CSV)">
          <div className="space-y-3 text-sm">
            <UploadRow label="Roster" hint="person_id,name,department,role,group_id,residence,card_id,email" onFile={f => upload('/api/setup/roster', f)} />
            <UploadRow label="Timetable" hint="session_id,kind,course_code,room,start,end,capturer_id,enrolled_person_ids" onFile={f => upload('/api/setup/timetable', f)} />
            <UploadRow label="Attendance (ERP/CSV)" hint="roll_no,session_id,status,timestamp — re-imports are idempotent; late changes are flagged" onFile={f => upload('/api/setup/events-csv', f)} />
          </div>
        </Card>
        <Card title="Network & location checks">
          <div className="space-y-2 text-sm">
            <div>Campus networks: {c.campus_cidrs.map(x => <Badge key={x} className="mr-1">{x}</Badge>)}</div>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="secondary" onClick={() => run('/api/setup/trust-my-network')}>Trust the network I'm on</Button>
              <Button size="sm" variant="secondary" onClick={() => save({ campus_cidrs: c.campus_cidrs.slice(0, 4) })}>Reset networks</Button>
            </div>
            {cfg.data.campus_is_demo && (
              <div role="alert" className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-900">
                <div className="font-medium">Campus location is still the demo location</div>
                <p className="mt-0.5 text-xs">Every "checked in far away" distance is measured from it, so real students get flagged as kilometres away and web check-in refuses them. Open this page on a phone at your campus and press the button below.</p>
              </div>
            )}
            <div>Campus geofence: {c.campus.lat.toFixed(4)}, {c.campus.lng.toFixed(4)} · <a className="text-brand-600 hover:underline" target="_blank" rel="noreferrer" href={`https://www.openstreetmap.org/?mlat=${c.campus.lat}&mlon=${c.campus.lng}#map=16/${c.campus.lat}/${c.campus.lng}`}>see on map</a></div>
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm" variant={cfg.data.campus_is_demo ? 'primary' : 'secondary'} onClick={useMyLocation}>Use this device's location as campus</Button>
              <span className="flex items-center gap-2">Radius (m) <Input type="number" min={50} defaultValue={c.campus.radius_m} className="w-24" onBlur={e => save({ campus: { ...c.campus, radius_m: Number(e.target.value) } })} /></span>
            </div>
            <div className="flex flex-wrap items-center gap-2">QR rotation (s) <Input type="number" defaultValue={c.qr_rotation_s} className="w-20" onBlur={e => save({ qr_rotation_s: Number(e.target.value) })} />
              Grace (min) <Input type="number" defaultValue={c.grace_minutes} className="w-20" onBlur={e => save({ grace_minutes: Number(e.target.value) })} /></div>
            {cfg.data.tenant.mode === 'organization' ? <ShiftPolicy w={c.workforce} save={save} /> : <div className="border-t border-zinc-100 pt-2">
              <div className="font-medium">Term and defaulter line</div>
              <div className="mt-1.5 flex flex-wrap items-center gap-2">Minimum attendance
                <Input type="number" min={1} max={100} defaultValue={c.min_attendance_percent} className="w-20" onBlur={e => save({ min_attendance_percent: Number(e.target.value) })} />%
                <span className="ml-2">Term ends</span>
                <Input type="date" defaultValue={c.term_end_date} className="w-40" onBlur={e => save({ term_end_date: e.target.value })} /></div>
              <p className="text-xs text-zinc-500">Students see what they must attend to stay above this line. Leave the date empty to assume the end of next month.</p>
            </div>}
            <div className="border-t border-zinc-100 pt-2">
              <div className="font-medium">Fingerprint / face at check-in</div>
              <div className="mt-1.5"><Select value={c.passkey_mode || 'if_registered'} onChange={v => save({ passkey_mode: v })} options={[
                { value: 'if_registered', label: 'Once a student registers, every check-in needs it' },
                { value: 'required', label: 'Required: students must register before checking in' },
                { value: 'off', label: 'Off' }]} /></div>
              <p className="mt-1 text-xs text-zinc-500">Uses the phone's own fingerprint or face lock (passkeys). No biometric data reaches CheckIt. Works only on the https:// link.</p>
            </div>
            <div className="border-t border-zinc-100 pt-2">
              <div className="font-medium">Web check-in (without QR)</div>
              <p className="text-xs text-zinc-500">For in-person classes. Remote classes are always open for the whole class.</p>
              <div className="mt-1.5 flex flex-wrap items-center gap-2">Opens in the last
                <Input type="number" min={0} defaultValue={c.portal_window_minutes} className="w-20" onBlur={e => save({ portal_window_minutes: Number(e.target.value) })} />
                minutes of class <span className="text-xs text-zinc-500">(0 = QR only)</span></div>
              <label className="mt-1.5 flex items-center gap-2">
                <input type="checkbox" defaultChecked={c.portal_require_location} onChange={e => save({ portal_require_location: e.target.checked })} />
                Require the phone's location inside the campus radius
              </label>
            </div>
          </div>
        </Card>
        <Card title="Detection rules">
          <div className="grid grid-cols-2 gap-1 text-sm">
            {Object.entries(c.rules).map(([id, r]) => (
              <label key={id} className="flex items-center gap-2">
                <input type="checkbox" checked={r.enabled !== false} onChange={e => save({ rules: { [id]: { enabled: e.target.checked } } })} />
                <Badge>{id}</Badge><span className="truncate text-xs text-zinc-600">{RULE_HELP[id] || ''}</span>
              </label>))}
          </div>
        </Card>
        <WhatIfPanel rules={c.rules} />
        <IdentityCheck />
        <Card title="Sources">
          <ul className="space-y-1 text-sm">{Object.entries(cfg.data.sources).map(([k, v]) => <li key={k} className="flex justify-between"><span>{k}</span>{v === true ? <Badge tone="green">active</Badge> : <Badge>{v}</Badge>}</li>)}</ul>
          <p className="mt-2 text-xs text-zinc-500">Webhooks: POST /webhooks/rfid, /webhooks/biometric, /webhooks/face — HMAC-SHA256 signed (X-Timestamp, X-Signature). See tools/send_rfid.py.</p>
        </Card>
        <Card title="Demo tools">
          <div className="flex flex-wrap gap-2">
            <Button size="sm" onClick={() => run('/api/setup/run-detection?days=1')}>Re-run detection (today + ML)</Button>
            <Button size="sm" variant="danger" onClick={() => confirm('Wipe ALL data and regenerate the demo month?') && run('/api/setup/reseed')}>Reset demo data</Button>
          </div>
          <p className="mt-2 text-xs text-zinc-500">Status: reseed <b>{st.data?.reseed}</b> · detection <b>{st.data?.detect}</b></p>
          <SimGate />
        </Card>
      </div>
      <Card title="Data quality" className="mt-4">
        {dq.data && (
          <div className="grid gap-4 md:grid-cols-2 text-sm">
            <div><div className="mb-1 font-medium">Ingest errors</div>{dq.data.by_error.map(e => <div key={e.error} className="flex justify-between"><span>{e.error}</span><span>{e.count}</span></div>)}{!dq.data.by_error.length && <span className="text-zinc-500">None</span>}</div>
            <div><div className="mb-1 font-medium">Import batches</div>{dq.data.batches.map(b => <div key={b.id} className="flex justify-between text-xs"><span>{b.filename}</span><span>{b.ok} ok · {b.dup} dup · {b.err} err</span></div>)}</div>
          </div>
        )}
      </Card>
    </div>
  )
}

function UploadRow({ label, hint, onFile }) {
  return (
    <div>
      <label className="flex cursor-pointer items-center justify-between rounded-lg border border-dashed border-zinc-300 px-3 py-2 hover:bg-zinc-50">
        <span className="font-medium">{label}</span><span className="text-xs text-zinc-500">choose CSV</span>
        <input type="file" accept=".csv,text/csv" className="hidden" onChange={e => e.target.files[0] && onFile(e.target.files[0])} />
      </label>
      <div className="mt-0.5 font-mono text-[10px] break-all text-zinc-400">{hint}</div>
    </div>
  )
}

function SimGate() {
  const [q, setQ] = useState('')
  const [res, setRes] = useState(null)
  const people = useQuery({ queryKey: ['people-sim', q], queryFn: () => api(`/api/people?q=${encodeURIComponent(q)}&role=student&limit=8`), enabled: q.length > 1 })
  const send = async (pid, gate) => { const r = await api('/api/setup/simulate-gate', { method: 'POST', body: { person_ids: [pid], gate_id: gate, minutes_ago: 1 } }); setRes(`${r.sent} scan(s) at ${r.gate}: ${JSON.stringify(r.response)}`) }
  return (
    <div className="mt-3 border-t border-zinc-100 pt-3">
      <div className="mb-1 text-xs font-medium">Simulate an RFID gate scan (signed webhook)</div>
      <Input placeholder="student name" value={q} onChange={e => setQ(e.target.value)} className="w-full" />
      <ul className="mt-1 space-y-1 text-xs">{(people.data || []).map(p => (
        <li key={p.id} className="flex items-center justify-between">{p.name}
          <span className="space-x-1"><Button size="sm" variant="secondary" onClick={() => send(p.id, 'gate_main')}>Main gate</Button><Button size="sm" variant="secondary" onClick={() => send(p.id, 'gate_sports')}>Sports gate (far)</Button></span></li>))}</ul>
      {res && <p className="mt-1 break-all text-[11px] text-zinc-500">{res}</p>}
    </div>
  )
}

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
function ShiftPolicy({ w, save }) {
  const set = (k, v) => save({ workforce: { [k]: v } })
  const num = (k, label, step = 1) => <span className="flex items-center gap-1.5">{label}<Input type="number" step={step} defaultValue={w[k]} className="w-20" onBlur={e => set(k, Number(e.target.value))} /></span>
  return (
    <div className="space-y-2 border-t border-zinc-100 pt-2">
      <div className="font-medium">Shift & pay rules</div>
      <div className="flex flex-wrap items-center gap-2">Shift
        <Input type="time" defaultValue={w.shift_start} className="w-28" onBlur={e => set('shift_start', e.target.value)} /> to
        <Input type="time" defaultValue={w.shift_end} className="w-28" onBlur={e => set('shift_end', e.target.value)} /></div>
      <div className="flex flex-wrap items-center gap-3">{num('grace_minutes', 'Late after (min)')}{num('early_leave_minutes', 'Early leave (min)')}{num('late_marks_per_half_day', 'Late marks per ½-day LOP')}</div>
      <div className="flex flex-wrap items-center gap-3">{num('full_day_hours', 'Full day (h)', 0.5)}{num('half_day_hours', 'Half day (h)', 0.5)}{num('overtime_after_hours', 'Overtime after (h)', 0.5)}</div>
      <div className="flex flex-wrap items-center gap-2">Weekly off
        {DAYS.map((d, i) => <label key={d} className="flex items-center gap-1 text-xs"><input type="checkbox" defaultChecked={w.weekly_off.includes(i)}
          onChange={e => set('weekly_off', e.target.checked ? [...new Set([...w.weekly_off, i])].sort() : w.weekly_off.filter(x => x !== i))} />{d}</label>)}</div>
      <div className="flex flex-wrap items-center gap-3">{num('habitual_late_alert', 'Alert at late marks')}{num('overtime_alert_hours', 'Alert at OT (h/month)')}{num('missing_punch_alert', 'Alert at missing punches')}</div>
      <p className="text-xs text-zinc-500">Hours = first gate punch-in to last punch-out. Under the half-day hours counts as absent (loss of pay). Approved sick, casual, earned leave and comp-off are paid; WFH and client visits are on duty.</p>
    </div>
  )
}
