import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, ChevronDown, EyeOff, Film, Loader2, Undo2 } from 'lucide-react'
import { toast } from 'sonner'
import { api, resolveApiUrl } from '../../api/client'
import { formatFileSize } from '../../utils/format'

/** Collapsible list of ignored videos with a "Kembalikan" (restore) action. */
export function IgnoredVideosSection() {
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(false)
  const [restoringId, setRestoringId] = useState<number | null>(null)

  const ignoredQuery = useQuery({
    queryKey: ['ignored-videos'],
    queryFn: () => api.getIgnoredVideos(),
    refetchInterval: 60_000,
  })

  const restoreMutation = useMutation({
    mutationFn: (videoId: number) => api.restoreVideo(videoId),
    onMutate: (videoId) => setRestoringId(videoId),
    onSuccess: (res) => {
      if (res.video_exists) toast.success(res.message)
      else toast.warning(res.message)
      void queryClient.invalidateQueries({ queryKey: ['ignored-videos'] })
      void queryClient.invalidateQueries({ queryKey: ['inbox'] })
      void queryClient.invalidateQueries({ queryKey: ['calendar'] })
      void queryClient.invalidateQueries({ queryKey: ['watch-folders'] })
    },
    onError: (err: Error) => toast.error(`Gagal mengembalikan video: ${err.message}`),
    onSettled: () => setRestoringId(null),
  })

  const items = ignoredQuery.data?.items ?? []
  if (items.length === 0) return null

  return (
    <div className="border-t border-slate-200">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex w-full items-center justify-between gap-2 px-4 py-2.5 text-left text-xs font-medium text-slate-600 transition hover:bg-slate-50 hover:text-slate-900"
      >
        <span className="inline-flex items-center gap-2">
          <EyeOff className="h-3.5 w-3.5 text-slate-400" />
          Video diabaikan
          <span className="rounded-full bg-slate-100 px-1.5 text-[11px] font-semibold tabular-nums text-slate-600">
            {items.length}
          </span>
        </span>
        <ChevronDown className={`h-4 w-4 text-slate-400 transition ${open ? 'rotate-180' : ''}`} />
      </button>

      {open && (
        <ul className="max-h-64 space-y-1.5 overflow-y-auto px-3 pb-3">
          {items.map((v) => {
            const cover = resolveApiUrl(v.cover_url)
            const busy = restoringId === v.video_id
            return (
              <li
                key={v.video_id}
                className="flex items-center gap-2.5 rounded-lg border border-slate-200 bg-white px-2.5 py-2"
              >
                <div className="flex h-10 w-7 shrink-0 items-center justify-center overflow-hidden rounded-md bg-slate-900 text-slate-400 opacity-70">
                  {cover ? (
                    <img src={cover} alt="" className="h-full w-full object-cover" />
                  ) : (
                    <Film className="h-3.5 w-3.5" />
                  )}
                </div>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-xs font-medium text-slate-700" title={v.source_path}>
                    {v.filename}
                  </p>
                  <p className="flex items-center gap-1.5 truncate text-[11px] text-slate-400">
                    {v.video_exists ? (
                      <span className="tabular-nums">{formatFileSize(v.file_size_bytes)}</span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-amber-700">
                        <AlertTriangle className="h-3 w-3" />
                        File tidak ditemukan
                      </span>
                    )}
                    {v.watch_folder_name && <span>· {v.watch_folder_name}</span>}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => restoreMutation.mutate(v.video_id)}
                  disabled={busy}
                  title="Kembalikan ke Antrean Video"
                  className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-slate-200 px-2 py-1 text-[11px] font-semibold text-slate-700 transition hover:border-slate-200 hover:bg-slate-100 hover:text-slate-600 disabled:opacity-50"
                >
                  {busy ? <Loader2 className="h-3 w-3 animate-spin" /> : <Undo2 className="h-3 w-3" />}
                  Kembalikan
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
