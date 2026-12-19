import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ArrowLeft, ChevronRight, Eye, Scale, Search, Settings, UserRound, Users } from 'lucide-react'
import { api, setSession } from '../lib/api'
import { L } from '../lib/format'
import { useModeChoice } from '../lib/mode'
import { ThemeToggle } from '../lib/theme'
import { Button, ErrorBox, Input, cx } from '../components/ui'
import { AudienceSwitch, Logo } from './Landing'

export const homeFor = (r) => r === 'subject' ? '/checkin' : r === 'capturer' ? '/capture' : r === 'admin' ? '/dashboard' : '/flags'

export default function Login() {
  const nav = useNavigate()
  const mode = useModeChoice()
  const [params] = useSearchParams()
  const next = params.get('next')
  const [q, setQ] = useState('')
  const [err, setErr] = useState(null)
  const [notice] = useState(() => {
    const r = sessionStorage.getItem('checkit.signinReason')
    sessionStorage.removeItem('checkit.signinReason')
    return r || (next?.startsWith('/checkin') ? 'Sign in to mark your attendance. Codes change every few seconds, so if it has expired by then, just scan the screen again.' : null)
  })
  const [open, setOpen] = useState(next?.startsWith('/checkin') ? 'subject' : null)
  const [showEmail, setShowEmail] = useState(false)
  const [email, setEmail] = useState('')
  const [pw, setPw] = useState('')
  const users = useQuery({ queryKey: ['demo-users', mode, q], queryFn: () => api(`/api/auth/demo-users?mode=${mode}&q=${encodeURIComponent(q)}`), retry: 2, refetchInterval: (query) => query.state.status === 'error' ? 5000 : false })

  const done = (s) => { setSession(s); nav(next || homeFor(s.user.role), { replace: true }) }
  const demo = async (id) => { try { done(await api('/api/auth/demo-login', { method: 'POST', body: { user_id: id } })) } catch (e) { setErr(e) } }
  const login = async (e) => { e.preventDefault(); try { done(await api('/api/auth/login', { method: 'POST', body: { email, password: pw } })) } catch (e) { setErr(e) } }

  const staff = users.data?.staff || []
  const byRole = r => staff.filter(u => u.role === r)
  const ROLES = [
    { role: 'reviewer', icon: Scale, title: L(mode, 'reviewer'), desc: 'Works through the review queue and confirms or dismisses each case.', tag: 'Start here' },
    { role: 'capturer', icon: Users, title: L(mode, 'capturer'), desc: `Takes attendance: projects a rotating QR or does a quick roll call.` },
    { role: 'subject', icon: UserRound, title: L(mode, 'subject'), desc: 'Checks in from their own phone and sees only their own record.' },
    { role: 'oversight', icon: Eye, title: L(mode, 'oversight'), desc: 'Sees everything, including cases raised about staff.' },
    { role: 'admin', icon: Settings, title: 'Administrator', desc: 'Connects data sources, the timetable and the location settings.' },
  ]

  return (
    <div className="grid min-h-full lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
      {/* left brand panel */}
      <aside className="relative hidden overflow-hidden bg-zinc-950 p-10 text-white lg:flex lg:flex-col">
        <div className="pointer-events-none absolute -top-32 -left-32 h-96 w-96 rounded-full bg-brand-600/30 blur-3xl" />
        <Link to="/" className="relative flex items-center gap-2"><Logo /><span className="text-lg font-semibold">CheckIt</span></Link>
        <div className="relative flex flex-1 flex-col items-center justify-center py-10 text-center">
          <img src="/logo.png" alt="" className="h-64 w-64 object-contain drop-shadow-[0_0_40px_rgba(34,211,238,0.2)]" />
          <div className="mt-2 max-w-sm">
            <p className="text-xl font-semibold text-cyan-600">Attendance insights, made clear.</p>
            <p className="mt-2 text-sm leading-relaxed text-zinc-400">Spot unusual patterns, follow the evidence, and make confident, human-led decisions.</p>
          </div>
        </div>
        <div className="relative mt-auto">
          <h2 className="text-3xl leading-tight font-semibold tracking-tight">Every mark, cross-checked.<br />Every decision, human.</h2>
          <p className="mt-4 max-w-sm text-zinc-400">{users.data?.tenant ? <>This demo of <span className="text-white">{users.data.tenant.name}</span> holds {users.data.subject_count} {L(mode, 'subjects').toLowerCase()} and their recent attendance, with planted proxy cases.</> : 'This demo holds recent attendance data with planted proxy cases.'} Pick a role to see the product from that person's side.</p>
        </div>
      </aside>

      {/* right */}
      <main className="flex flex-col bg-white px-5 py-8 sm:px-10">
        <div className="mb-10 flex items-center justify-between gap-3">
          <Link to="/" className="inline-flex items-center gap-1.5 text-sm text-zinc-500 hover:text-zinc-900"><ArrowLeft className="h-4 w-4" />Back</Link>
          <div className="flex items-center gap-2">
            <ThemeToggle />
            <AudienceSwitch mode={mode} />
          </div>
        </div>

        <div className="mx-auto w-full max-w-xl">
          <h1 className="text-2xl font-semibold tracking-tight">Choose how you want to explore</h1>
          <p className="mt-1 text-sm text-zinc-500">No password needed for the demo. You can switch roles at any time.</p>
          <div className="mt-6">
            {notice && <div role="status" className="mb-4 rounded-xl border border-sky-200 bg-sky-50 px-4 py-3 text-sm text-sky-800">{notice}</div>}
            {!showEmail && <ErrorBox error={err || users.error} />}
          </div>

          <div className="space-y-2.5">
            {ROLES.map(r => {
              const us = byRole(r.role)
              const isSub = r.role === 'subject'
              const expanded = open === r.role
              const first = us[0]
              return (
                <div key={r.role} className={cx('rounded-xl border transition', expanded ? 'border-brand-500 ring-4 ring-brand-50' : 'border-zinc-200 hover:border-zinc-300')}>
                  <button className="flex w-full items-center gap-4 p-4 text-left" onClick={() => isSub || us.length > 1 ? setOpen(expanded ? null : r.role) : first && demo(first.id)}>
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-zinc-100 text-zinc-700"><r.icon className="h-5 w-5" /></div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2"><span className="font-medium text-zinc-900">{r.title}</span>{r.tag && <span className="rounded-full bg-brand-50 px-2 py-0.5 text-[11px] font-medium text-brand-700">{r.tag}</span>}</div>
                      <div className="mt-0.5 text-sm text-zinc-500">{r.desc}</div>
                    </div>
                    <ChevronRight className={cx('h-4 w-4 shrink-0 text-zinc-400 transition', expanded && 'rotate-90')} />
                  </button>
                  {expanded && (
                    <div className="border-t border-zinc-100 p-3">
                      {isSub && (
                        <div className="relative mb-2">
                          <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-zinc-400" />
                          <Input autoFocus placeholder="Search name or roll number" value={q} onChange={e => setQ(e.target.value)} className="w-full pl-9" />
                        </div>
                      )}
                      <div className="scroll-thin grid max-h-64 gap-1 overflow-y-auto sm:grid-cols-2">
                        {(isSub ? users.data?.subjects || [] : us).slice(0, isSub ? 40 : 12).map(u => (
                          <button key={u.id} onClick={() => demo(u.id)} className="flex items-center justify-between gap-2 rounded-lg px-3 py-2 text-left text-sm hover:bg-zinc-50">
                            <span className="truncate font-medium text-zinc-800">{u.name}</span>
                            <span className="shrink-0 text-xs text-zinc-400">{isSub ? u.email.split('@')[0].toUpperCase() : u.department || ''}</span>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )
            })}
          </div>

          <div className="mt-8 border-t border-zinc-100 pt-6">
            {!showEmail ? (
              <button onClick={() => setShowEmail(true)} className="text-sm text-zinc-500 hover:text-zinc-900">Have an account? <span className="font-medium text-brand-600">Sign in with email</span></button>
            ) : (
              <form onSubmit={login} className="space-y-3">
                <Input placeholder="you@institution.edu" value={email} onChange={e => setEmail(e.target.value)} className="h-10 w-full" />
                <Input placeholder="Password" type="password" value={pw} onChange={e => setPw(e.target.value)} className="h-10 w-full" />
                <div role="alert"><ErrorBox error={err} /></div>
                <Button size="lg" variant="dark" className="w-full">Sign in</Button>
              </form>
            )}
          </div>
        </div>
      </main>
    </div>
  )
}
