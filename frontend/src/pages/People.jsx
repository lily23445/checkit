import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Check, Copy, UserPlus, X } from 'lucide-react'
import { api } from '../lib/api'
import { useAuth, useMode } from '../lib/auth'
import { L } from '../lib/format'
import { Badge, Button, Card, ErrorBox, Input, PageHeader, Select, Spinner } from '../components/ui'

const CAN_ADD = ['admin', 'capturer']

export default function People() {
  const s = useAuth()
  const [q, setQ] = useState('')
  const [adding, setAdding] = useState(false)
  const d = useQuery({ queryKey: ['people', q], queryFn: () => api(`/api/people?q=${encodeURIComponent(q)}&limit=100`) })
  const canAdd = CAN_ADD.includes(s?.user?.role)
  return (
    <div>
      <PageHeader title="People" sub="Per-person timeline, baseline, devices, cards, flags."
        actions={<>
          <Input placeholder="Search name or ID" value={q} onChange={e => setQ(e.target.value)} className="w-full sm:w-56" />
          {canAdd && <Button onClick={() => setAdding(true)}><UserPlus className="h-4 w-4" />Add person</Button>}
        </>} />
      {adding && <AddPerson onClose={() => setAdding(false)} />}
      {d.isLoading ? <Spinner /> : (
        <Card pad={false}>
          <table className="w-full text-sm">
            <thead className="bg-zinc-50 text-left text-xs text-zinc-500"><tr><th className="px-3 py-2">Name</th><th>ID</th><th>Role</th><th>Dept</th><th>Group</th><th>Residence</th></tr></thead>
            <tbody>{d.data.map(p => (
              <tr key={p.id} className="border-t border-zinc-100 hover:bg-zinc-50">
                <td className="px-3 py-1.5"><Link className="font-medium hover:underline" to={`/people/${p.id}`}>{p.name}</Link></td>
                <td className="text-zinc-500">{p.external_id}</td><td>{p.role}</td><td>{p.department}</td><td>{p.group_id}</td>
                <td>{p.residence === 'hostel' ? <Badge tone="violet">hostel</Badge> : 'day'}{p.is_minor && <Badge tone="amber" className="ml-1">minor</Badge>}</td>
              </tr>))}</tbody>
          </table>
        </Card>
      )}
    </div>
  )
}

const ROLE_LABEL = mode => ({ subject: L(mode, 'subject'), capturer: L(mode, 'capturer'), reviewer: L(mode, 'reviewer'), oversight: L(mode, 'oversight'), admin: 'Administrator' })

