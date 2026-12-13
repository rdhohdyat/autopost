import type { EventContentArg } from '@fullcalendar/core'
import { Film, Lock } from 'lucide-react'
import { resolveApiUrl } from '../../api/client'
import type { ScheduleItem } from '../../api/types'
import { StatusIcon } from '../../components/StatusBadge'
import { getStatusMeta, isLockedStatus } from '../../utils/status'
import { extractTimeHHMM } from '../../utils/format'

export function CalendarEventCard({ eventInfo }: { eventInfo: EventContentArg }) {
  const job = eventInfo.event.extendedProps.job as ScheduleItem | undefined
  if (!job) {
    return (
      <div className="rounded-md border border-indigo-200 bg-indigo-50 px-2 py-1 text-xs font-medium text-indigo-800 truncate">
        {eventInfo.event.title}
      </div>
    )
  }

  const meta = getStatusMeta(job.status)
  const locked = isLockedStatus(job.status)
  const coverUrl = resolveApiUrl(job.cover_preview_url)
  const timeLabel = extractTimeHHMM(job.scheduled_at || job.waktu)
  const displayTitle = job.caption.trim()
    ? job.caption.trim().split('\n')[0]
    : job.file || 'Tanpa judul'
  const isTimeGrid = eventInfo.view.type !== 'dayGridMonth'
  const isActiveUpload = job.status === 'uploading' || job.status === 'processing'

  return (
    <div
      title={`${timeLabel} — ${job.file}\nStatus: ${meta.label}${
        job.current_stage ? `\nTahap: ${job.current_stage}` : ''
      }${job.last_error_message ? `\nError: ${job.last_error_message}` : ''}`}
      className={`group flex w-full items-start gap-1.5 rounded-lg border px-1.5 py-1 text-left transition-all ${
        meta.cardClass
      } ${locked ? 'cursor-pointer' : 'cursor-grab active:cursor-grabbing'} ${
        isActiveUpload ? 'shadow-sm' : ''
      }`}
    >
      {coverUrl ? (
        <img
          src={coverUrl}
          alt=""
          className="mt-0.5 h-7 w-5 shrink-0 rounded object-cover border border-black/10"
        />
      ) : (
        <div className="mt-0.5 flex h-6 w-5 shrink-0 items-center justify-center rounded bg-black/5">
          <Film className="h-3 w-3 opacity-70" />
        </div>
      )}

      <div className="min-w-0 flex-1">
        <div className="flex items-center justify-between gap-1">
          <span className="inline-flex items-center gap-1 text-[11px] font-bold tabular-nums leading-tight">
            <StatusIcon status={job.status} className="h-3 w-3 shrink-0" />
            {timeLabel}
          </span>
          {locked && <Lock className="h-2.5 w-2.5 shrink-0 opacity-45" />}
        </div>

        <p className="truncate text-[11px] font-medium leading-snug">{displayTitle}</p>

        {isActiveUpload && job.current_stage && (
          <p className="truncate text-[10px] font-medium text-violet-700 animate-pulse">
            {job.current_stage}
          </p>
        )}

        {isTimeGrid && job.status === 'failed' && job.last_error_message && (
          <p className="truncate text-[10px] text-rose-700">{job.last_error_message}</p>
        )}

        {isTimeGrid && job.status === 'retry_wait' && job.next_retry_at && (
          <p className="truncate text-[10px] text-amber-800">
            Retry {extractTimeHHMM(job.next_retry_at)}
          </p>
        )}
      </div>
    </div>
  )
}
