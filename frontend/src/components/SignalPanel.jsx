import React from 'react'
import { fmtBar, TZ_LABEL } from '../utils/time.js'

function fmt(n, d = 2) {
  if (n == null || Number.isNaN(n)) return '—'
  return Number(n).toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d })
}

function ageLabel(bars) {
  if (typeof bars !== 'number') return null
  if (bars === 0) return 'current bar'
  if (bars === 1) return '1 bar ago'
  return `${bars} bars ago`
}

const STALE_THRESHOLD_BARS = 8

export default function SignalPanel({ data, timeframe }) {
  const last = data?.last_signal || (data?.signals && data.signals[data.signals.length - 1])
  const ageBars = data?.last_signal_age_bars
  const isStale = typeof ageBars === 'number' && ageBars > STALE_THRESHOLD_BARS
  const type = last?.type || 'NONE'
  const strengthPct = last ? Math.round(last.strength * 100) : 0

  // Recent signals — most-recent first, dedup by (type, bar_time).
  const recent = (data?.signals || [])
    .slice()
    .sort((a, b) => new Date(b.bar_time) - new Date(a.bar_time))
    .slice(0, 5)

  return (
    <div className="panel signal-card">
      <h2>Latest signal <span style={{ color: 'var(--fg-dim)', fontSize: 9, marginLeft: 4 }}>· times in {TZ_LABEL}</span></h2>
      <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
        <div className={`signal-badge ${type}`}>{type === 'NONE' ? 'No signal' : type.replace('_', ' ')}</div>
        {isStale && (
          <span style={{ fontSize: 10, padding: '2px 8px', borderRadius: 10, background: 'rgba(245,176,65,0.15)', color: 'var(--warn)', border: '1px solid var(--warn)', fontWeight: 600 }}>
            STALE · strategy is flat
          </span>
        )}
      </div>

      {last && (
        <>
          <div className="kv">
            <div className="k">Bar time</div>
            <div className="v">{fmtBar(last.bar_time, timeframe)}</div>
            <div className="k">Age</div>
            <div className="v">{ageLabel(ageBars) || '—'}</div>
            <div className="k">Price</div>
            <div className="v">{fmt(last.price, 4)}</div>
            <div className="k">K / D</div>
            <div className="v">{fmt(last.k, 1)} / {fmt(last.d, 1)}</div>
            <div className="k">Strength</div>
            <div className="v">{strengthPct}%</div>
          </div>
          <div className="strength-bar"><div style={{ width: `${strengthPct}%` }} /></div>
          {last.note && <div style={{ fontSize: 12, color: 'var(--fg-dim)' }}>{last.note}</div>}
        </>
      )}

      {recent.length > 1 && (
        <div style={{ marginTop: 12, paddingTop: 12, borderTop: '1px solid var(--border)' }}>
          <div style={{ fontSize: 11, color: 'var(--fg-dim)', textTransform: 'uppercase', letterSpacing: 1, marginBottom: 6 }}>
            Recent signals
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            {recent.map((s, i) => (
              <div key={`${s.type}-${s.bar_time}-${i}`} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 12, padding: '4px 8px', background: 'var(--panel-2)', borderRadius: 4 }}>
                <span className={`pill ${s.type === 'BUY' || s.type === 'EXIT_SELL' ? 'BUY' : 'SELL'}`} style={{ minWidth: 70, textAlign: 'center' }}>
                  {s.type.replace('_', ' ')}
                </span>
                <span style={{ color: 'var(--fg-dim)', flex: 1, textAlign: 'center' }}>{fmtBar(s.bar_time, timeframe)}</span>
                <span style={{ fontVariantNumeric: 'tabular-nums' }}>{fmt(s.price, 2)}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      <div style={{ marginTop: 12, paddingTop: 12, borderTop: '1px solid var(--border)' }}>
        <div className="kv">
          <div className="k">Last close</div>
          <div className="v">{fmt(data?.last_close, 4)}</div>
          <div className="k">EMA 200</div>
          <div className="v">{fmt(data?.ema_last, 4)}</div>
          {data?.htf_trend && (
            <>
              <div className="k">HTF trend</div>
              <div className="v">{data.htf_trend}</div>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
