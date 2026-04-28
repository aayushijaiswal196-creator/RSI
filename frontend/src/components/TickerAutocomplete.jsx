import React, { useEffect, useRef, useState } from 'react'

const CACHE = new Map()

async function searchSymbols(q) {
  const key = q.trim().toUpperCase()
  if (CACHE.has(key)) return CACHE.get(key)
  const url = `/api/symbols/search?q=${encodeURIComponent(q)}&limit=10`
  const r = await fetch(url)
  if (!r.ok) return []
  const data = await r.json()
  CACHE.set(key, data)
  return data
}

const TYPE_BADGE = {
  crypto: { label: 'CRYPTO', color: '#f5b041' },
  stock: { label: 'STOCK', color: '#4f8cff' },
  index: { label: 'INDEX', color: '#26a69a' },
}

export default function TickerAutocomplete({ value, onChange, placeholder }) {
  const [open, setOpen] = useState(false)
  const [results, setResults] = useState([])
  const [highlight, setHighlight] = useState(0)
  const [loading, setLoading] = useState(false)
  const wrapRef = useRef(null)
  const debounceRef = useRef(null)

  useEffect(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current)
    debounceRef.current = setTimeout(async () => {
      setLoading(true)
      try {
        const data = await searchSymbols(value || '')
        setResults(data)
        setHighlight(0)
      } finally {
        setLoading(false)
      }
    }, 120)
    return () => debounceRef.current && clearTimeout(debounceRef.current)
  }, [value])

  useEffect(() => {
    const onClick = (e) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target)) setOpen(false)
    }
    document.addEventListener('mousedown', onClick)
    return () => document.removeEventListener('mousedown', onClick)
  }, [])

  const pick = (sym) => {
    onChange(sym.symbol)
    setOpen(false)
  }

  const onKeyDown = (e) => {
    if (!open && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
      setOpen(true)
      return
    }
    if (!open) return
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setHighlight((h) => Math.min(h + 1, results.length - 1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setHighlight((h) => Math.max(h - 1, 0))
    } else if (e.key === 'Enter' && results[highlight]) {
      e.preventDefault()
      pick(results[highlight])
    } else if (e.key === 'Escape') {
      setOpen(false)
    }
  }

  return (
    <div className="autocomplete" ref={wrapRef}>
      <input
        value={value}
        onChange={(e) => { onChange(e.target.value.toUpperCase()); setOpen(true) }}
        onFocus={() => setOpen(true)}
        onKeyDown={onKeyDown}
        placeholder={placeholder}
        autoComplete="off"
        spellCheck="false"
      />
      {open && results.length > 0 && (
        <ul className="autocomplete-list" role="listbox">
          {results.map((s, i) => {
            const badge = TYPE_BADGE[s.type] || { label: s.exchange, color: '#8a92a6' }
            return (
              <li
                key={`${s.symbol}-${s.exchange}`}
                role="option"
                aria-selected={i === highlight}
                className={i === highlight ? 'active' : ''}
                onMouseEnter={() => setHighlight(i)}
                onMouseDown={(e) => { e.preventDefault(); pick(s) }}
              >
                <div className="ac-row">
                  <span className="ac-sym">{s.symbol}</span>
                  <span className="ac-badge" style={{ color: badge.color, borderColor: badge.color }}>
                    {badge.label}
                  </span>
                </div>
                <div className="ac-name">{s.name}</div>
              </li>
            )
          })}
          {loading && <li className="ac-loading">searching…</li>}
        </ul>
      )}
    </div>
  )
}
