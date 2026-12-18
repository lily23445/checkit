import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import { AlertTriangle, Camera, Check, ClipboardList, FileQuestion, FileSpreadsheet, Loader2, QrCode, UserPlus, X } from 'lucide-react'
import { api, deviceKey } from '../lib/api'
import { fmtTime, L } from '../lib/format'
import { useAuth, useMode } from '../lib/auth'
import { Badge, Button, Card, ErrorBox, PageHeader, Select, Spinner, StatusBadge, cx } from '../components/ui'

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
  const [reg, setReg] = useState(null) // { session, file }
  const [sheet, setSheet] = useState(null) // { session, file }

  const startQr = async (sid) => { try { await api(`/api/capture/qr/${sid}/start`, { method: 'POST' }); nav(`/capture/qr/${sid}`) } catch (e) { setErr(e) } }
  const adhoc = async () => {
    try {
      const ses = await api('/api/sessions/adhoc', { method: 'POST', body: { course_id: course, room_id: room, minutes: 60 } })
      await startQr(ses.id)
    } catch (e) { setErr(e) }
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
                  <label className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-zinc-300 px-2.5 py-1 text-xs"><Camera className="h-3.5 w-3.5" />Register photo/PDF
                    <input type="file" accept="image/*,application/pdf,.pdf" className="hidden" onChange={e => { const f = e.target.files[0]; e.target.value = ''; f && setReg({ session: x, file: f }) }} /></label>
                  <label className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-zinc-300 px-2.5 py-1 text-xs"><FileSpreadsheet className="h-3.5 w-3.5" />Upload CSV/Excel
                    <input type="file" accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" className="hidden" onChange={e => { const f = e.target.files[0]; e.target.value = ''; f && setSheet({ session: x, file: f }) }} /></label>
                  <Button size="sm" variant="ghost" onClick={() => change(x.id)}>Report change</Button>
                </td>
              </tr>))}
              {!sessions.data.length && <tr><td className="p-6 text-center text-zinc-500">No sessions today. Start an ad-hoc one above.</td></tr>}
            </tbody>
          </table>
        )}
      </Card>
      {reg && <RegisterReview session={reg.session} file={reg.file} onClose={(saved) => { setReg(null); if (saved != null) setMsg(`Register saved: ${saved} marked present.`); qc.invalidateQueries({ queryKey: ['my-sessions'] }) }} />}
      {sheet && <SheetUpload session={sheet.session} file={sheet.file} onClose={() => { setSheet(null); qc.invalidateQueries({ queryKey: ['my-sessions'] }) }} />}
      {roll && <RollCall session={roll} onClose={() => { setRoll(null); qc.invalidateQueries({ queryKey: ['my-sessions'] }) }} />}
    </div>
  )
}

