export function formatFileSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB']
  let size = bytes
  let idx = 0
  while (size >= 1024 && idx < units.length - 1) {
    size /= 1024
    idx += 1
  }
  return `${size >= 10 || idx === 0 ? size.toFixed(0) : size.toFixed(1)} ${units[idx]}`
}

export function formatDuration(seconds: number | null | undefined): string | null {
  if (seconds == null || !Number.isFinite(seconds) || seconds <= 0) return null
  const total = Math.round(seconds)
  const mins = Math.floor(total / 60)
  const secs = total % 60
  return `${mins}:${String(secs).padStart(2, '0')}`
}

export function pad2(n: number): string {
  return String(n).padStart(2, '0')
}

export function toLocalDateTimeInput(date: Date): string {
  return `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())}T${pad2(
    date.getHours(),
  )}:${pad2(date.getMinutes())}`
}

export function toBackendWaktu(date: Date): string {
  return `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())} ${pad2(
    date.getHours(),
  )}:${pad2(date.getMinutes())}`
}

export function isoToDateTimeInput(iso: string | null | undefined): string {
  if (!iso) return ''
  const clean = iso.replace(' ', 'T')
  return clean.slice(0, 16)
}

export function extractTimeHHMM(waktuOrIso: string | null | undefined): string {
  if (!waktuOrIso) return '--:--'
  const normalized = waktuOrIso.replace('T', ' ')
  const parts = normalized.split(' ')
  if (parts.length >= 2) return parts[1].slice(0, 5)
  return '--:--'
}

export function formatDisplayDateTime(isoOrWaktu: string | null | undefined): string {
  if (!isoOrWaktu) return 'Belum dijadwalkan'
  const dt = new Date(isoOrWaktu.replace(' ', 'T'))
  if (Number.isNaN(dt.getTime())) return isoOrWaktu
  return new Intl.DateTimeFormat('id-ID', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(dt)
}
