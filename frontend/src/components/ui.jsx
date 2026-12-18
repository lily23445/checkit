/**
 * Design system. Principles:
 *  - one accent (brand indigo) for primary actions & selection; colour otherwise means severity only
 *  - neutral zinc surfaces, generous whitespace, 4px spacing scale, 3 text sizes per screen
 *  - plain language first, technical detail behind progressive disclosure
 */
import { Loader2 } from 'lucide-react'

export const cx = (...a) => a.filter(Boolean).join(' ')

export function Button({ variant = 'primary', size = 'md', className, ...p }) {
  const v = {
    primary: 'bg-brand-600 text-white hover:bg-brand-700 shadow-sm',
    dark: 'bg-zinc-900 text-white hover:bg-zinc-800 shadow-sm',
    secondary: 'bg-white text-zinc-800 ring-1 ring-inset ring-zinc-200 hover:bg-zinc-50',
    danger: 'bg-rose-600 text-white hover:bg-rose-700 shadow-sm',
    success: 'bg-emerald-600 text-white hover:bg-emerald-700 shadow-sm',
    ghost: 'text-zinc-600 hover:bg-zinc-100 hover:text-zinc-900',
  }[variant]
  const s = { sm: 'h-8 px-3 text-xs', md: 'h-9 px-4 text-sm', lg: 'h-11 px-5 text-[15px]' }[size]
  return <button className={cx('inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 disabled:cursor-not-allowed disabled:opacity-50', v, s, className)} {...p} />
}

export function Card({ className, title, subtitle, actions, children, pad = true }) {
  return (
    <section className={cx('rounded-2xl border border-zinc-200/80 bg-white shadow-[0_1px_2px_rgba(16,24,40,0.04)]', className)}>
      {(title || actions) && (
        <header className="flex items-start justify-between gap-3 px-5 pt-4 pb-3">
          <div>
            <h2 className="text-[15px] font-semibold text-zinc-900">{title}</h2>
            {subtitle && <p className="mt-0.5 text-xs text-zinc-500">{subtitle}</p>}
          </div>
          <div className="flex shrink-0 items-center gap-2">{actions}</div>
        </header>
      )}
      <div className={pad ? (title ? 'px-5 pb-5' : 'p-5') : ''}>{children}</div>
    </section>
  )
}

export function Badge({ tone = 'zinc', className, children }) {
  const t = {
    zinc: 'bg-zinc-100 text-zinc-700', slate: 'bg-zinc-100 text-zinc-700', red: 'bg-rose-50 text-rose-700 ring-rose-200',
    amber: 'bg-amber-50 text-amber-800 ring-amber-200', green: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
    blue: 'bg-sky-50 text-sky-700 ring-sky-200', violet: 'bg-violet-50 text-violet-700 ring-violet-200', brand: 'bg-brand-50 text-brand-700 ring-brand-100',
  }[tone]
  return <span className={cx('inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium whitespace-nowrap ring-1 ring-inset ring-transparent', t, className)}>{children}</span>
}

export const SEV = {
  high: { tone: 'red', label: 'High', dot: 'bg-rose-500' },
  med: { tone: 'amber', label: 'Medium', dot: 'bg-amber-500' },
  low: { tone: 'zinc', label: 'Low', dot: 'bg-zinc-400' },
}
export const SevDot = ({ s, className }) => <span className={cx('inline-block h-2 w-2 shrink-0 rounded-full', SEV[s]?.dot, className)} />
export const SevBadge = ({ s }) => <Badge tone={SEV[s]?.tone}><SevDot s={s} />{SEV[s]?.label || s}</Badge>

const STR = { strong: ['green', 'Strong evidence'], moderate: ['blue', 'Moderate'], weak: ['amber', 'Weak evidence'], none: ['zinc', 'No evidence'] }
export const StrengthBadge = ({ s }) => s ? <Badge tone={STR[s]?.[0]}>{STR[s]?.[1] || s}</Badge> : null

const ST = {
  present: ['green', 'Present'], late: ['blue', 'Late'], absent: ['zinc', 'Absent'], excused: ['violet', 'Excused'], disputed: ['red', 'Under review'],
  pending: ['zinc', 'Pending'], open: ['amber', 'Needs review'], confirmed: ['red', 'Confirmed'], dismissed: ['zinc', 'Dismissed'], mixed: ['violet', 'Partly reviewed'],
  approved: ['green', 'Approved'], rejected: ['zinc', 'Rejected'], live: ['green', 'Live'], ended: ['zinc', 'Ended'], scheduled: ['zinc', 'Scheduled'], cancelled: ['zinc', 'Cancelled'],
}
export const StatusBadge = ({ s }) => <Badge tone={ST[s]?.[0] || 'zinc'}>{ST[s]?.[1] || s}</Badge>

export function Stat({ label, value, sub, tone, icon: Icon }) {
  const c = { red: 'text-rose-600', amber: 'text-amber-600', green: 'text-emerald-600', brand: 'text-brand-600' }[tone] || 'text-zinc-900'
  return (
    <div className="rounded-2xl border border-zinc-200/80 bg-white p-5 shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
      <div className="flex items-center gap-2 text-[13px] font-medium text-zinc-500">{Icon && <Icon className="h-4 w-4" />}{label}</div>
      <div className={cx('mt-2 text-[28px] leading-none font-semibold tracking-tight tabular-nums', c)}>{value}</div>
      {sub && <div className="mt-2 text-xs text-zinc-500">{sub}</div>}
    </div>
  )
}

