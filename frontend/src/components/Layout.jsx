import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { BarChart3, CalendarClock, ClipboardCheck, FileText, Flag, LayoutDashboard, LogOut, Network, QrCode, Settings, ShieldCheck, User, Users, FileClock } from 'lucide-react'
import { setSession } from '../lib/api'
import { useAuth, useMode } from '../lib/auth'
import { L } from '../lib/format'
import { cx } from './ui'

const NAV = [
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard, roles: ['admin', 'reviewer', 'oversight', 'capturer'] },
  { to: '/flags', label: 'Review queue', icon: Flag, roles: ['admin', 'reviewer', 'oversight'] },
  { to: '/sessions', label: m => L(m, 'sessions'), icon: CalendarClock, roles: ['admin', 'reviewer', 'oversight', 'capturer'] },
  { to: '/capture', label: 'Capture', icon: QrCode, roles: ['admin', 'capturer'] },
  { to: '/people', label: 'People', icon: Users, roles: ['admin', 'reviewer', 'oversight', 'capturer'] },
  { to: '/buddy-pairs', label: 'Buddy pairs', icon: Network, roles: ['admin', 'reviewer', 'oversight'] },
  { to: '/exceptions', label: 'Leave & OD', icon: ClipboardCheck, roles: ['admin', 'reviewer', 'oversight'] },
  { to: '/reports', label: 'Reports', icon: FileText, roles: ['admin', 'reviewer', 'oversight', 'capturer'] },
  { to: '/analytics', label: 'Accuracy', icon: BarChart3, roles: ['admin', 'reviewer', 'oversight'] },
  { to: '/audit', label: 'Audit log', icon: FileClock, roles: ['reviewer', 'oversight', 'admin'] },
  { to: '/setup', label: 'Setup', icon: Settings, roles: ['admin'] },
  { to: '/checkin', label: 'Check in', icon: QrCode, roles: ['subject'] },
  { to: '/me', label: 'My attendance', icon: User, roles: ['subject'] },
]

export default function Layout() {
  const s = useAuth()
  const mode = useMode()
  const nav = useNavigate()
  const role = s?.user?.role
  const roleLabel = { admin: 'Admin', capturer: L(mode, 'capturer'), reviewer: L(mode, 'reviewer'), oversight: L(mode, 'oversight'), subject: L(mode, 'subject') }[role]
  return (
    <div className="flex min-h-full flex-col md:flex-row">
      <aside className="no-print w-full shrink-0 bg-slate-900 text-slate-200 md:sticky md:top-0 md:h-screen md:w-56">
        <div className="flex items-center gap-2 px-4 py-4">
          <ShieldCheck className="h-6 w-6 text-emerald-400" />
          <div>
            <div className="text-sm font-semibold text-white">CheckIt</div>
            <div className="text-[11px] text-slate-400">{s?.tenant?.name}</div>
          </div>
        </div>
        <nav className="flex gap-1 overflow-x-auto px-2 pb-2 md:flex-col md:overflow-visible">
          {NAV.filter(n => n.roles.includes(role)).map(n => (
            <NavLink key={n.to} to={n.to} className={({ isActive }) => cx('flex items-center gap-2 whitespace-nowrap rounded-lg px-3 py-2 text-sm', isActive ? 'bg-slate-700 text-white' : 'text-slate-300 hover:bg-slate-800')}>
              <n.icon className="h-4 w-4" />{typeof n.label === 'function' ? n.label(mode) : n.label}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto hidden border-t border-slate-800 p-3 md:absolute md:bottom-0 md:block md:w-56">
          <div className="truncate text-xs font-medium text-white">{s?.user?.name}</div>
          <div className="text-[11px] text-slate-400">{roleLabel}{s?.user?.department ? ` · ${s.user.department}` : ''}</div>
          <button onClick={() => { setSession(null); nav('/login') }} className="mt-2 flex items-center gap-1 text-xs text-slate-400 hover:text-white"><LogOut className="h-3 w-3" />Switch user</button>
        </div>
      </aside>
      <main className="min-w-0 flex-1 p-4 md:p-6">
        <div className="mb-3 flex justify-end md:hidden no-print">
          <button onClick={() => { setSession(null); nav('/login') }} className="text-xs text-slate-500 underline">{s?.user?.name} · switch user</button>
        </div>
        <Outlet />
      </main>
    </div>
  )
}
