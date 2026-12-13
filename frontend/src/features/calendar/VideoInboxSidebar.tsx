import { useEffect, useRef } from 'react'
import { Draggable } from '@fullcalendar/interaction'
import {
  CalendarPlus,
  EyeOff,
  FileText,
  Film,
  FolderSearch,
  GripVertical,
  Image as ImageIcon,
  Inbox,
  Loader2,
  Sparkles,
} from 'lucide-react'
import { resolveApiUrl } from '../../api/client'
import type { VideoInboxItem } from '../../api/types'
import { formatDuration, formatFileSize } from '../../utils/format'
import { IgnoredVideosSection } from './IgnoredVideosSection'

interface VideoInboxSidebarProps {
  items: VideoInboxItem[]
  isLoading: boolean
  isScanning: boolean
  autoSchedulingId: string | null
  ignoringVideoId: number | null
  onSelectJob: (jobId: string) => void
  onAutoSchedule: (jobId: string) => void
  onIgnoreVideo: (videoId: number) => void
  onScanAllFolders: () => void
}

export function VideoInboxSidebar({
  items,
  isLoading,
  isScanning,
  autoSchedulingId,
  ignoringVideoId,
  onSelectJob,
  onAutoSchedule,
  onIgnoreVideo,
  onScanAllFolders,
}: VideoInboxSidebarProps) {
  const listRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    const el = listRef.current
    if (!el) return

    const draggable = new Draggable(el, {
      itemSelector: '[data-inbox-job-id]',
      eventData(eventEl) {
        const jobId = eventEl.getAttribute('data-inbox-job-id') || ''
        const title = eventEl.getAttribute('data-inbox-title') || 'Video Baru'
        return {
          id: `inbox-drop-${jobId}`,
          title,
          duration: '00:45',
          extendedProps: {
            fromInbox: true,
            jobId,
          },
        }
      },
    })

    return () => {
      draggable.destroy()
    }
  }, [])

  return (
    <aside className="flex w-full shrink-0 flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs lg:w-80 xl:w-84">
      <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3.5">
        <div className="flex items-center gap-2">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-slate-100 text-slate-500">
            <Inbox className="h-4 w-4" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-[15px] font-medium text-slate-900">Antrean Video</h2>
              <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-bold tabular-nums text-slate-600">
                {items.length}
              </span>
            </div>
            <p className="text-xs text-slate-500">Tarik video ke tanggal di kalender</p>
          </div>
        </div>

        <button
          type="button"
          onClick={onScanAllFolders}
          disabled={isScanning}
          title="Scan folder pantauan sekarang"
          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
        >
          {isScanning ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin text-slate-500" />
          ) : (
            <FolderSearch className="h-3.5 w-3.5 text-slate-500" />
          )}
          <span>Scan</span>
        </button>
      </div>

      <div ref={listRef} className="max-h-[480px] flex-1 space-y-2.5 overflow-y-auto bg-slate-50/60 p-3 lg:max-h-none lg:min-h-0">
        {isLoading ? (
          <div className="flex flex-col items-center justify-center gap-2 py-12 text-slate-400">
            <Loader2 className="h-5 w-5 animate-spin" />
            <span className="text-xs">Memuat antrean video...</span>
          </div>
        ) : items.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50/70 px-4 py-8 text-center">
            <Film className="mx-auto mb-2 h-7 w-7 text-slate-300" />
            <p className="text-xs font-semibold text-slate-700">Antrean Inbox kosong</p>
            <p className="mt-1 text-[11px] leading-relaxed text-slate-500">
              Taruh hasil render baru di folder pantauan, maka video akan otomatis muncul di sini.
            </p>
          </div>
        ) : (
          items.map((item) => {
            const coverUrl = resolveApiUrl(item.cover_url)
            const duration = formatDuration(item.duration_sec)
            const isAutoBusy = autoSchedulingId === item.job_id
            const isIgnoreBusy = ignoringVideoId === item.video_id

            return (
              <div
                key={item.job_id}
                data-inbox-job-id={item.job_id}
                data-inbox-title={item.filename}
                className="group cursor-grab rounded-xl border border-slate-200 bg-white p-3 shadow-2xs transition hover:-translate-y-px hover:border-indigo-300 hover:shadow-md active:cursor-grabbing"
              >
                <div className="flex items-start gap-2.5">
                  <div className="flex items-center gap-1 pt-0.5">
                    <GripVertical className="h-4 w-4 text-slate-300 transition group-hover:text-indigo-500" />
                    <button
                      type="button"
                      onClick={() => onSelectJob(item.job_id)}
                      className="relative h-16 w-12 shrink-0 overflow-hidden rounded-lg border border-slate-200 bg-slate-900 text-slate-300"
                      title="Klik untuk preview video & edit"
                    >
                      {coverUrl ? (
                        <img
                          src={coverUrl}
                          alt={item.filename}
                          className="h-full w-full object-cover"
                        />
                      ) : (
                        <div className="flex h-full w-full items-center justify-center">
                          <Film className="h-4 w-4" />
                        </div>
                      )}
                      {duration && (
                        <span className="absolute bottom-0.5 right-0.5 rounded bg-black/75 px-1 text-[9px] font-semibold tabular-nums text-white">
                          {duration}
                        </span>
                      )}
                    </button>
                  </div>

                  <div className="min-w-0 flex-1">
                    <button
                      type="button"
                      onClick={() => onSelectJob(item.job_id)}
                      className="block w-full text-left"
                    >
                      <p className="truncate text-[13px] font-semibold text-slate-900 group-hover:text-indigo-700">
                        {item.filename}
                      </p>
                    </button>

                    <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
                      <span className="tabular-nums">{formatFileSize(item.file_size_bytes)}</span>
                      {item.watch_folder_name && (
                        <span className="truncate rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600">
                          {item.watch_folder_name}
                        </span>
                      )}
                    </div>

                    <div className="mt-1.5 flex items-center gap-1.5">
                      {item.sidecar_caption && (
                        <span
                          title="Caption .txt otomatis terdeteksi"
                          className="inline-flex items-center gap-0.5 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600"
                        >
                          <FileText className="h-2.5 w-2.5" />
                          .txt
                        </span>
                      )}
                      {item.cover_url && (
                        <span
                          title="Cover gambar otomatis terdeteksi"
                          className="inline-flex items-center gap-0.5 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600"
                        >
                          <ImageIcon className="h-2.5 w-2.5" />
                          Cover
                        </span>
                      )}
                    </div>
                  </div>
                </div>

                <div className="mt-2.5 flex items-center gap-1.5 border-t border-slate-100 pt-2">
                  <button
                    type="button"
                    onClick={() => onAutoSchedule(item.job_id)}
                    disabled={isAutoBusy}
                    className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
                  >
                    {isAutoBusy ? (
                      <Loader2 className="h-3 w-3 animate-spin" />
                    ) : (
                      <Sparkles className="h-3 w-3" />
                    )}
                    Auto-Jadwalkan
                  </button>
                  <button
                    type="button"
                    onClick={() => onSelectJob(item.job_id)}
                    title="Atur jadwal & caption manual"
                    className="inline-flex items-center justify-center rounded-lg border border-slate-200 px-2 py-1.5 text-[11px] font-medium text-slate-600 transition hover:bg-slate-50"
                  >
                    <CalendarPlus className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => onIgnoreVideo(item.video_id)}
                    disabled={isIgnoreBusy}
                    title="Abaikan video ini agar tidak muncul di antrean"
                    className="inline-flex items-center justify-center rounded-lg border border-slate-200 px-2 py-1.5 text-[11px] font-medium text-slate-400 transition hover:border-rose-200 hover:bg-rose-50 hover:text-rose-600 disabled:opacity-50"
                  >
                    {isIgnoreBusy ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <EyeOff className="h-3.5 w-3.5" />
                    )}
                  </button>
                </div>
              </div>
            )
          })
        )}
      </div>

      <IgnoredVideosSection />
    </aside>
  )
}
