import React, { useEffect, useState } from 'react'
import { fetchTrades } from '../api.js'
import { fmtBar, TZ_LABEL } from '../utils/time.js'

function fmt(n, d = 2) {
  if (n == null || Number.isNaN(n)) return '—'
  return Number(n).toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d })
}

export default function RecentTrades({ ticker, timeframe, liveTrades }) {
  const [trades, setTrades] = useState([])

  useEffect(() => {
    let alive = true
    const load = async () => {
      try {
        const t = await fetchTrades(ticker ? { ticker, limit: 5 } : { limit: 5 })
        if (alive) setTrades(t)
      } catch { /* ignore */ }
    }
    load()
    const id = setInterval(load, 15000)
    return () => { alive = false; clearInterval(id) }
  }, [ticker])

  const list = ((liveTrades && liveTrades.length ? liveTrades : trades) || []).slice(0, 5)

  return (
    <div className="panel">
      <h2>Recent trades <span style={{ color: 'var(--fg-dim)', fontSize: 9, marginLeft: 4 }}>· times in {TZ_LABEL}</span></h2>
      {list.length === 0 ? (
        <div style={{ fontSize: 12, color: 'var(--fg-dim)' }}>No trades yet — run analysis or start the live feed.</div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          {list.map((t) => {
            const isOpen = t.status === 'OPEN'
            const pnlColor = (t.pnl_pct ?? 0) >= 0 ? 'pnl-pos' : 'pnl-neg'
            return (
              <div
                key={t.id}
                style={{
                  background: 'var(--panel-2)',
                  borderRadius: 6,
                  padding: '8px 10px',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 4,
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <span className={`pill ${t.side}`}>{t.side}</span>
                  <span className={`pill ${t.status}`}>{t.status}</span>
                </div>
                <div style={{ fontSize: 11, color: 'var(--fg-dim)', display: 'flex', justifyContent: 'space-between' }}>
                  <span>Entry</span>
                  <span style={{ color: 'var(--fg)', fontVariantNumeric: 'tabular-nums' }}>{fmt(t.entry_price, 4)}</span>
                </div>
                <div style={{ fontSize: 10, color: 'var(--fg-dim)', textAlign: 'right' }}>
                  {fmtBar(t.entry_time, t.timeframe || timeframe)}
                </div>
                {!isOpen && (
                  <>
                    <div style={{ fontSize: 11, color: 'var(--fg-dim)', display: 'flex', justifyContent: 'space-between' }}>
                      <span>Exit</span>
                      <span style={{ color: 'var(--fg)', fontVariantNumeric: 'tabular-nums' }}>{fmt(t.exit_price, 4)}</span>
                    </div>
                    <div style={{ fontSize: 10, color: 'var(--fg-dim)', textAlign: 'right' }}>
                      {fmtBar(t.exit_time, t.timeframe || timeframe)}
                    </div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, marginTop: 2, paddingTop: 4, borderTop: '1px solid var(--border)' }}>
                      <span style={{ color: 'var(--fg-dim)' }}>{t.reason || 'closed'}</span>
                      <span className={pnlColor} style={{ fontWeight: 600, fontVariantNumeric: 'tabular-nums' }}>
                        {t.pnl_pct == null ? '—' : `${fmt(t.pnl_pct, 2)}%`}
                      </span>
                    </div>
                  </>
                )}
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
