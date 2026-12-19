import { useMemo, useState } from 'react'
import { fmtTime, L } from '../lib/format'
import { useMode } from '../lib/auth'

/**
 * Marks per minute across one class: stacked bars (accepted on campus / accepted off-network / rejected),
 * with "class starts", "late after" and "class ends" guides. Attempts far outside the class are listed
 * underneath instead of stretching the axis. Colours validated (dataviz validator, light surface).
 */
const SERIES = [
  { key: 'ok', label: 'on-network', color: 'var(--chart-accent)' },
  { key: 'offnet', label: 'Marked off-network', color: 'var(--chart-warn)' },
  { key: 'rejected', label: 'Rejected attempt', color: 'var(--chart-err)' },
]
const W = 760, H = 200, M = { l: 34, r: 12, t: 22, b: 26 }
const MIN = 60e3

const kindOf = e => (e.accepted === false ? 'rejected' : e.on_campus_network === false ? 'offnet' : 'ok')
const first = n => (n || '').split(' ')[0]

export default function SessionMarks({ events = [], session, earlyMin = 15, graceMin = 10 }) {
  const mode = useMode()
  const sess = L(mode, 'session')  // "Class" / "Shift"
  const series = SERIES.map(s => s.key === 'ok' ? { ...s, label: `Marked on ${L(mode, 'place')} network` } : s)
  const [hover, setHover] = useState(null)
  const m = useMemo(() => {
    const start = new Date(session.start_ts).getTime(), end = new Date(session.end_ts).getTime()
    const all = events.map(e => ({ ...e, t: new Date(e.ts).getTime(), kind: kindOf(e) })).sort((a, b) => a.t - b.t)
    const inWin = all.filter(e => e.t >= start - 30 * MIN && e.t <= end + 30 * MIN)
    const outside = all.filter(e => !inWin.includes(e))
    // axis: from the check-in opening (or first in-window event) to the class end (or last in-window event)
    let lo = Math.min(start - earlyMin * MIN, ...inWin.map(e => e.t))
    let hi = Math.max(end, ...inWin.map(e => e.t + MIN))
    const span = (hi - lo) / MIN
    const bin = span <= 120 ? 1 : 5
    lo = Math.floor(lo / (bin * MIN)) * bin * MIN
    hi = Math.ceil(hi / (bin * MIN)) * bin * MIN
    const n = Math.max(1, Math.round((hi - lo) / (bin * MIN)))
    const bins = Array.from({ length: n }, (_, i) => ({ t: lo + i * bin * MIN, ok: [], offnet: [], rejected: [] }))
    inWin.forEach(e => { const i = Math.min(n - 1, Math.floor((e.t - lo) / (bin * MIN))); bins[i][e.kind].push(e) })
    const max = Math.max(1, ...bins.map(b => b.ok.length + b.offnet.length + b.rejected.length))
    const peak = bins.reduce((p, b) => { const c = b.ok.length + b.offnet.length; return c > p.c ? { c, t: b.t } : p }, { c: 0, t: null })
    const totals = Object.fromEntries(SERIES.map(s => [s.key, inWin.filter(e => e.kind === s.key).length]))
    return { start, end, lo, hi, bin, bins, max, outside, peak, totals, late: start + graceMin * MIN }
  }, [events, session, earlyMin, graceMin])

  if (!events.length) return <p className="py-6 text-center text-sm text-zinc-500">No one has marked this class yet.</p>

  const x = t => M.l + ((t - m.lo) / (m.hi - m.lo)) * (W - M.l - M.r)
  const yMax = niceMax(m.max)
  const y = v => H - M.b - (v / yMax) * (H - M.t - M.b)
  const bw = Math.max(2, x(m.lo + m.bin * MIN) - x(m.lo) - 2) // 2px surface gap between bars
  const tickEvery = pickTick((m.hi - m.lo) / MIN)
  const ticks = []
  for (let t = Math.ceil(m.lo / (tickEvery * MIN)) * tickEvery * MIN; t <= m.hi; t += tickEvery * MIN) ticks.push(t)
  const guides = [
    { t: m.start, label: `${sess} starts` },
    { t: m.late, label: `Late after ${graceMin} min` },
    { t: m.end, label: `${sess} ends` },
  ].filter(g => g.t >= m.lo && g.t <= m.hi)
  const accepted = m.totals.ok + m.totals.offnet

  return (
    <div>
      <p className="mb-2 text-sm text-zinc-600">
        <span className="font-medium text-zinc-900">{accepted} marked</span>
        {m.peak.t && <> · busiest minute {fmtTime(new Date(m.peak.t).toISOString())} ({m.peak.c})</>}
        {m.totals.offnet > 0 && <> · {m.totals.offnet} off-network</>}
        {m.totals.rejected > 0 && <> · {m.totals.rejected} rejected</>}
      </p>
      <div className="relative overflow-x-auto" onMouseLeave={() => setHover(null)}>
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full min-w-[520px]" role="img"
          aria-label={`Marks per ${m.bin === 1 ? 'minute' : `${m.bin} minutes`}: ${accepted} marked, ${m.totals.rejected} rejected`}>
          {[0, yMax / 2, yMax].map(v => (
            <g key={v}>
              <line x1={M.l} x2={W - M.r} y1={y(v)} y2={y(v)} stroke="var(--chart-grid)" />
              <text x={M.l - 6} y={y(v) + 3} fontSize="10" textAnchor="end" fill="var(--chart-text)">{v}</text>
            </g>
          ))}
          {guides.map(g => (
            <g key={g.label}>
              <line x1={x(g.t)} x2={x(g.t)} y1={M.t - 6} y2={H - M.b} stroke="var(--chart-guide)" strokeDasharray="3 3" />
              {x(g.t) > W - 110
                ? <text x={x(g.t) - 4} y={M.t - 9} fontSize="10" textAnchor="end" fill="var(--chart-text)">{g.label}</text>
                : <text x={x(g.t) + 4} y={M.t - 9} fontSize="10" fill="var(--chart-text)">{g.label}</text>}
            </g>
          ))}
          {m.bins.map((b, i) => {
            let acc = 0
            const total = b.ok.length + b.offnet.length + b.rejected.length
            return (
              <g key={i}>
                {series.map(s => {
                  const c = b[s.key].length
                  if (!c) return null
                  const y0 = y(acc), y1 = y(acc + c)
                  acc += c
                  const isTop = acc === total
                  const h = Math.max(1, y0 - y1 - (isTop ? 0 : 2)) // 2px gap between stacked segments
                  return <path key={s.key} d={barPath(x(b.t) + 1, y1, bw, h, isTop ? Math.min(4, bw / 2, h) : 0)} fill={s.color} />
                })}
                {total > 0 && (
                  <rect x={x(b.t)} y={M.t} width={bw + 2} height={H - M.t - M.b} fill="transparent"
                    onMouseEnter={() => setHover({ b, px: x(b.t) })} onFocus={() => setHover({ b, px: x(b.t) })} tabIndex={0}
                    aria-label={`${fmtTime(new Date(b.t).toISOString())}: ${total} attempts`} />
                )}
              </g>
            )
          })}
          <line x1={M.l} x2={W - M.r} y1={H - M.b} y2={H - M.b} stroke="var(--chart-axis)" />
          {ticks.map(t => <text key={t} x={x(t)} y={H - 8} fontSize="10" textAnchor="middle" fill="var(--chart-text)">{fmtTime(new Date(t).toISOString())}</text>)}
        </svg>
        {hover && <Tip hover={hover} bin={m.bin} />}
      </div>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-zinc-500">
        {series.map(s => <span key={s.key} className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm" style={{ background: s.color }} />{s.label}</span>)}
        <span className="text-zinc-400">Hover a bar to see who</span>
      </div>
      {m.outside.length > 0 && (
        <p className="mt-2 text-xs text-zinc-500">
          {m.outside.length} attempt{m.outside.length > 1 ? 's' : ''} far outside {sess.toLowerCase()} time (not drawn):{' '}
          {m.outside.slice(0, 6).map(e => `${first(e.name)} ${fmtTime(e.ts)}${e.accepted === false ? ' ✕' : ''}`).join(', ')}
          {m.outside.length > 6 ? '…' : ''}
        </p>
      )}
    </div>
  )
}

function Tip({ hover, bin }) {
  const { b, px } = hover
  const left = `${Math.min(78, Math.max(0, (px / W) * 100))}%`
  const to = new Date(b.t + bin * MIN).toISOString()
  return (
    <div className="pointer-events-none absolute top-0 z-10 w-60 rounded-lg border border-zinc-200 bg-white p-2.5 text-xs shadow-lg" style={{ left }}>
      <div className="mb-1 font-medium text-zinc-900">{fmtTime(new Date(b.t).toISOString())}{bin > 1 && `–${fmtTime(to)}`}</div>
      {SERIES.map(s => b[s.key].length > 0 && (
        <div key={s.key} className="mb-1">
          <div className="flex items-center gap-1.5 text-zinc-600"><span className="h-2 w-2 rounded-sm" style={{ background: s.color }} />{s.label}: <span className="font-medium text-zinc-900 tabular-nums">{b[s.key].length}</span></div>
          <div className="pl-3.5 text-zinc-500">{b[s.key].slice(0, 8).map(e => first(e.name) + (e.reject_reason ? ` (${e.reject_reason.replace(/_/g, ' ')})` : '')).join(', ')}{b[s.key].length > 8 ? ` +${b[s.key].length - 8}` : ''}</div>
        </div>
      ))}
    </div>
  )
}

/** Bar with only its top corners rounded (data end), anchored on the baseline. */
function barPath(x, y, w, h, r) {
  if (!r) return `M${x},${y}h${w}v${h}h${-w}z`
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}z`
}
const niceMax = v => (v <= 4 ? 4 : v <= 10 ? 10 : Math.ceil(v / 10) * 10)
const pickTick = spanMin => [5, 10, 15, 30, 60, 120].find(s => spanMin / s <= 8) || 240
