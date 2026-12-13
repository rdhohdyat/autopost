import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CalendarPlus, Film, Inbox, Loader2, X } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '../../api/client'
import type { VideoInboxItem } from '../../api/types'
import { toLocalDateTimeInput } from '../../utils/format'

interface ScheduleCreateModalProps {
  open: boolean
  initialDate: Date | null
  inboxItems: VideoInboxItem[]
  onClose: () => void
}

function ScheduleCreateForm({
  initialDate,
  inboxItems,
  onClose,
}: {
  initialDate: Date | null
  inboxItems: VideoInboxItem[]
  onClose: () => void
}) {
  const queryClient = useQueryClient()
  const hasInbox = inboxItems.length > 0
  const firstInbox = hasInbox ? inboxItems[0] : null

  const [sourceMode, setSourceMode] = useState<'inbox' | 'library'>(hasInbox ? 'inbox' : 'library')
  const [selectedInboxJobId, setSelectedInboxJobId] = useState(firstInbox?.job_id ?? '')
  const [selectedFile, setSelectedFile] = useState('')
  const [waktuInput, setWaktuInput] = useState(() => {
    const dt = initialDate ? new Date(initialDate) : new Date(Date.now() + 60 * 60 * 1000)
    return toLocalDateTimeInput(dt)
  })
  const [caption, setCaption] = useState(
    firstInbox ? firstInbox.caption || firstInbox.sidecar_caption || '' : '',
  )
  const [cover, setCover] = useState(firstInbox?.cover_value ?? '')

  const { data: mediaVideos } = useQuery({
    queryKey: ['media-videos'],
    queryFn: () => api.getMediaVideos(),
    enabled: sourceMode === 'library',
    staleTime: 30_000,
  })

  const handleSelectInbox = (jobId: string) => {
    setSelectedInboxJobId(jobId)
    const found = inboxItems.find((x) => x.job_id === jobId)
    if (found) {
      setCaption(found.caption || found.sidecar_caption || '')
      setCover(found.cover_value || '')
    }
  }

  const handleSelectMediaFile = (relPath: string) => {
    setSelectedFile(relPath)
    const found = mediaVideos?.items.find((x) => x.relative_path === relPath)
    if (found) {
      if (found.caption_txt) setCaption(found.caption_txt)
      if (found.matched_cover) setCover(found.matched_cover)
    }
  }

  const submitMutation = useMutation({
    mutationFn: async () => {
      if (!waktuInput) throw new Error('Pilih tanggal & jam tayang terlebih dahulu')
      const formattedWaktu = waktuInput.replace('T', ' ')

      if (sourceMode === 'inbox') {
        if (!selectedInboxJobId) throw new Error('Pilih video dari antrean Inbox')
        await api.updateJob(selectedInboxJobId, {
          caption,
          cover,
          waktu: formattedWaktu,
          status: 'scheduled',
        })
        return
      }

      if (!selectedFile.trim()) throw new Error('Pilih atau masukkan nama file video')
      await api.createJob({
        file: selectedFile.trim(),
        caption,
        cover,
        waktu: formattedWaktu,
        status: 'scheduled',
      })
    },
    onSuccess: () => {
      toast.success('Jadwal posting berhasil ditambahkan ke kalender')
      void queryClient.invalidateQueries({ queryKey: ['calendar'] })
      void queryClient.invalidateQueries({ queryKey: ['inbox'] })
      void queryClient.invalidateQueries({ queryKey: ['scheduler'] })
      void queryClient.invalidateQueries({ queryKey: ['watch-folders'] })
      onClose()
    },
    onError: (err: Error) => toast.error(err.message),
  })

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        submitMutation.mutate()
      }}
      className="space-y-4 p-5"
    >
      <div className="grid grid-cols-2 gap-2 rounded-xl bg-slate-100 p-1">
        <button
          type="button"
          onClick={() => setSourceMode('inbox')}
          className={`inline-flex items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-semibold transition ${
            sourceMode === 'inbox'
              ? 'bg-white text-indigo-700 shadow-2xs'
              : 'text-slate-600 hover:text-slate-900'
          }`}
        >
          <Inbox className="h-3.5 w-3.5" />
          Dari Inbox ({inboxItems.length})
        </button>
        <button
          type="button"
          onClick={() => setSourceMode('library')}
          className={`inline-flex items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-semibold transition ${
            sourceMode === 'library'
              ? 'bg-white text-indigo-700 shadow-2xs'
              : 'text-slate-600 hover:text-slate-900'
          }`}
        >
          <Film className="h-3.5 w-3.5" />
          File Media Lokal
        </button>
      </div>

      {sourceMode === 'inbox' ? (
        <div>
          <label className="mb-1 block text-xs font-semibold text-slate-700">
            Video di Antrean Inbox
          </label>
          {inboxItems.length === 0 ? (
            <p className="rounded-xl border border-dashed border-slate-200 bg-slate-50 px-3 py-3 text-xs text-slate-500">
              Antrean Inbox kosong. Beralih ke tab &ldquo;File Media Lokal&rdquo; atau taruh hasil
              render baru ke folder pantauan.
            </p>
          ) : (
            <select
              value={selectedInboxJobId}
              onChange={(e) => handleSelectInbox(e.target.value)}
              className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
            >
              {inboxItems.map((item) => (
                <option key={item.job_id} value={item.job_id}>
                  {item.filename}
                  {item.watch_folder_name ? ` (${item.watch_folder_name})` : ''}
                </option>
              ))}
            </select>
          )}
        </div>
      ) : (
        <div>
          <label className="mb-1 block text-xs font-semibold text-slate-700">
            File Video di Folder Media
          </label>
          <select
            value={selectedFile}
            onChange={(e) => handleSelectMediaFile(e.target.value)}
            className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
          >
            <option value="">-- Pilih file video --</option>
            {(mediaVideos?.items || []).map((v) => (
              <option key={v.relative_path} value={v.relative_path}>
                {v.relative_path}
              </option>
            ))}
          </select>
        </div>
      )}

      <div>
        <label className="mb-1 block text-xs font-semibold text-slate-700">
          Tanggal & Jam Posting
        </label>
        <input
          type="datetime-local"
          value={waktuInput}
          onChange={(e) => setWaktuInput(e.target.value)}
          required
          className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
        />
      </div>

      <div>
        <label className="mb-1 block text-xs font-semibold text-slate-700">Caption</label>
        <textarea
          rows={3}
          value={caption}
          onChange={(e) => setCaption(e.target.value)}
          placeholder="Kosongkan untuk otomatis memakai file .txt jika ada"
          className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
        />
      </div>

      <div>
        <label className="mb-1 block text-xs font-semibold text-slate-700">
          Cover (Opsional: nama file cover atau detik frame)
        </label>
        <input
          type="text"
          value={cover}
          onChange={(e) => setCover(e.target.value)}
          placeholder="mis. cover.png atau 2.5"
          className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
        />
      </div>

      <div className="flex items-center justify-end gap-2 border-t border-slate-100 pt-3">
        <button
          type="button"
          onClick={onClose}
          className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50"
        >
          Batal
        </button>
        <button
          type="submit"
          disabled={submitMutation.isPending}
          className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-indigo-700 disabled:opacity-50"
        >
          {submitMutation.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          Simpan ke Kalender
        </button>
      </div>
    </form>
  )
}

export function ScheduleCreateModal({
  open,
  initialDate,
  inboxItems,
  onClose,
}: ScheduleCreateModalProps) {
  if (!open) return null

  const modalKey = `${initialDate?.getTime() ?? 'now'}-${inboxItems.length}`

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-[1px]">
      <div className="fixed inset-0" onClick={onClose} aria-hidden="true" />

      <div className="relative z-10 w-full max-w-lg rounded-2xl border border-slate-200 bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
          <div className="flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-slate-100 text-slate-500">
              <CalendarPlus className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-sm font-medium text-slate-900">Jadwalkan Video Baru</h2>
              <p className="text-[11px] text-slate-500">
                Pilih video dari Antrean Inbox atau direktori media lokal
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <ScheduleCreateForm
          key={modalKey}
          initialDate={initialDate}
          inboxItems={inboxItems}
          onClose={onClose}
        />
      </div>
    </div>
  )
}
