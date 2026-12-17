import type { Reading } from '../api/types'
import { language } from '../locales'

export function value(n: Reading | undefined, unit = '', places = 2) {
  if (n == null || !Number.isFinite(n)) return '—'
  return n.toLocaleString('en-US', { maximumFractionDigits: places }) + unit
}

export function bytes(n: Reading | undefined) {
  if (n == null) return '—'
  return n >= 2 ** 30 ? value(n / 2 ** 30, ' GiB') : value(n / 2 ** 20, ' MiB', 1)
}

export function duration(n: Reading | undefined) {
  if (n == null) return '—'
  if (n < 60) return value(n, ' s', 2)
  const whole = Math.round(n)
  return [Math.floor(whole / 3600), Math.floor(whole / 60) % 60, whole % 60].map(v => String(v).padStart(2, '0')).join(':')
}

export function stamp(n: Reading | undefined, full = true) {
  if (!n) return '—'
  return new Date(n * 1000).toLocaleString(language.value === 'zh' ? 'zh-CN' : 'en-GB', {
    ...(full ? { year: 'numeric', month: '2-digit', day: '2-digit' } as const : {}),
    hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
  })
}
