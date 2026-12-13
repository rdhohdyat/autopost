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
    badgeClass: 'bg-white text-slate-700 border-slate-200',
    cardClass: 'bg-white border-slate-200 text-slate-800 hover:bg-slate-50',
    dotClass: 'bg-emerald-500',
    accentClass: 'border-l-emerald-500',
  },
  scheduled: {
    label: 'Menunggu Jadwal',
    shortLabel: 'Menunggu',
    badgeClass: 'bg-white text-slate-700 border-slate-200',
    cardClass: 'bg-white border-slate-200 text-slate-800 hover:bg-slate-50',
    dotClass: 'bg-sky-500',
    accentClass: 'border-l-sky-500',
  },
  uploading: {
    label: 'Sedang Upload',
    shortLabel: 'Uploading',
    badgeClass: 'bg-white text-slate-700 border-slate-200',
    cardClass: 'bg-white border-slate-200 text-slate-800 hover:bg-slate-50',
    dotClass: 'bg-violet-500',
    accentClass: 'border-l-violet-500',
    pulse: true,
  },
  processing: {
    label: 'Diproses Instagram',
    shortLabel: 'Processing',
    badgeClass: 'bg-white text-slate-700 border-slate-200',
    cardClass: 'bg-white border-slate-200 text-slate-800 hover:bg-slate-50',
    dotClass: 'bg-violet-500',
    accentClass: 'border-l-violet-500',
    pulse: true,
  },
  retry_wait: {
    label: 'Menunggu Retry',
    shortLabel: 'Retry',
    badgeClass: 'bg-white text-slate-700 border-slate-200',
    cardClass: 'bg-white border-slate-200 text-slate-800 hover:bg-slate-50',
    dotClass: 'bg-amber-500',
    accentClass: 'border-l-amber-500',
  },
  failed: {
    label: 'Gagal Diposting',
    shortLabel: 'Gagal',
    badgeClass: 'bg-white text-rose-700 border-rose-200',
    cardClass: 'bg-white border-slate-200 text-slate-800 hover:bg-slate-50',
    dotClass: 'bg-rose-500',
    accentClass: 'border-l-rose-500',
  },
  queued: {
    label: 'Antrean Inbox',
    shortLabel: 'Inbox',
    badgeClass: 'bg-white text-slate-700 border-slate-200',
    cardClass: 'bg-white border-slate-200 text-slate-800 hover:bg-slate-50',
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
