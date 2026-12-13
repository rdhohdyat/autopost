import {
  AlertCircle,
  CheckCircle2,
  Clock,
  Inbox,
  Loader2,
  RefreshCw,
} from 'lucide-react'
import type { JobStatus } from '../api/types'
import { getStatusMeta } from '../utils/status'

export function StatusIcon({
  status,
  className = 'w-3.5 h-3.5',
}: {
  status: string
  className?: string
}) {
  const s = status.toLowerCase()
  if (s === 'posted') return <CheckCircle2 className={className} />
  if (s === 'uploading' || s === 'processing') {
    return <Loader2 className={`${className} animate-spin`} />
  }
  if (s === 'retry_wait') return <RefreshCw className={className} />
  if (s === 'failed') return <AlertCircle className={className} />
  if (s === 'queued') return <Inbox className={className} />
  return <Clock className={className} />
}

export function StatusBadge({
  status,
  compact = false,
}: {
  status: JobStatus | string
  compact?: boolean
}) {
  const meta = getStatusMeta(status)
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border font-medium ${meta.badgeClass} ${
        compact ? 'px-2 py-0.5 text-[11px]' : 'px-2.5 py-0.5 text-xs'
      }`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${meta.dotClass} ${meta.pulse ? 'animate-pulse' : ''}`}
      />
      {compact ? meta.shortLabel : meta.label}
    </span>
  )
}