function SheetUpload({ session, file, onClose }) {
  const upload = useQuery({
    queryKey: ['attendance-sheet', session.id, file.name, file.size, file.lastModified],
    queryFn: async () => {
      const form = new FormData()
      form.append('file', file)
      return api(`/api/capture/sessions/${session.id}/attendance-sheet`, { method: 'POST', form })
    },
    staleTime: Infinity, gcTime: 0, retry: false, refetchOnWindowFocus: false,
  })
  const result = upload.data
  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-zinc-900/40 p-4 backdrop-blur-[2px]" onClick={onClose}>
      <div className="w-full max-w-xl rounded-2xl bg-white p-6 shadow-2xl" onClick={e => e.stopPropagation()}>
        <h3 className="text-base font-semibold text-zinc-900">Attendance sheet — {session.course_code}</h3>
        <p className="mt-1 text-sm text-zinc-500">{file.name}</p>
        {upload.isLoading && <p className="py-8 text-center text-sm text-zinc-500">Importing attendance…</p>}
        {upload.error && <div className="mt-4"><ErrorBox error={upload.error} /></div>}
        {result && (
          <div className="mt-4 space-y-3">
            <p className="text-sm text-zinc-700">
              {result.created} mark{result.created === 1 ? '' : 's'} imported · {result.duplicate} duplicate{result.duplicate === 1 ? '' : 's'} · {result.skipped_absent} absent row{result.skipped_absent === 1 ? '' : 's'} skipped.
            </p>
            {result.unmatched.length > 0 && (
              <div className="rounded-lg border border-amber-200 bg-amber-50 p-3">
                <p className="text-sm font-medium text-amber-900">Not in this session’s roster — not imported</p>
                <ul className="mt-1 max-h-32 overflow-y-auto text-xs text-amber-900">
                  {result.unmatched.map((row, i) => <li key={`${row.row}-${i}`}>Row {row.row}: {row.external_id}{row.name ? ` · ${row.name}` : ''}</li>)}
                </ul>
              </div>
            )}
            {result.errors.length > 0 && (
              <div className="rounded-lg border border-rose-200 bg-rose-50 p-3">
                <p className="text-sm font-medium text-rose-900">Rows needing correction</p>
                <ul className="mt-1 max-h-32 overflow-y-auto text-xs text-rose-900">
                  {result.errors.map((row, i) => <li key={`${row.row}-${i}`}>Row {row.row}: {row.error}</li>)}
                </ul>
              </div>
            )}
            {result.errors.length === 0 && result.unmatched.length === 0 && <p className="text-xs text-emerald-700">All sheet IDs matched the enrolled roster.</p>}
          </div>
        )}
        <div className="mt-5 flex justify-end"><Button variant="secondary" onClick={onClose}>Close</Button></div>
      </div>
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

function parseUnmatched(line, idx) {
  const toks = line.trim().split(/\s+/).filter(Boolean)
  const last = (toks[toks.length - 1] || '').toUpperCase()
  let status = 'present'
  if (['A', 'AB', 'ABS', 'ABSENT', 'X'].includes(last)) { status = 'absent'; toks.pop() }
  else if (['P', 'PR', 'PRESENT', 'PRES', '✓', '✔', 'V'].includes(last)) { status = 'present'; toks.pop() }
  if (toks.length > 1 && /^\d{1,3}$/.test(toks[0])) toks.shift() // drop serial number
  const rollIdx = toks.findIndex(t => /\d{3,}/.test(t) && !/^\d{4}-\d{2}-\d{2}$/.test(t))
  const external_id = rollIdx >= 0 ? toks.splice(rollIdx, 1)[0] : `NEW-${idx + 1}`
  const name = toks.join(' ') || external_id
  return { id: `new_${idx}`, external_id, name, status, include: true, line }
}

/** Register photo → OCR → teacher reviews every row → only confirmed "present" rows become marks. */
function RegisterReview({ session, file, onClose }) {
  const [err, setErr] = useState(null)
  const [pick, setPick] = useState(null) // person_id -> 'present' | 'absent' | null
  const [addNew, setAddNew] = useState(false)
  const [newRows, setNewRows] = useState([])
  const [saving, setSaving] = useState(false)
  const [preview, setPreview] = useState(null)
  useEffect(() => { const u = URL.createObjectURL(file); setPreview(u); return () => URL.revokeObjectURL(u) }, [file])
  // useQuery dedupes the (slow) OCR call, so dev StrictMode doesn't read the photo twice
  const ocr = useQuery({
    queryKey: ['register-ocr', session.id, file.name, file.size, file.lastModified],
    queryFn: async () => {
      const f = new FormData(); f.append('file', file)
      const r = await api(`/api/capture/register/upload?session_id=${session.id}`, { method: 'POST', form: f })
      if (!r.ok) throw new Error(r.message || 'Could not read this photo.')
      return r
    },
    staleTime: Infinity, gcTime: 0, retry: false, refetchOnWindowFocus: false,
  })
  const res = ocr.data
  useEffect(() => {
    if (res && !pick) {
      setPick(Object.fromEntries([...res.rows.map(x => [x.person_id, ['present', 'absent'].includes(x.status) ? x.status : null]), ...res.missing.map(m => [m.person_id, 'absent'])]))
      const parsed = (res.unmatched_lines || []).filter(l => !/^(date|attendance\s+register)\b/i.test(l.trim())).map(parseUnmatched)
      setNewRows(parsed)
    }
  }, [res, pick])

  const rows = res?.rows || []
  const pk = pick || {}
  const unresolved = rows.filter(r => !pk[r.person_id]).length
  const newPresent = addNew ? newRows.filter(n => n.include && n.status === 'present').length : 0
  const nPresent = Object.values(pk).filter(v => v === 'present').length + newPresent
  const save = async () => {
    setSaving(true); setErr(null)
    try {
      const out = [...rows.map(r => ({ person_id: r.person_id, status: pick[r.person_id] || 'absent', match_score: r.match_score, edited: (pick[r.person_id] || 'absent') !== r.status })),
        ...res.missing.filter(m => pick[m.person_id] === 'present').map(m => ({ person_id: m.person_id, status: 'present', match_score: 0, edited: true }))]
      const new_students = addNew ? newRows.filter(n => n.include).map(({ external_id, name, status }) => ({ external_id, name, status })) : []
      const r = await api('/api/capture/register/confirm', { method: 'POST', body: { session_id: session.id, rows: out, new_students } })
      onClose(r.created ?? nPresent)
    } catch (e) { setErr(e); setSaving(false) }
  }
  const Toggle = ({ id }) => (
    <div className="inline-flex rounded-lg bg-zinc-100 p-0.5 text-xs font-semibold">
      {[['present', 'P', 'bg-emerald-600 text-white'], ['absent', 'A', 'bg-zinc-700 text-white']].map(([v, l, on]) => (
        <button key={v} onClick={() => setPick(p => ({ ...p, [id]: v }))} title={v === 'present' ? 'Present' : 'Absent'}
          className={cx('h-7 w-8 rounded-md transition', pick[id] === v ? on + ' shadow-sm' : 'text-zinc-500 hover:text-zinc-900')}>{l}</button>
      ))}
    </div>
  )

  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-zinc-900/40 p-4 backdrop-blur-[2px]" onClick={() => !saving && onClose()}>
      <div className="flex max-h-[90vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl" onClick={e => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-4 border-b border-zinc-100 px-6 py-4">
          <div>
            <h3 className="text-base font-semibold text-zinc-900">Check the register — {res?.session_title || session.course_code}</h3>
            <p className="mt-0.5 text-sm text-zinc-500">We read the photo for you. Flip any row that's wrong; nothing is saved until you confirm.</p>
          </div>
          <button onClick={() => onClose()} disabled={saving} className="rounded-md p-1.5 text-zinc-400 hover:bg-zinc-100 hover:text-zinc-700" aria-label="Close"><X className="h-4 w-4" /></button>
        </div>

        {ocr.isLoading && <div className="flex flex-col items-center gap-3 px-6 py-16 text-sm text-zinc-500"><Loader2 className="h-6 w-6 animate-spin text-brand-600" />Reading the register… this can take a few seconds.</div>}
        {ocr.error && <div className="px-6 py-6"><ErrorBox error={ocr.error} /><Button variant="secondary" onClick={() => onClose()}>Close</Button></div>}

        {res && pick && (
          <div className="grid min-h-0 flex-1 md:grid-cols-[280px_minmax(0,1fr)]">
            <div className="hidden min-h-0 overflow-y-auto border-r border-zinc-100 bg-zinc-50 p-4 md:block">
              {preview && (/pdf$/i.test(file.type) || /\.pdf$/i.test(file.name)
                ? <object data={preview} type="application/pdf" aria-label="Uploaded register" className="h-[28rem] w-full rounded-lg ring-1 ring-zinc-200" />
                : <img src={preview} alt="Uploaded register" className="w-full rounded-lg ring-1 ring-zinc-200" />)}
              <div className="mt-4 grid grid-cols-2 gap-2 text-center">
                <SumBox n={res.summary.present} l="read as present" c="text-emerald-600" />
                <SumBox n={res.summary.absent} l="read as absent" />
                <SumBox n={res.summary.unclear + res.summary.blank} l="need a look" c={res.summary.unclear + res.summary.blank ? 'text-amber-600' : ''} />
                <SumBox n={res.missing.length} l="not on the sheet" c={res.missing.length ? 'text-rose-600' : ''} />
              </div>
              <p className="mt-3 text-[11px] text-zinc-400">Read with the {res.engine} OCR engine.</p>
            </div>
            <div className="min-h-0 overflow-y-auto">
              {unresolved > 0 && <div className="sticky top-0 z-10 flex items-center gap-2 border-b border-amber-200 bg-amber-50 px-5 py-2.5 text-sm text-amber-900"><AlertTriangle className="h-4 w-4 shrink-0" />{unresolved} row{unresolved > 1 ? 's' : ''} couldn't be read. Choose P or A for each (highlighted below).</div>}
              <ul className="divide-y divide-zinc-100">
                {rows.map(r => {
                  const unclear = !['present', 'absent'].includes(r.status)
                  const changed = pick[r.person_id] && !unclear && pick[r.person_id] !== r.status
                  return (
                    <li key={r.person_id + r.line} className={cx('flex items-center gap-3 px-5 py-2.5', unclear && !pick[r.person_id] && 'bg-amber-50/70', unclear && pick[r.person_id] && 'bg-amber-50/30')}>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2">
                          <span className="truncate text-sm font-medium text-zinc-900">{r.name}</span>
                          <span className="text-xs text-zinc-400">{r.external_id}</span>
                          {r.duplicate && <Badge tone="red">Appears twice</Badge>}
                          {changed && <Badge tone="blue">Changed by you</Badge>}
                        </div>
                        {(unclear || r.note) && <div className="mt-0.5 text-xs text-amber-700">{r.note || 'No clear mark next to this name.'}</div>}
                        {!unclear && r.match_score < 0.9 && <div className="mt-0.5 text-xs text-zinc-500">Matched by {r.matched_by === 'roll' ? 'roll number' : 'name'} ({Math.round(r.match_score * 100)}% sure) from "{r.line}"</div>}
                      </div>
                      <Toggle id={r.person_id} />
                    </li>
                  )
                })}
              </ul>
              {newRows.length > 0 && (
                <div className="border-t border-amber-200 bg-amber-50/40">
                  <div className="flex flex-wrap items-center justify-between gap-2 px-5 pt-4 pb-2">
                    <div>
                      <div className="flex items-center gap-2 text-sm font-medium text-zinc-900">
                        <UserPlus className="h-4 w-4 text-amber-600" />New / not enrolled in this class ({newRows.length})
                      </div>
                      <p className="text-xs text-zinc-600">These students are not in the roster — do you want to add &amp; mark them?</p>
                    </div>
                    <Button size="sm" variant={addNew ? 'secondary' : 'primary'} onClick={() => setAddNew(v => !v)}>
                      {addNew ? 'Cancel adding' : 'Add & mark them'}
                    </Button>
                  </div>
                  <ul className="mt-1 divide-y divide-amber-100">
                    {newRows.map((n, idx) => (
                      <li key={n.id} className="flex items-center gap-3 px-5 py-2.5">
                        {addNew && (
                          <input type="checkbox" checked={n.include}
                            onChange={e => setNewRows(rs => rs.map((x, i) => i === idx ? { ...x, include: e.target.checked } : x))}
                            className="h-4 w-4 rounded border-zinc-300 text-brand-600" />
                        )}
                        <div className="min-w-0 flex-1">
                          <span className="text-sm font-medium text-zinc-900">{n.name}</span>{' '}
                          <span className="text-xs text-zinc-500">{n.external_id}</span>
                          <div className="truncate text-[11px] text-zinc-400">Read from "{n.line}"</div>
                        </div>
                        {addNew && n.include && (
                          <div className="inline-flex rounded-lg bg-zinc-100 p-0.5 text-xs font-semibold">
                            {[['present', 'P', 'bg-emerald-600 text-white'], ['absent', 'A', 'bg-zinc-700 text-white']].map(([v, l, on]) => (
                              <button key={v} onClick={() => setNewRows(rs => rs.map((x, i) => i === idx ? { ...x, status: v } : x))}
                                className={cx('h-7 w-8 rounded-md transition', n.status === v ? on + ' shadow-sm' : 'text-zinc-500 hover:text-zinc-900')}>{l}</button>
                            ))}
                          </div>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {res.missing.length > 0 && (
                <div className="border-t border-zinc-200 bg-zinc-50/60">
                  <div className="flex items-center gap-2 px-5 pt-4 pb-1 text-sm font-medium text-zinc-900"><FileQuestion className="h-4 w-4 text-rose-500" />Enrolled but not found on the sheet</div>
                  <p className="px-5 text-xs text-zinc-500">Saved as absent unless you mark them present.</p>
                  <ul className="mt-1 divide-y divide-zinc-100">
                    {res.missing.map(m => (
                      <li key={m.person_id} className="flex items-center gap-3 px-5 py-2.5">
                        <div className="min-w-0 flex-1"><span className="text-sm font-medium text-zinc-900">{m.name}</span> <span className="text-xs text-zinc-400">{m.external_id}</span></div>
                        <Toggle id={m.person_id} />
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          </div>
        )}

        {res && pick && (
          <div className="flex flex-wrap items-center gap-3 border-t border-zinc-200 bg-zinc-50/80 px-6 py-4">
            <ErrorBox error={err} />
            <span className="text-xs text-zinc-500">{unresolved > 0 ? `${unresolved} unanswered row${unresolved > 1 ? 's' : ''} will be saved as absent.` : 'Every row has an answer.'} Marks from a register are still cross-checked like any other.</span>
            <div className="ml-auto flex gap-2">
              <Button variant="secondary" disabled={saving} onClick={() => onClose()}>Cancel</Button>
              <Button variant="success" disabled={saving || !nPresent} onClick={save}>{saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Check className="h-4 w-4" />}Save {nPresent} present</Button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
const SumBox = ({ n, l, c }) => <div className="rounded-lg bg-white px-2 py-2 ring-1 ring-zinc-200"><div className={cx('text-lg font-semibold tabular-nums', c || 'text-zinc-900')}>{n}</div><div className="text-[11px] leading-tight text-zinc-500">{l}</div></div>
