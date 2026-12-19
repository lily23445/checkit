import { useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { BarChart3, Banknote, CalendarClock, ClipboardCheck, FileClock, FileText, Inbox, LayoutDashboard, LogOut, Menu, Network, QrCode, Settings, User, Users, X } from 'lucide-react'
import { api, setSession } from '../lib/api'
import { useAuth, useMode } from '../lib/auth'
import { ThemeToggle } from '../lib/theme'
import { L } from '../lib/format'
import { Avatar, cx } from './ui'
import { Logo } from '../pages/Landing'

const STAFF = ['admin', 'reviewer', 'oversight']
const SECTIONS = [
  { title: null, items: [
    { to: '/flags', label: 'Review queue', icon: Inbox, roles: STAFF, badge: true },
    { to: '/dashboard', label: 'Overview', icon: LayoutDashboard, roles: [...STAFF, 'capturer'] },
    { to: '/capture', label: m => `Take attendance`, icon: QrCode, roles: ['admin', 'capturer'] },
    { to: '/checkin', label: 'Check in', icon: QrCode, roles: ['subject'] },
    { to: '/me', label: m => m === 'organization' ? 'My timesheet' : 'My attendance', icon: User, roles: ['subject'] },
  ] },
  { title: 'Records', items: [
    { to: '/sessions', label: m => L(m, 'sessions'), icon: CalendarClock, roles: [...STAFF, 'capturer'] },
    { to: '/people', label: m => L(m, 'subjects'), icon: Users, roles: [...STAFF, 'capturer'] },
    { to: '/timesheets', label: 'Timesheets & payroll', icon: Banknote, roles: ['admin', 'reviewer', 'oversight'], modes: ['organization'] },
    { to: '/exceptions', label: m => m === 'organization' ? 'Leave & WFH' : 'Leave & on-duty', icon: ClipboardCheck, roles: STAFF },
    { to: '/reports', label: 'Reports', icon: FileText, roles: [...STAFF, 'capturer'] },
    { to: '/audit', label: 'Audit log', icon: FileClock, roles: STAFF, modes: ['organization'] },
  ] },
  { title: 'Insights', items: [
    { to: '/buddy-pairs', label: 'Buddy patterns', icon: Network, roles: STAFF, modes: ['education'] },
    { to: '/analytics', label: 'Detection accuracy', icon: BarChart3, roles: STAFF, modes: ['education'] },
    { to: '/audit', label: 'Audit log', icon: FileClock, roles: STAFF, modes: ['education'] },
  ] },
  { title: 'Admin', items: [
    { to: '/setup', label: 'Settings & sources', icon: Settings, roles: ['admin'] },
  ] },
]

/** Copy each table's column headers onto its cells (data-label), so the phone CSS can show them as labelled cards. */
function useTableLabels() {
  useEffect(() => {
    let raf = 0
    const run = () => {
      raf = 0
      document.querySelectorAll('main table').forEach(t => {
        const heads = [...t.querySelectorAll('thead th')].map(th => th.innerText.trim())
        if (!heads.length) return
        t.querySelectorAll('tbody tr').forEach(tr => {
          let i = 0
          for (const td of tr.children) {
            const l = heads[i] || ''
            if (td.dataset.label !== l) td.dataset.label = l
            i += td.colSpan || 1
          }
        })
      })
    }
    const mo = new MutationObserver(() => { if (!raf) raf = requestAnimationFrame(run) })
    mo.observe(document.body, { childList: true, subtree: true, characterData: true })
    run()
    return () => { mo.disconnect(); cancelAnimationFrame(raf) }
  }, [])
}

export default function Layout() {
  useTableLabels()
  const s = useAuth()
  const mode = useMode()
  const nav = useNavigate()
  const loc = useLocation()
  const [mobile, setMobile] = useState(false)
  useEffect(() => setMobile(false), [loc.pathname])
  const role = s?.user?.role
  const roleLabel = { admin: 'Administrator', capturer: L(mode, 'capturer'), reviewer: L(mode, 'reviewer'), oversight: L(mode, 'oversight'), subject: L(mode, 'subject') }[role]
  const summary = useQuery({ queryKey: ['cases-summary'], queryFn: () => api('/api/cases/summary'), enabled: STAFF.includes(role), refetchInterval: 15000 })
  const openHigh = summary.data?.open?.high
  const logout = () => { setSession(null); nav('/login') }

  const sidebar = (
    <div className="flex h-full flex-col">
      <div className="flex h-16 items-center gap-2.5 px-5">
        <Logo />
        <div className="min-w-0">
          <div className="text-[15px] leading-tight font-semibold">CheckIt</div>
          <div className="truncate text-[11px] text-zinc-500">{s?.tenant?.name}</div>
        </div>
      </div>
      <nav className="scroll-thin flex-1 space-y-5 overflow-y-auto px-3 pt-2 pb-4">
        {SECTIONS.map((sec, i) => {
          const items = sec.items.filter(n => n.roles.includes(role) && (!n.modes || n.modes.includes(mode)))
          if (!items.length) return null
          return (
            <div key={i}>
              {sec.title && <div className="mb-1 px-3 text-[11px] font-medium uppercase tracking-wider text-zinc-400">{sec.title}</div>}
              <div className="space-y-0.5">
                {items.map(n => (
                  <NavLink key={n.to} to={n.to} className={({ isActive }) => cx('group flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition', isActive ? 'bg-white text-zinc-900 shadow-sm ring-1 ring-zinc-200' : 'text-zinc-600 hover:bg-zinc-200/50 hover:text-zinc-900')}>
                    {({ isActive }) => <>
                      <n.icon className={cx('h-[18px] w-[18px]', isActive ? 'text-brand-600' : 'text-zinc-400 group-hover:text-zinc-600')} />
                      <span className="flex-1">{typeof n.label === 'function' ? n.label(mode) : n.label}</span>
                      {n.badge && openHigh > 0 && <span className="rounded-full bg-rose-500 px-1.5 text-[11px] leading-5 font-semibold text-white tabular-nums">{openHigh}</span>}
                    </>}
                  </NavLink>
                ))}
              </div>
            </div>
          )
        })}
      </nav>
      <div className="border-t border-zinc-200 p-3">
        <div className="flex items-center gap-3 rounded-lg px-2 py-2">
          <Avatar name={s?.user?.name} />
          <div className="min-w-0 flex-1">
            <div className="truncate text-sm font-medium">{s?.user?.name}</div>
            <div className="truncate text-xs text-zinc-500">{roleLabel}{s?.user?.department ? ` · ${s.user.department}` : ''}</div>
          </div>
          <ThemeToggle />
          <button onClick={logout} title="Switch role / sign out" className="rounded-md p-1.5 text-zinc-400 hover:bg-zinc-200/60 hover:text-zinc-700"><LogOut className="h-4 w-4" /></button>
        </div>
      </div>
    </div>
  )

  return (
    <div className="min-h-full bg-canvas">
      {/* desktop sidebar */}
      <aside className="no-print fixed inset-y-0 left-0 z-30 hidden w-64 border-r border-zinc-200 bg-zinc-50 lg:block">{sidebar}</aside>
      {/* mobile top bar + drawer */}
      <header className="no-print sticky top-0 z-30 flex h-14 items-center justify-between border-b border-zinc-200 bg-white/90 px-4 backdrop-blur lg:hidden">
        <div className="flex items-center gap-2"><Logo small /><span className="font-semibold">CheckIt</span></div>
        <div className="flex items-center gap-1">
          <ThemeToggle />
          <button onClick={() => setMobile(true)} className="rounded-md p-2 text-zinc-600 hover:bg-zinc-100" aria-label="Open menu"><Menu className="h-5 w-5" /></button>
        </div>
      </header>
      {mobile && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-zinc-900/30" onClick={() => setMobile(false)} />
          <div className="absolute inset-y-0 left-0 w-72 bg-zinc-50 shadow-xl">
            <button onClick={() => setMobile(false)} className="absolute top-4 right-3 rounded-md p-1.5 text-zinc-500 hover:bg-zinc-200" aria-label="Close menu"><X className="h-4 w-4" /></button>
            {sidebar}
          </div>
        </div>
      )}
      <main className="min-w-0 px-4 py-6 sm:px-6 lg:ml-64 lg:px-10 lg:py-8">
        <div className="mx-auto max-w-[1400px]"><Outlet /></div>
      </main>
    </div>
  )
}
