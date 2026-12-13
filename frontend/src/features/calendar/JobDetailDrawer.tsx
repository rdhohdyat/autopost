import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  Calendar,
  CheckCircle2,
  Clock,
  Film,
  History,
  Inbox,
  Loader2,
  RotateCcw,
  Save,
  Send,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react'
import { toast } from 'sonner'
import { api, resolveApiUrl } from '../../api/client'
import type { MediaFileItem, PublishAttemptItem, ScheduleItem } from '../../api/types'
import { StatusBadge } from '../../components/StatusBadge'
import { formatDisplayDateTime, isoToDateTimeInput } from '../../utils/format'
import { isLockedStatus } from '../../utils/status'

interface JobDetailDrawerProps {
  jobId: string | null
  onClose: () => void
}

const IG_CAPTION_LIMIT = 2200

function JobDetailBody({
  job,
  attempts,
  loadingAttempts,
  thumbs,
  onClose,
}: {
  job: ScheduleItem
  attempts: PublishAttemptItem[]
  loadingAttempts: boolean
  thumbs: MediaFileItem[]
  onClose: () => void
}) {
  const queryClient = useQueryClient()

  const [waktuInput, setWaktuInput] = useState(() =>
    isoToDateTimeInput(job.scheduled_at || job.waktu),
  )
  const [caption, setCaption] = useState(() => job.caption || '')
  const [cover, setCover] = useState(() => job.cover || '')
  const [labelAiMode, setLabelAiMode] = useState<'inherit' | 'true' | 'false'>(() =>
    job.label_ai === null ? 'inherit' : job.label_ai ? 'true' : 'false',
  )
  const [confirmDelete, setConfirmDelete] = useState(false)

  const invalidateAll = () => {
    void queryClient.invalidateQueries({ queryKey: ['calendar'] })
    void queryClient.invalidateQueries({ queryKey: ['inbox'] })
    void queryClient.invalidateQueries({ queryKey: ['scheduler'] })
    void queryClient.invalidateQueries({ queryKey: ['watch-folders'] })
    void queryClient.invalidateQueries({ queryKey: ['job', job.id] })
    void queryClient.invalidateQueries({ queryKey: ['job-attempts', job.id] })
  }

  const saveMutation = useMutation({
    mutationFn: () => {
      const normalizedWaktu = waktuInput ? waktuInput.replace('T', ' ') : ''
      const nextStatus = job.status === 'queued' && normalizedWaktu ? 'scheduled' : undefined
      return api.updateJob(job.id, {
        caption,
        cover,
        waktu: normalizedWaktu,
        label_ai: labelAiMode === 'inherit' ? null : labelAiMode === 'true',
        ...(nextStatus ? { status: nextStatus } : {}),
      })
    },
    onSuccess: () => {
      toast.success('Perubahan jadwal disimpan')
      invalidateAll()
    },
    onError: (err: Error) => toast.error(err.message),
  })

  const postNowMutation = useMutation({
    mutationFn: () => api.postJobNow(job.id),
    onSuccess: (res) => {
      toast.success(res.message)
      invalidateAll()
    },
    onError: (err: Error) => toast.error(err.message),
  })

  const retryMutation = useMutation({
    mutationFn: () => api.retryJob(job.id),
    onSuccess: () => {
      toast.success('Jadwal direset siap dicoba ulang')
      invalidateAll()
    },
    onError: (err: Error) => toast.error(err.message),
  })

  const autoScheduleMutation = useMutation({
    mutationFn: () => api.autoScheduleJob(job.id),
    onSuccess: (updated) => {
      toast.success(`Dijadwalkan otomatis ke ${updated.waktu}`)
      invalidateAll()
    },
    onError: (err: Error) => toast.error(err.message),
  })

  const unscheduleMutation = useMutation({
    mutationFn: () => api.unscheduleJob(job.id),
    onSuccess: () => {
      toast.info('Video dikembalikan ke Antrean Inbox')
      invalidateAll()
    },
    onError: (err: Error) => toast.error(err.message),
  })

  const deleteMutation = useMutation({
    mutationFn: () => api.deleteJob(job.id),
    onSuccess: () => {
      toast.success('Jadwal berhasil dihapus')
      invalidateAll()
      onClose()
    },
    onError: (err: Error) => toast.error(err.message),
  })

  const videoUrl = resolveApiUrl(job.video_url)
  const coverUrl = resolveApiUrl(job.cover_preview_url)
  const locked = isLockedStatus(job.status)
  const isUploading = job.status === 'uploading' || job.status === 'processing'
  const captionLen = caption.length

  return (
    <>
      {isUploading && job.current_stage && (
        <div className="flex items-center gap-2.5 rounded-xl border border-violet-200 bg-violet-50 px-3.5 py-2.5 text-xs text-violet-900">
          <Loader2 className="h-4 w-4 shrink-0 animate-spin text-violet-600" />
          <div>
            <p className="font-semibold">Sedang diproses</p>
            <p>{job.current_stage}</p>
          </div>
        </div>
      )}

      {job.status === 'failed' && job.last_error_message && (
        <div className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-900">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
          <div className="min-w-0">
            <p className="font-semibold">Gagal Diposting</p>
            <p className="mt-0.5 break-words text-rose-800">{job.last_error_message}</p>
          </div>
        </div>
      )}

      {job.status === 'retry_wait' && job.next_retry_at && (
        <div className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-900">
          <Clock className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
          <div className="min-w-0">
            <p className="font-semibold">
              Menunggu Retry Otomatis ({job.attempt_count}/{job.max_retries})
            </p>
            <p className="mt-0.5">
              Percobaan berikutnya: {formatDisplayDateTime(job.next_retry_at)}
            </p>
            {job.last_error_message && (
              <p className="mt-0.5 break-words text-amber-800">{job.last_error_message}</p>
            )}
          </div>
        </div>
      )}

      {job.status === 'posted' && (
        <div className="flex items-start gap-2.5 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs text-emerald-900">
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
          <div>
            <p className="font-semibold">Berhasil Dipublikasikan</p>
            <p className="mt-0.5">
              {job.published_at ? formatDisplayDateTime(job.published_at) : job.keterangan}
              {job.external_media_id && (
                <span className="ml-1.5 font-mono text-[11px]">
                  (media_id: {job.external_media_id})
                </span>
              )}
            </p>
          </div>
        </div>
      )}

      {/* Video Player & Cover Preview */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="sm:col-span-2">
          {job.video_exists && videoUrl ? (
            <video
              key={videoUrl}
              src={videoUrl}
              controls
              preload="metadata"
              className="max-h-64 w-full rounded-xl border border-slate-200 bg-slate-950 object-contain"
            />
          ) : (
            <div className="flex h-44 flex-col items-center justify-center rounded-xl border border-dashed border-slate-300 bg-slate-50 px-4 text-center text-slate-400">
              <Film className="mb-1.5 h-7 w-7" />
              <p className="text-xs font-medium text-slate-600">File video tidak ditemukan</p>
              <p className="mt-0.5 text-[11px]">{job.file}</p>
            </div>
          )}
        </div>

        <div className="flex flex-col justify-between rounded-xl border border-slate-200 bg-slate-50 p-2.5">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            Preview Cover
          </p>
          {coverUrl ? (
            <img
              src={coverUrl}
              alt="Cover"
              className="mt-2 h-40 w-full rounded-lg border border-slate-200 object-cover"
            />
          ) : (
            <div className="mt-2 flex h-40 flex-col items-center justify-center rounded-lg border border-dashed border-slate-200 bg-white px-2 text-center text-[11px] text-slate-400">
              {cover && !Number.isNaN(Number(cover.replace(',', '.'))) ? (
                <span>Frame detik ke-{cover}</span>
              ) : (
                <span>Otomatis dari frame awal video</span>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Edit Form */}
      <form
        onSubmit={(e) => {
          e.preventDefault()
          saveMutation.mutate()
        }}
        className="space-y-4 rounded-2xl border border-slate-200 bg-slate-50/60 p-4"
      >
        <div>
          <label className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-slate-700">
            <Calendar className="h-3.5 w-3.5 text-indigo-600" />
            Tanggal & Jam Posting
          </label>
          <input
            type="datetime-local"
            value={waktuInput}
            onChange={(e) => setWaktuInput(e.target.value)}
            disabled={locked}
            className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100 disabled:bg-slate-100 disabled:text-slate-500"
          />
          {locked && (
            <p className="mt-1 text-[11px] text-slate-500">
              Jadwal dengan status &ldquo;{job.status}&rdquo; terkunci. Klik Retry jika ingin
              menjadwalkan ulang.
            </p>
          )}
        </div>

        <div>
          <div className="mb-1 flex items-center justify-between">
            <label className="text-xs font-semibold text-slate-700">Caption Reels</label>
            <span
              className={`text-[11px] tabular-nums ${
                captionLen > IG_CAPTION_LIMIT ? 'font-bold text-rose-600' : 'text-slate-400'
              }`}
            >
              {captionLen} / {IG_CAPTION_LIMIT}
            </span>
          </div>
          <textarea
            rows={5}
            value={caption}
            onChange={(e) => setCaption(e.target.value)}
            disabled={isUploading}
            placeholder="Tulis caption Instagram Reels... (kosong = otomatis pakai file .txt jika ada)"
            className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100 disabled:bg-slate-100"
          />
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">
              Cover (File / Detik Frame)
            </label>
            <input
              type="text"
              list="autopost-thumb-options"
              value={cover}
              onChange={(e) => setCover(e.target.value)}
              disabled={isUploading}
              placeholder="mis. thumb.png atau 3.5"
              className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100 disabled:bg-slate-100"
            />
            <datalist id="autopost-thumb-options">
              {thumbs.map((t) => (
                <option key={t.relative_path} value={t.relative_path} />
              ))}
            </datalist>
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700">
              Label Konten AI
            </label>
            <select
              value={labelAiMode}
              onChange={(e) => setLabelAiMode(e.target.value as 'inherit' | 'true' | 'false')}
              disabled={isUploading}
              className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100 disabled:bg-slate-100"
            >
              <option value="inherit">Ikut Pengaturan Global</option>
              <option value="true">Aktif (Pasang Label AI)</option>
              <option value="false">Nonaktif</option>
            </select>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 pt-1">
          <button
            type="submit"
            disabled={saveMutation.isPending || isUploading}
            className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-indigo-700 disabled:opacity-50"
          >
            {saveMutation.isPending ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Save className="h-3.5 w-3.5" />
            )}
            Simpan Perubahan
          </button>

          {!isUploading && (
            <button
              type="button"
              onClick={() => postNowMutation.mutate()}
              disabled={postNowMutation.isPending || !job.video_exists}
              className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-emerald-700 disabled:opacity-50"
            >
              {postNowMutation.isPending ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Send className="h-3.5 w-3.5" />
              )}
              Post Sekarang
            </button>
          )}

          {job.status === 'queued' && (
            <button
              type="button"
              onClick={() => autoScheduleMutation.mutate()}
              disabled={autoScheduleMutation.isPending}
              className="inline-flex items-center gap-1.5 rounded-xl border border-indigo-200 bg-indigo-50 px-3 py-2 text-xs font-semibold text-indigo-700 transition hover:bg-indigo-100 disabled:opacity-50"
            >
              <Sparkles className="h-3.5 w-3.5" />
              Auto-Slot
            </button>
          )}

          {(job.status === 'failed' ||
            job.status === 'retry_wait' ||
            job.status === 'posted') && (
            <button
              type="button"
              onClick={() => retryMutation.mutate()}
              disabled={retryMutation.isPending}
              className="inline-flex items-center gap-1.5 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs font-semibold text-amber-800 transition hover:bg-amber-100 disabled:opacity-50"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Reset / Retry
            </button>
          )}

          {(job.status === 'scheduled' ||
            job.status === 'failed' ||
            job.status === 'retry_wait') && (
            <button
              type="button"
              onClick={() => unscheduleMutation.mutate()}
              disabled={unscheduleMutation.isPending}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-100 disabled:opacity-50"
            >
              <Inbox className="h-3.5 w-3.5" />
              Ke Inbox
            </button>
          )}
        </div>
      </form>

      {/* Publish Attempts History */}
      <div className="space-y-2.5">
        <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-slate-500">
          <History className="h-3.5 w-3.5" />
          Riwayat Percobaan ({attempts.length})
        </div>

        {loadingAttempts ? (
          <p className="text-xs text-slate-400">Memuat riwayat...</p>
        ) : attempts.length === 0 ? (
          <p className="rounded-xl border border-dashed border-slate-200 px-3.5 py-4 text-center text-xs text-slate-400">
            Belum ada riwayat percobaan publikasi untuk video ini.
          </p>
        ) : (
          <div className="space-y-2">
            {attempts.map((att) => (
              <div
                key={att.id}
                className="rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-slate-800">Percobaan #{att.attempt_no}</span>
                  <div className="flex items-center gap-2">
                    {att.error_category && (
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium uppercase text-slate-600">
                        {att.error_category}
                      </span>
                    )}
                    <StatusBadge status={att.status} compact />
                  </div>
                </div>
                <p className="mt-1 text-[11px] text-slate-500">
                  Mulai: {formatDisplayDateTime(att.started_at)}
                  {att.finished_at && ` • Selesai: ${formatDisplayDateTime(att.finished_at)}`}
                </p>
                {att.stage_reached && (
                  <p className="mt-0.5 text-[11px] text-slate-600">Tahap: {att.stage_reached}</p>
                )}
                {att.external_media_id && (
                  <p className="mt-0.5 font-mono text-[11px] text-emerald-700">
                    media_id: {att.external_media_id}
                  </p>
                )}
                {att.error_message && (
                  <p className="mt-1 rounded-lg bg-rose-50 px-2 py-1 text-[11px] text-rose-700">
                    {att.error_message}
                  </p>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Danger Zone */}
      {!isUploading && (
        <div className="flex items-center justify-between rounded-xl border border-rose-200/80 bg-rose-50/40 px-4 py-3">
          <span className="text-xs text-slate-600">
            Hapus jadwal ini dari kalender (file video asli di komputer tetap aman)
          </span>
          {confirmDelete ? (
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => setConfirmDelete(false)}
                className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-600"
              >
                Batal
              </button>
              <button
                type="button"
                onClick={() => deleteMutation.mutate()}
                disabled={deleteMutation.isPending}
                className="rounded-lg bg-rose-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-rose-700"
              >
                Ya, Hapus
              </button>
            </div>
          ) : (
            <button
              type="button"
              onClick={() => setConfirmDelete(true)}
              className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-rose-600 transition hover:bg-rose-50"
            >
              <Trash2 className="h-3.5 w-3.5" />
              Hapus
            </button>
          )}
        </div>
      )}
    </>
  )
}

export function JobDetailDrawer({ jobId, onClose }: JobDetailDrawerProps) {
  const { data: job, isLoading } = useQuery({
    queryKey: ['job', jobId],
    queryFn: () => api.getJob(jobId!),
    enabled: Boolean(jobId),
  })

  const { data: attempts = [], isLoading: loadingAttempts } = useQuery({
    queryKey: ['job-attempts', jobId],
    queryFn: () => api.getJobAttempts(jobId!),
    enabled: Boolean(jobId),
  })

  const { data: thumbsData } = useQuery({
    queryKey: ['media-thumbs'],
    queryFn: () => api.getMediaThumbs(),
    enabled: Boolean(jobId),
    staleTime: 60_000,
  })

  if (!jobId) return null

  const formKey = job
    ? `${job.id}|${job.status}|${job.scheduled_at ?? ''}|${job.caption}|${job.cover}|${String(
        job.label_ai,
      )}`
    : jobId

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/35 backdrop-blur-[1px]">
      <div className="fixed inset-0" onClick={onClose} aria-hidden="true" />

      <div className="relative z-10 flex h-full w-full max-w-xl flex-col bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h2 className="truncate text-base font-bold text-slate-900">
                {job?.file || 'Detail Konten'}
              </h2>
              {job && <StatusBadge status={job.status} compact />}
            </div>
            <p className="mt-0.5 text-xs text-slate-500">
              ID: <span className="font-mono">{jobId}</span>
              {job?.scheduled_at && ` • ${formatDisplayDateTime(job.scheduled_at)}`}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto p-5">
          {isLoading || !job ? (
            <div className="flex items-center justify-center gap-2 py-20 text-slate-400">
              <Loader2 className="h-5 w-5 animate-spin" />
              <span className="text-sm">Memuat detail video...</span>
            </div>
          ) : (
            <JobDetailBody
              key={formKey}
              job={job}
              attempts={attempts}
              loadingAttempts={loadingAttempts}
              thumbs={thumbsData?.items || []}
              onClose={onClose}
            />
          )}
        </div>
      </div>
    </div>
  )
}
