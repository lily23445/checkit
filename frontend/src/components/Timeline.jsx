import { fmtTime } from '../lib/format'

/** Evidence timeline strip: marks (events) above the axis, gate scans below, conflicts highlighted. */
export default function Timeline({ events = [], entries = [], sessions = {}, height = 150 }) {
  const items = [
    ...events.map(e => ({ ...e, t: new Date(e.ts).getTime(), lane: 'mark' })),
    ...entries.map(e => ({ ...e, t: new Date(e.ts).getTime(), lane: 'gate' })),
  ]
  const spans = Object.values(sessions).map(s => ({ a: new Date(s.start_ts).getTime(), b: new Date(s.end_ts).getTime(), title: s.title }))
  if (!items.length && !spans.length) return null
  const ts = [...items.map(i => i.t), ...spans.flatMap(s => [s.a, s.b])]
  let lo = Math.min(...ts), hi = Math.max(...ts)
  const pad = Math.max((hi - lo) * 0.08, 5 * 60e3)
  lo -= pad; hi += pad
  const W = 760, axis = height / 2
  const x = t => 20 + ((t - lo) / (hi - lo)) * (W - 40)
  const ticks = 6
  const lanes = {}
  return (
    <div className="overflow-x-auto">
      <svg viewBox={`0 0 ${W} ${height}`} className="w-full min-w-[560px]" role="img" aria-label="Evidence timeline">
        {spans.map((s, i) => (
          <g key={i}>
            <rect x={x(s.a)} y={axis - 14} width={Math.max(2, x(s.b) - x(s.a))} height={28} rx={4} fill="#e0f2fe" />
            <text x={x(s.a) + 4} y={axis + 4} fontSize="10" fill="#0369a1">{(s.title || 'session').slice(0, 28)}</text>
          </g>
        ))}
        <line x1={20} x2={W - 20} y1={axis} y2={axis} stroke="#cbd5e1" />
        {Array.from({ length: ticks + 1 }, (_, i) => lo + (i * (hi - lo)) / ticks).map((t, i) => (
          <text key={i} x={x(t)} y={height - 4} fontSize="10" textAnchor="middle" fill="#94a3b8">{fmtTime(new Date(t).toISOString())}</text>
        ))}
        {items.sort((a, b) => a.t - b.t).map((it, i) => {
          const up = it.lane === 'mark'
          const k = `${up}-${Math.round(x(it.t) / 30)}`
          lanes[k] = (lanes[k] || 0) + 1
          const off = (lanes[k] - 1) * 14
          const y = up ? axis - 26 - off : axis + 26 + off
          const bad = up ? it.accepted === false : false
          const color = up ? (bad ? '#e11d48' : it.on_campus_network === false ? '#d97706' : '#0f172a') : '#7c3aed'
          const label = up ? `${(it.person || '').split(' ')[0]} · ${it.source}${bad ? ' ✕' : ''}` : `${it.gate} ${it.direction}`
          return (
            <g key={i}>
              <line x1={x(it.t)} x2={x(it.t)} y1={axis} y2={y} stroke={color} strokeDasharray={up ? '' : '3 2'} />
              <circle cx={x(it.t)} cy={y} r={4} fill={color} />
              <text x={x(it.t) + 6} y={y + 3} fontSize="10" fill={color}>{label} {fmtTime(it.ts)}</text>
            </g>
          )
        })}
      </svg>
      <div className="mt-1 flex flex-wrap gap-3 text-[11px] text-slate-500">
        <span><span className="mr-1 inline-block h-2 w-2 rounded-full bg-slate-900" />mark (campus network)</span>
        <span><span className="mr-1 inline-block h-2 w-2 rounded-full bg-amber-600" />mark off-network</span>
        <span><span className="mr-1 inline-block h-2 w-2 rounded-full bg-rose-600" />rejected attempt</span>
        <span><span className="mr-1 inline-block h-2 w-2 rounded-full bg-violet-600" />gate scan</span>
        <span><span className="mr-1 inline-block h-2 w-3 rounded bg-sky-100" />session</span>
      </div>
    </div>
  )
}
