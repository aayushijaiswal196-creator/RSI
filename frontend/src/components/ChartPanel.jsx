import React, { useEffect, useRef } from 'react'
import { createChart, CrosshairMode, LineStyle } from 'lightweight-charts'
import { TZ } from '../utils/time.js'

// Render unix-seconds in IST for crosshair tooltip + x-axis tick labels.
const istDateTime = new Intl.DateTimeFormat('en-GB', {
  timeZone: TZ, day: '2-digit', month: '2-digit', year: '2-digit',
  hour: '2-digit', minute: '2-digit', hour12: false,
})
const istTime = new Intl.DateTimeFormat('en-GB', {
  timeZone: TZ, hour: '2-digit', minute: '2-digit', hour12: false,
})
const istDate = new Intl.DateTimeFormat('en-GB', {
  timeZone: TZ, day: '2-digit', month: 'short',
})

function fmtCrosshair(unixSeconds) {
  return istDateTime.format(new Date(unixSeconds * 1000))
}

function fmtTickMark(unixSeconds, tickType) {
  // tickType: 0..4  (Year, Month, DayOfMonth, Time, TimeWithSeconds)
  const ms = unixSeconds * 1000
  if (tickType <= 2) return istDate.format(new Date(ms))
  return istTime.format(new Date(ms))
}

const CHART_OPTS = {
  layout: { background: { color: '#131722' }, textColor: '#d1d4dc' },
  grid: {
    vertLines: { color: '#1f2433' },
    horzLines: { color: '#1f2433' },
  },
  rightPriceScale: { borderColor: '#2a2f3e' },
  timeScale: {
    borderColor: '#2a2f3e',
    timeVisible: true,
    secondsVisible: false,
    tickMarkFormatter: fmtTickMark,
  },
  crosshair: { mode: CrosshairMode.Normal },
  localization: { timeFormatter: fmtCrosshair },
}

function toUnix(t) {
  // lightweight-charts wants seconds since epoch
  return Math.floor(new Date(t).getTime() / 1000)
}

export default function ChartPanel({ data }) {
  const priceRef = useRef(null)
  const rsiRef = useRef(null)
  const chartsRef = useRef({})

  useEffect(() => {
    if (!priceRef.current || !rsiRef.current) return
    const priceChart = createChart(priceRef.current, { ...CHART_OPTS, height: priceRef.current.clientHeight })
    const rsiChart = createChart(rsiRef.current, { ...CHART_OPTS, height: rsiRef.current.clientHeight })

    const candles = priceChart.addCandlestickSeries({
      upColor: '#26a69a', downColor: '#ef5350',
      borderUpColor: '#26a69a', borderDownColor: '#ef5350',
      wickUpColor: '#26a69a', wickDownColor: '#ef5350',
    })
    const ema = priceChart.addLineSeries({ color: '#f5b041', lineWidth: 2, priceLineVisible: false })

    const k = rsiChart.addLineSeries({ color: '#4f8cff', lineWidth: 2, priceLineVisible: false })
    const d = rsiChart.addLineSeries({ color: '#f5b041', lineWidth: 1, priceLineVisible: false })
    rsiChart.applyOptions({
      rightPriceScale: { borderColor: '#2a2f3e' },
    })
    // 80/20 reference lines
    const ob = rsiChart.addLineSeries({ color: '#ef5350', lineWidth: 1, lineStyle: LineStyle.Dashed, priceLineVisible: false })
    const os = rsiChart.addLineSeries({ color: '#26a69a', lineWidth: 1, lineStyle: LineStyle.Dashed, priceLineVisible: false })

    // Sync time scales
    priceChart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
      if (range) rsiChart.timeScale().setVisibleLogicalRange(range)
    })
    rsiChart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
      if (range) priceChart.timeScale().setVisibleLogicalRange(range)
    })

    chartsRef.current = { priceChart, rsiChart, candles, ema, k, d, ob, os }

    const onResize = () => {
      priceChart.applyOptions({ width: priceRef.current.clientWidth, height: priceRef.current.clientHeight })
      rsiChart.applyOptions({ width: rsiRef.current.clientWidth, height: rsiRef.current.clientHeight })
    }
    window.addEventListener('resize', onResize)
    onResize()
    return () => {
      window.removeEventListener('resize', onResize)
      priceChart.remove()
      rsiChart.remove()
      chartsRef.current = {}
    }
  }, [])

  useEffect(() => {
    if (!data || !chartsRef.current.candles) return
    const { candles, indicators, signals } = data
    const c = chartsRef.current

    const candleData = candles.map((row) => ({
      time: toUnix(row.time),
      open: row.open, high: row.high, low: row.low, close: row.close,
    }))
    const emaData = indicators.filter((p) => p.ema != null).map((p) => ({ time: toUnix(p.time), value: p.ema }))
    const kData = indicators.filter((p) => p.k != null).map((p) => ({ time: toUnix(p.time), value: p.k }))
    const dData = indicators.filter((p) => p.d != null).map((p) => ({ time: toUnix(p.time), value: p.d }))
    const obData = indicators.map((p) => ({ time: toUnix(p.time), value: 80 }))
    const osData = indicators.map((p) => ({ time: toUnix(p.time), value: 20 }))

    c.candles.setData(candleData)
    c.ema.setData(emaData)
    c.k.setData(kData)
    c.d.setData(dData)
    c.ob.setData(obData)
    c.os.setData(osData)

    // Markers for signals
    const markers = (signals || []).map((s) => {
      const colorMap = { BUY: '#26a69a', SELL: '#ef5350', EXIT_BUY: '#f5b041', EXIT_SELL: '#f5b041' }
      const labelMap = { BUY: 'BUY', SELL: 'SELL', EXIT_BUY: 'X', EXIT_SELL: 'X' }
      const positionMap = { BUY: 'belowBar', SELL: 'aboveBar', EXIT_BUY: 'aboveBar', EXIT_SELL: 'belowBar' }
      const shapeMap = { BUY: 'arrowUp', SELL: 'arrowDown', EXIT_BUY: 'circle', EXIT_SELL: 'circle' }
      return {
        time: toUnix(s.bar_time),
        position: positionMap[s.type],
        color: colorMap[s.type],
        shape: shapeMap[s.type],
        text: labelMap[s.type],
      }
    }).sort((a, b) => a.time - b.time)
    c.candles.setMarkers(markers)
  }, [data])

  return (
    <div className="panel" style={{ flex: 1, minHeight: 0 }}>
      <h2>Price &amp; Stoch RSI</h2>
      <div className="chart-wrap">
        <div ref={priceRef} className="chart-area" />
        <div ref={rsiRef} className="rsi-area" />
      </div>
    </div>
  )
}
