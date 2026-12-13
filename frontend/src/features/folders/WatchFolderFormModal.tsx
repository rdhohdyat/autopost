import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import {
  CheckCircle2,
  Clock,
  FolderOpen,
  Inbox,
  Loader2,
  Plus,
  Search,
  Sparkles,
  X,
  XCircle,
} from 'lucide-react'
import { toast } from 'sonner'
import { api } from '../../api/client'
import type {
  WatchFolderItem,
  WatchFolderPayload,
  WatchFolderValidateResponse,
} from '../../api/types'

interface WatchFolderFormModalProps {
  /** Folder being edited; null = create a new folder. */
  folder: WatchFolderItem | null
  onClose: () => void
  onSaved: () => void
}

type ScheduleMode = 'manual' | 'auto_slot'

function PathCheckResult({ result }: { result: WatchFolderValidateResponse }) {
  const ok = result.exists && result.is_dir && result.readable
  return (
    <div
      className={`mt-2 flex items-start gap-2 rounded-lg border px-3 py-2 text-xs ${
        ok
          ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
          : 'border-rose-200 bg-rose-50 text-rose-800'
      }`}
    >
      {ok ? (
        <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0" />
      ) : (
        <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
      )}
      <div className="min-w-0">
        <p className="font-medium">{result.message}</p>
        {result.resolved_path !== result.path && (
          <p className="truncate font-mono text-[11px] opacity-80">{result.resolved_path}</p>
        )}
      </div>
    </div>
  )
}

const inputClass =
  'w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-800 outline-none transition placeholder:text-slate-400 focus:border-indigo-400 focus:ring-2 focus:ring-indigo-100'

