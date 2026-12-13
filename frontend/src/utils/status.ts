import type { JobStatus } from '../api/types'

export interface StatusMeta {
  label: string
  shortLabel: string
  badgeClass: string
  cardClass: string
  dotClass: string
  accentClass: string
  pulse?: boolean
}

const STATUS_MAP: Record<string, StatusMeta> = {
  posted: {
    label: 'Berhasil Diposting',
    shortLabel: 'Posted',
    badgeClass: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    cardClass: 'bg-emerald-50/95 border-emerald-200/90 text-emerald-950 hover:bg-emerald-100/80',
    dotClass: 'bg-emerald-500',
    accentClass: 'border-l-emerald-500',
  },
  scheduled: {
    label: 'Menunggu Jadwal',
    shortLabel: 'Menunggu',
    badgeClass: 'bg-sky-50 text-sky-700 border-sky-200',
    cardClass: 'bg-sky-50/95 border-sky-200/90 text-sky-950 hover:bg-sky-100/80',
    dotClass: 'bg-sky-500',
    accentClass: 'border-l-sky-500',
  },
  uploading: {
    label: 'Sedang Upload',
    shortLabel: 'Uploading',
    badgeClass: 'bg-violet-50 text-violet-700 border-violet-300',
    cardClass: 'bg-violet-50 border-violet-300 text-violet-950 ring-1 ring-violet-300/60',
    dotClass: 'bg-violet-500',
    accentClass: 'border-l-violet-500',
    pulse: true,
  },
  processing: {
    label: 'Diproses Instagram',
    shortLabel: 'Processing',
    badgeClass: 'bg-violet-50 text-violet-700 border-violet-300',
    cardClass: 'bg-violet-50 border-violet-300 text-violet-950 ring-1 ring-violet-300/60',
    dotClass: 'bg-violet-500',
    accentClass: 'border-l-violet-500',
    pulse: true,
  },
  retry_wait: {
    label: 'Menunggu Retry',
    shortLabel: 'Retry',
    badgeClass: 'bg-amber-50 text-amber-800 border-amber-200',
    cardClass: 'bg-amber-50/95 border-amber-200 text-amber-950 hover:bg-amber-100/80',
    dotClass: 'bg-amber-500',
    accentClass: 'border-l-amber-500',
  },
  failed: {
    label: 'Gagal Diposting',
    shortLabel: 'Gagal',
    badgeClass: 'bg-rose-50 text-rose-700 border-rose-200',
    cardClass: 'bg-rose-50/95 border-rose-200 text-rose-950 hover:bg-rose-100/80',
    dotClass: 'bg-rose-500',
    accentClass: 'border-l-rose-500',
  },
  queued: {
    label: 'Antrean Inbox',
    shortLabel: 'Inbox',
    badgeClass: 'bg-slate-100 text-slate-700 border-slate-200',
    cardClass: 'bg-slate-50 border-slate-200 text-slate-900 hover:bg-slate-100',
    dotClass: 'bg-slate-400',
    accentClass: 'border-l-slate-500',
  },
}

export function getStatusMeta(status: JobStatus | string): StatusMeta {
  return STATUS_MAP[status.toLowerCase()] || STATUS_MAP.scheduled
}

export function isLockedStatus(status: string): boolean {
  const s = status.toLowerCase()
  return s === 'posted' || s === 'uploading' || s === 'processing'
}
