import { fmtTime } from '../lib/format'
import { Link } from 'react-router-dom'

/**
 * Evidence timeline strip: marks above the axis, gate scans below, conflicts highlighted.
 * Labels are packed into rows so they never overlap; when a lane is too crowded to label
 * (e.g. a whole class marking in two minutes) it falls back to stacked dots with hover titles.
 */
const LABEL_W = 118, ROW_H = 15, MAX_LABELLED = 14, MAX_DOT_ROWS = 6

function pack(items, x, labelled) {
  const rowEnds = []
  return items.map(it => {
    const px = x(it.t)
    const w = labelled ? LABEL_W : 10
    let r = rowEnds.findIndex(end => end < px)
    if (r === -1 || (!labelled && r >= MAX_DOT_ROWS)) { r = rowEnds.length; if (!labelled && r >= MAX_DOT_ROWS) r = MAX_DOT_ROWS - 1 }
    rowEnds[r] = px + w
    return { ...it, px, row: r }
  })
}

export default function Timeline({ events = [], entries = [], sessions = {}, height = 150 }) {
  const marks = events.map(e => ({ ...e, t: new Date(e.ts).getTime(), up: true })).sort((a, b) => a.t - b.t)
  const gates = entries.map(e => ({ ...e, t: new Date(e.ts).getTime(), up: false })).sort((a, b) => a.t - b.t)
  const spans = Object.values(sessions).map(s => ({ a: new Date(s.start_ts).getTime(), b: new Date(s.end_ts).getTime(), title: s.title }))
  if (!marks.length && !gates.length && !spans.length) return null

  const ts = [...marks, ...gates].map(i => i.t).concat(spans.flatMap(s => [s.a, s.b]))
  let lo = Math.min(...ts), hi = Math.max(...ts)
  const pad = Math.max((hi - lo) * 0.08, 5 * 60e3)
  lo -= pad; hi += pad
  const W = 760
  const x = t => 20 + ((t - lo) / (hi - lo)) * (W - 40 - LABEL_W * 0.6)

  const labelMarks = marks.length <= MAX_LABELLED, labelGates = gates.length <= MAX_LABELLED
  const pm = pack(marks, x, labelMarks), pg = pack(gates, x, labelGates)
  const step = l => (l ? ROW_H : 9)
  const upRows = Math.max(0, ...pm.map(i => i.row + 1)), downRows = Math.max(0, ...pg.map(i => i.row + 1))
  const top = 18 + upRows * step(labelMarks), bottom = 18 + downRows * step(labelGates)
  const H = Math.max(height, top + bottom + 40)
  const axis = Math.max(top + 14, H / 2 - (bottom - top) / 2)

  const colorOf = it => it.up ? (it.accepted === false ? 'var(--chart-err)' : it.on_campus_network === false ? 'var(--chart-warn)' : 'var(--chart-mark)') : 'var(--chart-gate)'
  const labelOf = it => it.up ? `${(it.person || '').split(' ')[0]} · ${it.source}${it.accepted === false ? ' ✕' : ''}` : `${it.gate} ${it.direction}`

  const draw = (it, labelled) => {
    const color = colorOf(it)
    const d = 20 + it.row * step(labelled)
    const y = it.up ? axis - d : axis + d
    const kind = it.kind || (it.up ? 'event' : 'entry')
    return (
      <Link key={`${it.up}-${it.t}-${it.row}-${it.person || it.gate}`} to={`/records/${kind}/${encodeURIComponent(it.id)}`}
        aria-label={`Open ${kind} record at ${fmtTime(it.ts)}`}>
        <title>{`${labelOf(it)} · ${fmtTime(it.ts)}`}</title>
        <line x1={it.px} x2={it.px} y1={axis} y2={y} stroke={color} strokeOpacity={labelled ? 0.6 : 0.25} strokeDasharray={it.up ? '' : '3 2'} />
<<<<<<< HEAD
        <circle cx={it.px} cy={y} r={labelled ? 3.5 : 3} fill={color} stroke="var(--chart-surface)" strokeWidth={1} />
        {labelled && <text x={it.px + 6} y={y + 3} fontSize="10" fill={color}>{labelOf(it)} <tspan fill="var(--chart-muted)">{fmtTime(it.ts)}</tspan></text>}
      </g>
=======
        <circle cx={it.px} cy={y} r={labelled ? 3.5 : 3} fill={color} stroke="#fff" strokeWidth={1} />
        {labelled && <text x={it.px + 6} y={y + 3} fontSize="10" fill={color}>{labelOf(it)} <tspan fill="#a1a1aa">{fmtTime(it.ts)}</tspan></text>}
      </Link>
>>>>>>> origin/main
    )
  }

  return (
    <div className="overflow-x-auto">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full min-w-[560px]" role="img" aria-label="Evidence timeline">
        {spans.map((s, i) => (
          <g key={i}>
            <rect x={x(s.a)} y={axis - 10} width={Math.max(2, x(s.b) - x(s.a))} height={20} rx={5} fill="var(--chart-span-bg)" stroke="var(--chart-span-stroke)" />
            <text x={x(s.a) + 6} y={axis + 4} fontSize="10" fontWeight="500" fill="var(--chart-span-text)">{(s.title || 'session').slice(0, 32)}</text>
          </g>
        ))}
        <line x1={20} x2={W - 20} y1={axis} y2={axis} stroke="var(--chart-axis)" />
        {Array.from({ length: 7 }, (_, i) => lo + (i * (hi - lo)) / 6).map((t, i) => (
          <text key={i} x={x(t)} y={H - 4} fontSize="10" textAnchor="middle" fill="var(--chart-text)">{fmtTime(new Date(t).toISOString())}</text>
        ))}
        {pm.map(it => draw(it, labelMarks))}
        {pg.map(it => draw(it, labelGates))}
      </svg>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-zinc-500">
        <span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-full" style={{ backgroundColor: 'var(--chart-mark)' }} />Mark on campus network</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-amber-600" />Mark off-network</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-rose-600" />Rejected attempt</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-violet-600" />Gate scan</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-2 w-3 rounded bg-brand-100" />Session</span>
        {(!labelMarks || !labelGates) && <span className="text-zinc-400">Hover a dot for details</span>}
      </div>
    </div>
  )
}