export const Spinner = ({ label = 'Loading…' }) => (
  <div className="flex items-center gap-2 p-8 text-sm text-zinc-500"><Loader2 className="h-4 w-4 animate-spin" />{label}</div>
)
export function Empty({ icon: Icon, title, children }) {
  return (
    <div className="flex flex-col items-center px-6 py-12 text-center">
      {Icon && <div className="mb-3 rounded-full bg-zinc-100 p-3"><Icon className="h-5 w-5 text-zinc-500" /></div>}
      {title && <div className="text-sm font-medium text-zinc-900">{title}</div>}
      <div className="mt-1 max-w-sm text-sm text-zinc-500">{children}</div>
    </div>
  )
}
export const ErrorBox = ({ error }) => error ? <div className="mb-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{String(error.message || error)}</div> : null

export function PageHeader({ title, sub, actions }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold tracking-tight text-zinc-900">{title}</h1>
        {sub && <p className="mt-1 max-w-2xl text-sm text-zinc-500">{sub}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2">{actions}</div>
    </div>
  )
}

export function Select({ value, onChange, options, className }) {
  return (
    <select value={value} onChange={e => onChange(e.target.value)} className={cx('h-9 rounded-lg border-0 bg-white px-3 text-sm ring-1 ring-inset ring-zinc-200 focus:ring-2 focus:ring-brand-500', className)}>
      {options.map(o => typeof o === 'string' ? <option key={o} value={o}>{o}</option> : <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  )
}

export const Input = ({ className, ...p }) => <input className={cx('h-9 rounded-lg border-0 bg-white px-3 text-sm ring-1 ring-inset ring-zinc-200 outline-none placeholder:text-zinc-400 focus:ring-2 focus:ring-brand-500', className)} {...p} />

export function Segmented({ value, onChange, options, className }) {
  return (
    <div className={cx('inline-flex rounded-lg bg-zinc-100 p-0.5', className)}>
      {options.map(o => (
        <button key={o.value} onClick={() => onChange(o.value)}
          className={cx('rounded-md px-3 py-1.5 text-[13px] font-medium transition', value === o.value ? 'bg-white text-zinc-900 shadow-sm' : 'text-zinc-500 hover:text-zinc-800')}>
          {o.label}{o.count != null && <span className="ml-1.5 text-zinc-400 tabular-nums">{o.count}</span>}
        </button>
      ))}
    </div>
  )
}

export function ConfBar({ v, wide }) {
  const w = Math.round((v || 0) * 100)
  const c = w >= 80 ? 'bg-rose-500' : w >= 50 ? 'bg-amber-500' : 'bg-zinc-400'
  return (
    <div className="flex items-center gap-2" title={`Combined confidence ${w}%`}>
      <div className={cx('h-1.5 rounded-full bg-zinc-100', wide ? 'w-24' : 'w-12')}><div className={cx('h-1.5 rounded-full', c)} style={{ width: `${w}%` }} /></div>
      <span className="text-xs tabular-nums text-zinc-500">{w}%</span>
    </div>
  )
}

export const initials = (name = '') => name.replace(/^(Prof\.|Dr\.)\s*/, '').split(/\s+/).map(x => x[0]).slice(0, 2).join('').toUpperCase()
export function Avatar({ name, className }) {
  return <div className={cx('flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-brand-100 text-xs font-semibold text-brand-700', className)}>{initials(name)}</div>
}

export function Table({ head, children, className }) {
  return (
    <div className={cx('overflow-x-auto', className)}>
      <table className="w-full text-sm">
        <thead><tr className="border-b border-zinc-100 text-left text-xs font-medium text-zinc-500">{head.map((h, i) => <th key={i} className="px-5 py-2.5 font-medium first:pl-5">{h}</th>)}</tr></thead>
        <tbody className="divide-y divide-zinc-100 [&_td]:px-5 [&_td]:py-2.5">{children}</tbody>
      </table>
    </div>
  )
}

/** Trained-model risk (0–1). Shown as a compact chip; colour follows the same severity scale as ConfBar. */
export function RiskChip({ v, className }) {
  if (v == null) return null
  const w = Math.min(99, Math.floor(v * 100)) // never claim certainty
  const t = w >= 80 ? 'bg-rose-50 text-rose-700 ring-rose-200' : w >= 50 ? 'bg-amber-50 text-amber-800 ring-amber-200' : 'bg-zinc-100 text-zinc-600 ring-zinc-200'
  return <span title="Risk score from the model trained on past reviewer decisions" className={cx('inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-semibold whitespace-nowrap tabular-nums ring-1 ring-inset', t, className)}><Sparkle />AI risk {w}%</span>
}
const Sparkle = () => <svg viewBox="0 0 16 16" className="h-3 w-3" fill="currentColor" aria-hidden><path d="M8 0l1.8 5.2L15 7l-5.2 1.8L8 14l-1.8-5.2L1 7l5.2-1.8z" /></svg>
