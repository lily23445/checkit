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
            <p className="text-xs text-zinc-500">Same engine; mode switches labels and escalation paths only.</p>
            <div className="flex flex-wrap items-center gap-2">Public URL for QR codes
              <Input defaultValue={c.public_base_url || ''} placeholder={window.location.origin} onBlur={e => save({ public_base_url: e.target.value })} className="min-w-0 flex-1 basis-56" />
            </div>
            <p className="text-xs text-zinc-500">Set this to your HTTPS tunnel or LAN address (e.g. http://192.168.1.20:5173) so phones can open the check-in link.</p>
          </div>
        </Card>
        <Uploads onDone={m => { setErr(null); setMsg(m); qc.invalidateQueries() }} onError={setErr} />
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
            <div className="border-t border-zinc-100 pt-2">
              <div className="font-medium">Term and defaulter line</div>
              <div className="mt-1.5 flex flex-wrap items-center gap-2">Minimum attendance
                <Input type="number" min={1} max={100} defaultValue={c.min_attendance_percent} className="w-20" onBlur={e => save({ min_attendance_percent: Number(e.target.value) })} />%
                <span className="ml-2">Term ends</span>
                <Input type="date" defaultValue={c.term_end_date} className="w-40" onBlur={e => save({ term_end_date: e.target.value })} /></div>
              <p className="text-xs text-zinc-500">Students see what they must attend to stay above this line. Leave the date empty to assume the end of next month.</p>
            </div>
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

const TEMPLATES = {
  roster: ['person_id,name,role,residence,card_id,email', '2024CSA041,Riya Sharma,student,day,,riya@college.edu', 'T-CS-07,Prof. Mehta,teacher,day,,mehta@college.edu'],
  timetable: ['session_id,kind,course_code,course_name,room,start,end,capturer_id,enrolled_person_ids', ',class,CS301,Operating Systems,A-101,2027-01-05T09:00,2027-01-05T10:00,T-CS-07,'],
}
const downloadTemplate = (kind) => {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([TEMPLATES[kind].join('\n') + '\n'], { type: 'text/csv' }))
  a.download = `checkit-${kind}-template.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}
const NEW = '__new__'
// Mirrors the backend: a division is saved with its department in front (CS + SE-A -> CS-SE-A).
const fullDiv = (dept, div) => {
  const d = (dept || '').trim().toUpperCase(), v = (div || '').trim().toUpperCase().replace(/\s+/g, '-')
  return !v ? '' : d && !v.startsWith(d + '-') ? `${d}-${v}` : v
}

/** Uploads are saved into one department and, for students and classes, one division. */
function Uploads({ onDone, onError }) {
  const st = useQuery({ queryKey: ['structure'], queryFn: () => api('/api/setup/structure') })
  const [dept, setDept] = useState('')
  const [newDept, setNewDept] = useState('')
  const [div, setDiv] = useState('')
  const [newDiv, setNewDiv] = useState('')
  const [busy, setBusy] = useState(null)
  const [result, setResult] = useState(null)
  const depts = (st.data?.departments || []).filter(d => d.department)
  const deptVal = dept === NEW ? newDept.trim().toUpperCase() : dept
  const divs = depts.find(d => d.department === deptVal)?.divisions.filter(d => d.division) || []
  const divVal = div === NEW ? fullDiv(deptVal, newDiv) : div
  const pick = (d, v) => { setDept(d || ''); setDiv(v || ''); setNewDept(''); setNewDiv('') }

  const upload = async (kind, file) => {
    if (!deptVal) { onError(new Error('Pick the department first, so the upload is saved in the right place.')); return }
    if (kind === 'timetable' && !divVal) { onError(new Error('Pick the division this timetable is for. Its students are enrolled in every subject automatically.')); return }
    const f = new FormData(); f.append('file', file); f.append('department', deptVal); f.append('division', divVal)
    setBusy(kind); setResult(null)
    try {
      const r = await api(`/api/setup/${kind}`, { method: 'POST', form: f })
      const where = [r.department, r.division].filter(Boolean).join(' · ')
      setResult({ kind, ...r, where })
      onDone(kind === 'roster' ? `Saved ${r.ok} people into ${where}.` : `Saved ${r.ok} classes into ${where}${r.enrolled ? `, ${r.enrolled} new enrolments` : ''}.`)
    } catch (e) { onError(e) } finally { setBusy(null) }
  }

  const importAttendance = async (file) => {
    const fd = new FormData(); fd.append('file', file)
    try { const r = await api('/api/setup/events-csv', { method: 'POST', form: fd }); onDone(`Attendance imported: ${r.created} new, ${r.duplicates} duplicates, ${r.errors} errors.`) } catch (e) { onError(e) }
  }

  return (
    <Card title="Uploads by department and division" className="lg:col-span-2">
      <div className="grid gap-5 text-sm xl:grid-cols-2">
        <div className="space-y-3">
          <div className="grid gap-2 sm:grid-cols-2">
            <label className="space-y-1"><span className="text-xs font-medium text-zinc-600">Department</span>
              <Select className="w-full" value={dept} onChange={v => { setDept(v); setDiv('') }} options={[{ value: '', label: 'Choose…' }, ...depts.map(d => ({ value: d.department, label: d.department })), { value: NEW, label: '+ New department' }]} />
              {dept === NEW && <Input className="w-full" autoFocus placeholder="e.g. MECH" value={newDept} onChange={e => setNewDept(e.target.value)} />}
            </label>
            <label className="space-y-1"><span className="text-xs font-medium text-zinc-600">Division</span>
              <Select className="w-full" value={div} onChange={setDiv} options={[{ value: '', label: 'Whole department (teachers, staff)' }, ...divs.map(d => ({ value: d.division, label: d.division })), ...(deptVal ? [{ value: NEW, label: '+ New division' }] : [])]} />
              {div === NEW && <Input className="w-full" autoFocus placeholder="e.g. SE-A (year-division)" value={newDiv} onChange={e => setNewDiv(e.target.value)} />}
            </label>
          </div>
          <div className="rounded-lg bg-zinc-50 px-3 py-2 text-xs text-zinc-600">
            Saving into <span className="font-semibold text-zinc-900">{deptVal || '—'}</span>{divVal && <> · <span className="font-semibold text-zinc-900">{divVal}</span></>}.
            {' '}Rows that name their own department or group_id keep it.
          </div>
          <UploadRow label="Roster" busy={busy === 'roster'} onTemplate={() => downloadTemplate('roster')}
            hint={divVal ? `Students of ${divVal} (teachers in the sheet go to ${deptVal})` : 'Teachers and staff of the department'} onFile={f => upload('roster', f)} />
          <UploadRow label="Timetable" busy={busy === 'timetable'} onTemplate={() => downloadTemplate('timetable')}
            hint={divVal ? `Classes of ${divVal}; all its students are enrolled in each subject` : 'Pick a division first'} onFile={f => upload('timetable', f)} />
          <UploadRow label="Attendance (ERP/CSV)" hint="roll_no,session_id,status,timestamp: whole institution; re-imports are idempotent" onFile={importAttendance} />
          {result?.errors?.length > 0 && (
            <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-900">
              <div className="font-medium">{result.errors.length} row{result.errors.length === 1 ? '' : 's'} not saved</div>
              <ul className="mt-1 max-h-32 overflow-y-auto">{result.errors.map((e, i) => <li key={i}>Row {e.row}: {e.error}</li>)}</ul>
            </div>
          )}
        </div>
        <div className="min-w-0">
          <div className="mb-1.5 text-xs font-medium text-zinc-600">What's uploaded (click a row to upload into it)</div>
          {st.isLoading ? <Spinner /> : (
            <div className="max-h-80 overflow-auto rounded-lg ring-1 ring-zinc-200">
              <table className="w-full text-xs">
                <thead className="sticky top-0 bg-zinc-50 text-left text-zinc-500"><tr><th className="px-3 py-2 font-medium">Division</th><th className="px-2 py-2 text-right font-medium">Students</th><th className="px-2 py-2 text-right font-medium">Subjects</th><th className="px-3 py-2 text-right font-medium">Classes ahead</th></tr></thead>
                <tbody className="divide-y divide-zinc-100">
                  {(st.data?.departments || []).map(d => [
                    <tr key={`d-${d.department}`} className="cursor-pointer bg-white hover:bg-zinc-50" onClick={() => pick(d.department, '')}>
                      <td className="px-3 py-2 font-semibold text-zinc-900" colSpan={4}>{d.department || 'No department'}{d.teachers ? <span className="ml-2 font-normal text-zinc-500">{d.teachers} teachers/staff</span> : null}</td>
                    </tr>,
                    ...d.divisions.map(v => (
                      <tr key={`${d.department}-${v.division}`} onClick={() => d.department && pick(d.department, v.division)}
                        className={'cursor-pointer hover:bg-brand-50 ' + (deptVal === d.department && divVal === v.division && v.division ? 'bg-brand-50' : '')}>
                        <td className="px-3 py-1.5 pl-6 text-zinc-700">{v.division || 'No division'}</td>
                        <td className="px-2 py-1.5 text-right tabular-nums">{v.students}</td>
                        <td className="px-2 py-1.5 text-right tabular-nums">{v.subjects}</td>
                        <td className={'px-3 py-1.5 text-right tabular-nums ' + (v.students && !v.upcoming_classes ? 'text-amber-700' : '')}>{v.upcoming_classes || (v.students ? 'none yet' : 0)}</td>
                      </tr>)),
                  ])}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </Card>
  )
}

function UploadRow({ label, hint, onFile, onTemplate, busy }) {
  return (
    <div>
      <label className="flex cursor-pointer items-center justify-between gap-2 rounded-lg border border-dashed border-zinc-300 px-3 py-2 hover:bg-zinc-50">
        <span className="font-medium">{label}</span>
        <span className="text-xs text-zinc-500">{busy ? 'Saving…' : 'choose CSV or Excel'}</span>
        <input type="file" accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" className="hidden" disabled={busy}
          onChange={e => { const f = e.target.files[0]; e.target.value = ''; f && onFile(f) }} />
      </label>
      <div className="mt-0.5 flex items-center justify-between gap-2 text-[11px] text-zinc-500">
        <span>{hint}</span>
        {onTemplate && <button type="button" onClick={onTemplate} className="shrink-0 text-brand-600 hover:underline">Template</button>}
      </div>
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
