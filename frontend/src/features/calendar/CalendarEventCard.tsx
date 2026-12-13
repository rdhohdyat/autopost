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

  const tooltip = `${timeLabel} — ${job.file}\nStatus: ${meta.label}${
    job.current_stage ? `\nTahap: ${job.current_stage}` : ''
  }${job.last_error_message ? `\nError: ${job.last_error_message}` : ''}`

  if (!isTimeGrid) {
    return (
      <div
        title={tooltip}
        className={`flex w-full items-center gap-1.5 overflow-hidden rounded-md border border-l-[3px] px-1.5 py-[3px] text-left text-xs transition-all ${
          meta.cardClass
        } ${meta.accentClass} ${locked ? 'cursor-pointer' : 'cursor-grab active:cursor-grabbing'}`}
      >
        <StatusIcon status={job.status} className="h-3 w-3 shrink-0" />
        <span className="shrink-0 font-bold tabular-nums">{timeLabel}</span>
        <span className="min-w-0 flex-1 truncate font-medium opacity-90">{displayTitle}</span>
        {locked && <Lock className="h-2.5 w-2.5 shrink-0 opacity-45" />}
      </div>
    )
  }

  return (
    <div
      title={tooltip}
      className={`group flex w-full items-start gap-2 overflow-hidden rounded-md border border-l-[3px] px-1.5 py-1 text-left transition-all ${
        meta.cardClass
      } ${meta.accentClass} ${locked ? 'cursor-pointer' : 'cursor-grab active:cursor-grabbing'} ${
        isActiveUpload ? 'shadow-sm' : ''
      }`}
    >
      {coverUrl ? (
        <img
          src={coverUrl}
          alt=""
          className="h-8 w-6 shrink-0 rounded-sm border border-black/10 object-cover"
        />
      ) : (
        <div className="flex h-8 w-6 shrink-0 items-center justify-center rounded-sm bg-black/5">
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

        <p className="truncate text-xs font-medium leading-snug">{displayTitle}</p>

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
