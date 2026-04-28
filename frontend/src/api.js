const API_BASE = ''  // proxied by Vite during dev

export async function analyze(payload) {
  const r = await fetch(`${API_BASE}/api/analyze`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!r.ok) {
    const err = await r.json().catch(() => ({ detail: r.statusText }))
    throw new Error(err.detail || 'analyze failed')
  }
  return r.json()
}

export async function fetchTrades(params = {}) {
  const q = new URLSearchParams(params).toString()
  const r = await fetch(`${API_BASE}/api/trades${q ? `?${q}` : ''}`)
  if (!r.ok) throw new Error('failed to load trades')
  return r.json()
}

export async function fetchPnlSummary(ticker) {
  const q = ticker ? `?ticker=${encodeURIComponent(ticker)}` : ''
  const r = await fetch(`${API_BASE}/api/pnl-summary${q}`)
  if (!r.ok) throw new Error('failed to load pnl')
  return r.json()
}

export function openWebSocket(subscription, onMessage, onError) {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  const ws = new WebSocket(`${proto}//${window.location.host}/ws`)
  ws.onopen = () => {
    ws.send(JSON.stringify({ action: 'subscribe', ...subscription }))
  }
  ws.onmessage = (ev) => {
    try {
      const data = JSON.parse(ev.data)
      onMessage(data)
    } catch (e) {
      console.error('bad ws payload', e)
    }
  }
  ws.onerror = (e) => { if (onError) onError(e) }
  return ws
}