export function WatchFolderFormModal({ folder, onClose, onSaved }: WatchFolderFormModalProps) {
  const isEdit = folder !== null
  const [name, setName] = useState(folder?.name ?? '')
  const [folderPath, setFolderPath] = useState(folder?.folder_path ?? '')
  const [thumbPath, setThumbPath] = useState(folder?.thumb_path ?? '')
  const [recursive, setRecursive] = useState(folder?.recursive ?? true)
  const [isActive, setIsActive] = useState(folder?.is_active ?? true)
  const [mode, setMode] = useState<ScheduleMode>(
    folder?.schedule_mode === 'auto_slot' ? 'auto_slot' : 'manual',
  )
  const [slots, setSlots] = useState<string[]>(folder?.auto_slots ?? ['12:00', '18:00'])
  const [newSlot, setNewSlot] = useState('20:00')

  const [folderCheck, setFolderCheck] = useState<WatchFolderValidateResponse | null>(null)
  const [thumbCheck, setThumbCheck] = useState<WatchFolderValidateResponse | null>(null)

  const checkFolderMutation = useMutation({
    mutationFn: () => api.validateWatchFolderPath(folderPath.trim(), recursive),
    onSuccess: setFolderCheck,
    onError: (err: Error) => toast.error(err.message),
  })

  const checkThumbMutation = useMutation({
    mutationFn: () => api.validateWatchFolderPath(thumbPath.trim(), false),
    onSuccess: setThumbCheck,
    onError: (err: Error) => toast.error(err.message),
  })

  const saveMutation = useMutation({
    mutationFn: () => {
      const payload: WatchFolderPayload = {
        name: name.trim(),
        folder_path: folderPath.trim(),
        thumb_path: thumbPath.trim(),
        recursive,
        is_active: isActive,
        schedule_mode: mode,
        auto_slots: slots,
      }
      return isEdit
        ? api.updateWatchFolder(folder.id, payload)
        : api.createWatchFolder({ ...payload, scan_now: true })
    },
    onSuccess: (saved) => {
      toast.success(isEdit ? `Folder "${saved.name}" diperbarui` : `Folder "${saved.name}" ditambahkan`, {
        description: saved.folder_exists
          ? 'Watcher langsung memantau path ini.'
          : 'Path belum ditemukan di komputer; folder akan dipantau setelah tersedia.',
      })
      onSaved()
    },
    onError: (err: Error) => toast.error(`Gagal menyimpan: ${err.message}`),
  })

  const addSlot = () => {
    const s = newSlot.trim()
    if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(s)) {
      toast.warning('Format jam harus HH:MM, contoh 18:00')
      return
    }
    if (slots.includes(s)) return
    setSlots([...slots, s].sort())
  }

  const canSave =
    name.trim().length > 0 &&
    folderPath.trim().length > 0 &&
    (mode === 'manual' || slots.length > 0) &&
    !saveMutation.isPending

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-sm">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="watch-folder-form-title"
        className="flex max-h-[92vh] w-full max-w-xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
              <FolderOpen className="h-4.5 w-4.5" />
            </div>
            <div>
              <h2 id="watch-folder-form-title" className="text-[15px] font-semibold text-slate-900">
                {isEdit ? 'Edit Folder Pantauan' : 'Tambah Folder Pantauan'}
              </h2>
              <p className="text-xs text-slate-500">
                Video baru di folder ini otomatis masuk ke antrean.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Tutup"
            className="rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-4.5 w-4.5" />
          </button>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto px-5 py-5">
          <div>
            <label htmlFor="wf-name" className="mb-1.5 block text-xs font-semibold text-slate-700">
              Nama folder
            </label>
            <input
              id="wf-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="mis. Render Harian"
              className={inputClass}
            />
          </div>

          <div>
            <label htmlFor="wf-path" className="mb-1.5 block text-xs font-semibold text-slate-700">
              Path folder video
            </label>
            <div className="flex gap-2">
              <input
                id="wf-path"
                value={folderPath}
                onChange={(e) => {
                  setFolderPath(e.target.value)
                  setFolderCheck(null)
                }}
                placeholder="D:/data/konten/post"
                className={`${inputClass} font-mono text-[13px]`}
              />
              <button
                type="button"
                onClick={() => checkFolderMutation.mutate()}
                disabled={!folderPath.trim() || checkFolderMutation.isPending}
                className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 text-[13px] font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
              >
                {checkFolderMutation.isPending ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Search className="h-4 w-4" />
                )}
                Cek Path
              </button>
            </div>
            {folderCheck && <PathCheckResult result={folderCheck} />}
          </div>

          <div>
            <label htmlFor="wf-thumb" className="mb-1.5 block text-xs font-semibold text-slate-700">
              Path folder thumbnail <span className="font-normal text-slate-400">(opsional)</span>
            </label>
            <div className="flex gap-2">
              <input
                id="wf-thumb"
                value={thumbPath}
                onChange={(e) => {
                  setThumbPath(e.target.value)
                  setThumbCheck(null)
                }}
                placeholder="D:/data/konten/post/thumb"
                className={`${inputClass} font-mono text-[13px]`}
              />
              <button
                type="button"
                onClick={() => checkThumbMutation.mutate()}
                disabled={!thumbPath.trim() || checkThumbMutation.isPending}
                className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 text-[13px] font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
              >
                {checkThumbMutation.isPending ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Search className="h-4 w-4" />
                )}
                Cek Path
              </button>
            </div>
            {thumbCheck && <PathCheckResult result={thumbCheck} />}
          </div>

          <div className="grid gap-2 sm:grid-cols-2">
            <label className="flex cursor-pointer items-start gap-2.5 rounded-xl border border-slate-200 px-3 py-2.5 transition hover:bg-slate-50">
              <input
                type="checkbox"
                checked={recursive}
                onChange={(e) => {
                  setRecursive(e.target.checked)
                  setFolderCheck(null)
                }}
                className="mt-0.5 h-4 w-4 rounded border-slate-300 accent-indigo-600"
              />
              <span>
                <span className="block text-[13px] font-semibold text-slate-800">Scan subfolder</span>
                <span className="block text-xs text-slate-500">Ikut memantau folder di dalamnya</span>
              </span>
            </label>
            <label className="flex cursor-pointer items-start gap-2.5 rounded-xl border border-slate-200 px-3 py-2.5 transition hover:bg-slate-50">
              <input
                type="checkbox"
                checked={isActive}
                onChange={(e) => setIsActive(e.target.checked)}
                className="mt-0.5 h-4 w-4 rounded border-slate-300 accent-indigo-600"
              />
              <span>
                <span className="block text-[13px] font-semibold text-slate-800">Aktif</span>
                <span className="block text-xs text-slate-500">Nonaktifkan untuk jeda sementara</span>
              </span>
            </label>
          </div>

          <div>
            <p className="mb-1.5 text-xs font-semibold text-slate-700">Mode penjadwalan</p>
            <div className="grid gap-2 sm:grid-cols-2">
              {(
                [
                  {
                    key: 'manual',
                    title: 'Manual Inbox',
                    desc: 'Video masuk antrean, kamu atur jadwalnya sendiri.',
                    icon: Inbox,
                  },
                  {
                    key: 'auto_slot',
                    title: 'Auto-Slot',
                    desc: 'Video otomatis diisi ke slot jam kosong berikutnya.',
                    icon: Sparkles,
                  },
                ] as const
              ).map((opt) => {
                const active = mode === opt.key
                const Icon = opt.icon
                return (
                  <button
                    key={opt.key}
                    type="button"
                    onClick={() => setMode(opt.key)}
                    aria-pressed={active}
                    className={`flex items-start gap-2.5 rounded-xl border px-3 py-2.5 text-left transition ${
                      active
                        ? 'border-indigo-400 bg-indigo-50 ring-2 ring-indigo-100'
                        : 'border-slate-200 hover:bg-slate-50'
                    }`}
                  >
                    <Icon
                      className={`mt-0.5 h-4 w-4 shrink-0 ${active ? 'text-indigo-600' : 'text-slate-400'}`}
                    />
                    <span>
                      <span className="block text-[13px] font-semibold text-slate-800">{opt.title}</span>
                      <span className="block text-xs text-slate-500">{opt.desc}</span>
                    </span>
                  </button>
                )
              })}
            </div>
          </div>

          {mode === 'auto_slot' && (
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
              <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-slate-700">
                <Clock className="h-3.5 w-3.5 text-indigo-600" />
                Slot jam tayang harian
              </p>
              <div className="flex flex-wrap items-center gap-1.5">
                {slots.length === 0 && (
                  <span className="text-xs text-rose-600">Tambahkan minimal satu slot jam.</span>
                )}
                {slots.map((s) => (
                  <span
                    key={s}
                    className="inline-flex items-center gap-1 rounded-full border border-indigo-200 bg-white py-0.5 pl-2.5 pr-1 text-xs font-semibold tabular-nums text-indigo-700"
                  >
                    {s}
                    <button
                      type="button"
                      onClick={() => setSlots(slots.filter((x) => x !== s))}
                      aria-label={`Hapus slot ${s}`}
                      className="rounded-full p-0.5 text-indigo-400 transition hover:bg-indigo-50 hover:text-indigo-700"
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </span>
                ))}
              </div>
              <div className="mt-2.5 flex items-center gap-2">
                <input
                  type="time"
                  value={newSlot}
                  onChange={(e) => setNewSlot(e.target.value)}
                  aria-label="Jam slot baru"
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[13px] tabular-nums text-slate-800 outline-none focus:border-indigo-400 focus:ring-2 focus:ring-indigo-100"
                />
                <button
                  type="button"
                  onClick={addSlot}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-slate-100"
                >
                  <Plus className="h-3.5 w-3.5" />
                  Tambah slot
                </button>
              </div>
            </div>
          )}
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-slate-200 bg-slate-50 px-5 py-3.5">
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl px-4 py-2 text-[13px] font-semibold text-slate-600 transition hover:bg-slate-200/60"
          >
            Batal
          </button>
          <button
            type="button"
            onClick={() => saveMutation.mutate()}
            disabled={!canSave}
            className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-[13px] font-semibold text-white shadow-sm shadow-indigo-600/25 transition hover:bg-indigo-700 disabled:opacity-50"
          >
            {saveMutation.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
            {isEdit ? 'Simpan Perubahan' : 'Tambah & Scan'}
          </button>
        </div>
      </div>
    </div>
  )
}
