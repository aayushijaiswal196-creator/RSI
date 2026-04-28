// All UI timestamps render in IST. Backend sends UTC ISO strings; we let
// Intl.DateTimeFormat handle the conversion via the timeZone option.
export const TZ = 'Asia/Kolkata'
export const TZ_LABEL = 'IST'

const dtfDateTime = new Intl.DateTimeFormat('en-GB', {
  timeZone: TZ,
  year: '2-digit', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', hour12: false,
})

const dtfDate = new Intl.DateTimeFormat('en-GB', {
  timeZone: TZ,
  year: 'numeric', month: '2-digit', day: '2-digit',
})

const dtfTime = new Intl.DateTimeFormat('en-GB', {
  timeZone: TZ,
  hour: '2-digit', minute: '2-digit', hour12: false,
})

// Parse a backend timestamp safely. Some endpoints return tz-aware strings
// ("...Z" or "+00:00"), but values that round-trip through SQLite lose their
// tzinfo and come back naive ("2026-04-27T09:05:00"). JavaScript's Date
// constructor treats naive strings as *local* time, which silently shifts
// every label by the browser's UTC offset. We normalize by appending "Z"
// when no explicit timezone marker is present, so everything is parsed as
// UTC and formatted into IST by Intl.DateTimeFormat.
function parseAsUTC(t) {
  if (t instanceof Date) return t
  if (typeof t !== 'string') return new Date(t)
  const tail = t.slice(10) // skip the date portion (YYYY-MM-DD)
  const hasTz = /Z$/i.test(t) || /[+-]\d\d:?\d\d$/.test(tail)
  return new Date(hasTz ? t : t + 'Z')
}

export function fmtIST(t) {
  if (!t) return '—'
  return dtfDateTime.format(parseAsUTC(t))
}

export function fmtISTDate(t) {
  if (!t) return '—'
  return dtfDate.format(parseAsUTC(t))
}

export function fmtISTTime(t) {
  if (!t) return '—'
  return dtfTime.format(parseAsUTC(t))
}

// timeframe-aware: daily → date only, anything else → date + HH:MM
export function fmtBar(t, timeframe) {
  if (timeframe === '1d') return fmtISTDate(t)
  return fmtIST(t)
}