function AddPerson({ onClose }) {
  const mode = useMode()
  const qc = useQueryClient()
  const opts = useQuery({ queryKey: ['people-new-options'], queryFn: () => api('/api/people/new-options') })
  const [f, setF] = useState({ name: '', external_id: '', email: '', role: 'subject', department: '', group_id: '', residence: 'day', password: '', course_ids: [] })
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(null)
  const [copied, setCopied] = useState(false)
  const set = k => e => setF({ ...f, [k]: e?.target ? e.target.value : e })
  const o = opts.data
  const dept = f.department || o?.default_department || ''
  const isStudent = f.role === 'subject'
  const showResidence = isStudent && mode !== 'organization'  // day scholar / hostel is a college idea
  const toggleCourse = id => setF({ ...f, course_ids: f.course_ids.includes(id) ? f.course_ids.filter(x => x !== id) : [...f.course_ids, id] })
  // Only offer classes for the chosen division (fall back to the department, then all).
  const shownCourses = (o?.courses || []).filter(c => f.group_id ? c.group_id === f.group_id : (dept ? (c.group_id || '').startsWith(dept) : true))
  // Changing the division invalidates the previous class picks.
  const setGroup = e => setF({ ...f, group_id: e?.target ? e.target.value : e, course_ids: [] })
  const setDept = e => setF({ ...f, department: e?.target ? e.target.value : e, group_id: '', course_ids: [] })

  const submit = async e => {
    e.preventDefault()
    setErr(null); setBusy(true)
    try {
      const r = await api('/api/people', { method: 'POST', body: {
        ...f, department: f.role === 'admin' ? null : dept || null,
        group_id: isStudent ? f.group_id || null : null, residence: showResidence ? f.residence : null,
        password: f.password || null,
      } })
      setDone(r)
      qc.invalidateQueries({ queryKey: ['people'] })
    } catch (x) { setErr(x) } finally { setBusy(false) }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-zinc-900/40 sm:items-center sm:p-4" onClick={onClose}>
      <div className="max-h-[92vh] w-full overflow-y-auto rounded-t-2xl bg-white shadow-xl sm:max-w-lg sm:rounded-2xl" onClick={e => e.stopPropagation()}>
        <div className="sticky top-0 flex items-center justify-between border-b border-zinc-100 bg-white px-5 py-4">
          <h2 className="text-[15px] font-semibold">{done ? 'Account created' : `Add ${o?.roles?.length === 1 ? L(mode, 'subject').toLowerCase() : 'person'}`}</h2>
          <button onClick={onClose} className="rounded-md p-1.5 text-zinc-500 hover:bg-zinc-100" aria-label="Close"><X className="h-4 w-4" /></button>
        </div>

        {done ? (
          <div className="space-y-4 p-5 text-sm">
            <p><span className="font-medium">{done.person.name}</span> ({done.person.external_id}) can now sign in{done.enrolled_in ? ` and is enrolled in ${done.enrolled_in} class${done.enrolled_in > 1 ? 'es' : ''}` : ''}.</p>
            <div className="rounded-xl bg-zinc-50 p-4">
              <div className="text-xs text-zinc-500">Email</div>
              <div className="font-medium">{done.user.email}</div>
              {done.temporary_password && <>
                <div className="mt-3 text-xs text-zinc-500">Temporary password (shown only once)</div>
                <div className="flex items-center gap-2">
                  <code className="rounded bg-white px-2 py-1 font-mono ring-1 ring-zinc-200">{done.temporary_password}</code>
                  <Button size="sm" variant="secondary" onClick={() => { navigator.clipboard?.writeText(`${done.user.email} / ${done.temporary_password}`); setCopied(true) }}>
                    {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}{copied ? 'Copied' : 'Copy'}
                  </Button>
                </div>
              </>}
            </div>
            <div className="flex gap-2">
              <Button variant="secondary" className="flex-1" onClick={() => { setDone(null); setCopied(false); setF({ ...f, name: '', external_id: '', email: '', password: '' }) }}>Add another</Button>
              <Button className="flex-1" onClick={onClose}>Done</Button>
            </div>
          </div>
        ) : !o ? <Spinner /> : (
          <form onSubmit={submit} className="space-y-3 p-5 text-sm">
            <Field label="Full name"><Input required value={f.name} onChange={set('name')} className="w-full" placeholder="Aarav Mehta" /></Field>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label={mode === 'organization' ? 'Employee ID' : 'Roll number'}><Input required value={f.external_id} onChange={set('external_id')} className="w-full" placeholder="2024ITA041" /></Field>
              <Field label="Email (used to sign in)"><Input required type="email" value={f.email} onChange={set('email')} className="w-full" placeholder="name@institution.edu" /></Field>
            </div>
            {o.roles.length > 1 && (
              <Field label="Role"><Select value={f.role} onChange={set('role')} className="w-full" options={o.roles.map(r => ({ value: r, label: ROLE_LABEL(mode)[r] || r }))} /></Field>
            )}
            {f.role !== 'admin' && (
              <div className={`grid gap-3 ${showResidence ? 'sm:grid-cols-3' : isStudent ? 'sm:grid-cols-2' : 'sm:grid-cols-1'}`}>
                <Field label="Department"><Select value={dept} onChange={setDept} className="w-full" options={[{ value: '', label: '—' }, ...o.departments.map(x => ({ value: x, label: x }))]} /></Field>
                {isStudent && <>
                  <Field label={mode === 'organization' ? 'Team' : 'Division'}><Select value={f.group_id} onChange={setGroup} className="w-full" options={[{ value: '', label: '—' }, ...o.groups.filter(g => !dept || g.startsWith(dept)).map(x => ({ value: x, label: x }))]} /></Field>
                  {showResidence && <Field label="Residence"><Select value={f.residence} onChange={set('residence')} className="w-full" options={[{ value: 'day', label: 'Day scholar' }, { value: 'hostel', label: 'Hostel' }]} /></Field>}
                </>}
              </div>
            )}
            {f.role === 'subject' && o.courses.length > 0 && (
              <Field label="Enrol in classes" group>
                {shownCourses.length === 0 ? (
                  <p className="rounded-lg px-1 py-2 text-zinc-500 ring-1 ring-zinc-200">
                    {f.group_id ? 'No classes for this division.' : 'Pick a division to see its classes.'}
                  </p>
                ) : (
                  <div className="scroll-thin max-h-40 space-y-1 overflow-y-auto rounded-lg p-2 ring-1 ring-zinc-200">
                    {shownCourses.map(c => (
                      <label key={c.id} className="flex items-center gap-2 rounded px-1 py-1 hover:bg-zinc-50">
                        <input type="checkbox" checked={f.course_ids.includes(c.id)} onChange={() => toggleCourse(c.id)} />
                        <span className="font-medium">{c.code}</span><span className="truncate text-zinc-500">{c.name}</span>
                      </label>
                    ))}
                  </div>
                )}
              </Field>
            )}
            <Field label="Password" hint="Leave blank to generate a temporary one">
              <Input type="password" minLength={8} value={f.password} onChange={set('password')} className="w-full" placeholder="At least 8 characters" autoComplete="new-password" />
            </Field>
            <div role="alert" className="[&>div]:mb-0"><ErrorBox error={err || opts.error} /></div>
            <Button size="lg" className="w-full" disabled={busy}>{busy ? 'Creating…' : 'Create account'}</Button>
          </form>
        )}
      </div>
    </div>
  )
}

function Field({ label, hint, group, children }) {
  const Tag = group ? 'fieldset' : 'label'
  const Cap = group ? 'legend' : 'span'
  return (
    <Tag className="block">
      <Cap className="mb-1 block text-xs font-medium text-zinc-600">{label}{hint && <span className="ml-1 font-normal text-zinc-400">· {hint}</span>}</Cap>
      {children}
    </Tag>
  )
}
