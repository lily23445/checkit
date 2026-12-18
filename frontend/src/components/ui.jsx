import { Loader2 } from 'lucide-react'

export const cx = (...a) => a.filter(Boolean).join(' ')

export function Button({ variant = 'primary', size = 'md', className, ...p }) {
  const v = {
    primary: 'bg-slate-900 text-white hover:bg-slate-700',
    secondary: 'bg-white text-slate-800 border border-slate-300 hover:bg-slate-50',
    danger: 'bg-rose-600 text-white hover:bg-rose-500',
    success: 'bg-emerald-600 text-white hover:bg-emerald-500',
    ghost: 'text-slate-600 hover:bg-slate-100',
  }[variant]
  const s = { sm: 'px-2.5 py-1 text-xs', md: 'px-3.5 py-2 text-sm', lg: 'px-5 py-3 text-base' }[size]
  return <button className={cx('inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition disabled:opacity-50 disabled:cursor-not-allowed', v, s, className)} {...p} />
}

export function Card({ className, title, actions, children, pad = true }) {
  return (
    <section className={cx('rounded-xl border border-slate-200 bg-white shadow-sm', className)}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-2 border-b border-slate-100 px-4 py-3">
          <h2 className="text-sm font-semibold text-slate-800">{title}</h2>
          <div className="flex items-center gap-2">{actions}</div>
        </header>
      )}
      <div className={pad ? 'p-4' : ''}>{children}</div>
    </section>
  )
}

export function Badge({ tone = 'slate', className, children }) {
  const t = {
    slate: 'bg-slate-100 text-slate-700', red: 'bg-rose-100 text-rose-700', amber: 'bg-amber-100 text-amber-800',
    green: 'bg-emerald-100 text-emerald-700', blue: 'bg-sky-100 text-sky-700', violet: 'bg-violet-100 text-violet-700',
  }[tone]
  return <span className={cx('inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-semibold whitespace-nowrap', t, className)}>{children}</span>
}

export const SEV = { high: { tone: 'red', label: 'High' }, med: { tone: 'amber', label: 'Medium' }, low: { tone: 'slate', label: 'Low' } }
export const SevBadge = ({ s }) => <Badge tone={SEV[s]?.tone}>{SEV[s]?.label || s}</Badge>

const STR = { strong: 'green', moderate: 'blue', weak: 'amber', none: 'slate' }
export const StrengthBadge = ({ s }) => s ? <Badge tone={STR[s]}>{s}</Badge> : null

const ST = { present: 'green', late: 'blue', absent: 'slate', excused: 'violet', disputed: 'red', pending: 'slate',
  open: 'amber', confirmed: 'red', dismissed: 'slate', mixed: 'violet', approved: 'green', rejected: 'slate' }
export const StatusBadge = ({ s }) => <Badge tone={ST[s] || 'slate'}>{s}</Badge>

export function Stat({ label, value, sub, tone }) {
  const c = { red: 'text-rose-600', amber: 'text-amber-600', green: 'text-emerald-600' }[tone] || 'text-slate-900'
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="text-xs font-medium text-slate-500">{label}</div>
      <div className={cx('mt-1 text-2xl font-semibold tabular-nums', c)}>{value}</div>
      {sub && <div className="mt-0.5 text-xs text-slate-500">{sub}</div>}
    </div>
  )
}

export const Spinner = ({ label = 'Loading…' }) => (
  <div className="flex items-center gap-2 p-6 text-sm text-slate-500"><Loader2 className="h-4 w-4 animate-spin" />{label}</div>
)
export const Empty = ({ children }) => <div className="p-6 text-center text-sm text-slate-500">{children}</div>
export const ErrorBox = ({ error }) => error ? <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">{String(error.message || error)}</div> : null

export function PageHeader({ title, sub, actions }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">{title}</h1>
        {sub && <p className="mt-0.5 text-sm text-slate-500">{sub}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2">{actions}</div>
    </div>
  )
}

export function Select({ value, onChange, options, className }) {
  return (
    <select value={value} onChange={e => onChange(e.target.value)} className={cx('rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm', className)}>
      {options.map(o => typeof o === 'string' ? <option key={o} value={o}>{o}</option> : <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  )
}

export const Input = ({ className, ...p }) => <input className={cx('rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm outline-none focus:border-slate-500', className)} {...p} />

export function ConfBar({ v }) {
  const w = Math.round((v || 0) * 100)
  const c = w >= 80 ? 'bg-rose-500' : w >= 50 ? 'bg-amber-500' : 'bg-slate-400'
  return (
    <div className="flex items-center gap-1.5" title={`confidence ${w}%`}>
      <div className="h-1.5 w-14 rounded-full bg-slate-100"><div className={cx('h-1.5 rounded-full', c)} style={{ width: `${w}%` }} /></div>
      <span className="text-[11px] tabular-nums text-slate-500">{w}%</span>
    </div>
  )
}
