import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { ShieldCheck } from 'lucide-react'
import { api, setSession } from '../lib/api'
import { Button, ErrorBox, Input } from '../components/ui'

const ROLE_ORDER = { admin: 0, oversight: 1, reviewer: 2, capturer: 3 }
const ROLE_TXT = { admin: 'Admin (setup)', oversight: 'Dean / oversight', reviewer: 'Dept admin (reviews flags)', capturer: 'Teacher (captures)' }

export default function Login() {
  const nav = useNavigate()
  const [params] = useSearchParams()
  const next = params.get('next')
  const [q, setQ] = useState('')
  const [err, setErr] = useState(null)
  const [email, setEmail] = useState('')
  const [pw, setPw] = useState('')
  const users = useQuery({ queryKey: ['demo-users', q], queryFn: () => api(`/api/auth/demo-users?q=${encodeURIComponent(q)}`) })

  const done = (s) => {
    setSession(s)
    const r = s.user.role
    nav(next || (r === 'subject' ? '/checkin' : r === 'capturer' ? '/capture' : '/dashboard'), { replace: true })
  }
  const demo = async (id) => { try { done(await api('/api/auth/demo-login', { method: 'POST', body: { user_id: id } })) } catch (e) { setErr(e) } }
  const login = async (e) => { e.preventDefault(); try { done(await api('/api/auth/login', { method: 'POST', body: { email, password: pw } })) } catch (e) { setErr(e) } }

  const staff = (users.data?.staff || []).slice().sort((a, b) => (ROLE_ORDER[a.role] ?? 9) - (ROLE_ORDER[b.role] ?? 9))
  const groups = {}
  staff.forEach(u => { (groups[u.role] ||= []).push(u) })

  return (
    <div className="min-h-full bg-slate-900 px-4 py-10">
      <div className="mx-auto max-w-4xl">
        <div className="mb-8 flex items-center gap-3 text-white">
          <ShieldCheck className="h-9 w-9 text-emerald-400" />
          <div>
            <h1 className="text-2xl font-semibold">CheckIt</h1>
            <p className="text-sm text-slate-400">AI-based attendance irregularity &amp; proxy detection — flags, not verdicts.</p>
          </div>
        </div>
        <ErrorBox error={err} />
        <div className="grid gap-4 md:grid-cols-2">
          <div className="rounded-xl bg-white p-5">
            <h2 className="mb-1 text-sm font-semibold">Demo: sign in as a role</h2>
            <p className="mb-3 text-xs text-slate-500">Seeded users. Real JWT sessions under the hood.</p>
            {Object.entries(groups).map(([role, us]) => (
              <div key={role} className="mb-3">
                <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-400">{ROLE_TXT[role] || role}</div>
                <div className="flex flex-wrap gap-1.5">
                  {us.slice(0, role === 'capturer' ? 6 : 10).map(u => (
                    <button key={u.id} onClick={() => demo(u.id)} className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-left text-xs hover:border-slate-400 hover:bg-slate-50">
                      <div className="font-medium">{u.name}</div>
                      {u.department && <div className="text-[10px] text-slate-500">{u.department}</div>}
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </div>
          <div className="space-y-4">
            <div className="rounded-xl bg-white p-5">
              <h2 className="mb-1 text-sm font-semibold">Student / employee</h2>
              <p className="mb-2 text-xs text-slate-500">Search by name or roll number, then sign in on the phone used to check in.</p>
              <Input placeholder="e.g. Riya or 2024CS" value={q} onChange={e => setQ(e.target.value)} className="mb-2 w-full" />
              <div className="max-h-64 space-y-1 overflow-y-auto">
                {(users.data?.subjects || []).map(u => (
                  <button key={u.id} onClick={() => demo(u.id)} className="flex w-full items-center justify-between rounded-lg px-2 py-1.5 text-left text-sm hover:bg-slate-50">
                    <span>{u.name}</span><span className="text-xs text-slate-400">{u.email.split('@')[0].toUpperCase()}</span>
                  </button>
                ))}
              </div>
            </div>
            <form onSubmit={login} className="rounded-xl bg-white p-5">
              <h2 className="mb-2 text-sm font-semibold">Email sign-in</h2>
              <Input placeholder="email" value={email} onChange={e => setEmail(e.target.value)} className="mb-2 w-full" />
              <Input placeholder="password" type="password" value={pw} onChange={e => setPw(e.target.value)} className="mb-2 w-full" />
              <Button className="w-full">Sign in</Button>
            </form>
          </div>
        </div>
      </div>
    </div>
  )
}
