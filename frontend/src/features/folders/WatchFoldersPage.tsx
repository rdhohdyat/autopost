import { useState } from 'react'
import type { ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  FolderPlus,
  FolderSearch,
  FolderTree,
  Image as ImageIcon,
  Inbox,
  Loader2,
  Pencil,
  Radar,
  Sparkles,
  Trash2,
  Video,
} from 'lucide-react'
import { toast } from 'sonner'
import { api } from '../../api/client'
import type { WatchFolderItem } from '../../api/types'
import { formatDisplayDateTime } from '../../utils/format'
import { WatchFolderFormModal } from './WatchFolderFormModal'

function Switch({
  checked,
  disabled,
  onChange,
  label,
}: {
  checked: boolean
  disabled?: boolean
  onChange: (next: boolean) => void
  label: string
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition disabled:opacity-50 ${
        checked ? 'bg-slate-800' : 'bg-slate-300'
      }`}
    >
      <span
        className={`inline-block h-5 w-5 rounded-full bg-white shadow transition ${
          checked ? 'translate-x-5.5' : 'translate-x-0.5'
        }`}
      />
    </button>
  )
}

function PathRow({
  icon,
  path,
  exists,
  emptyLabel,
}: {
  icon: ReactNode
  path: string | null
  exists: boolean
  emptyLabel: string
}) {
  return (
    <div className="flex min-w-0 items-center gap-2 text-xs">
      <span className="shrink-0 text-slate-400">{icon}</span>
      {path ? (
        <>
          <span className="truncate font-mono text-[12px] text-slate-700" title={path}>
            {path}
          </span>
          {exists ? (
            <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-600">
              <CheckCircle2 className="h-3 w-3" />
              Valid
            </span>
          ) : (
            <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-rose-50 px-2 py-0.5 text-[11px] font-semibold text-rose-700">
              <AlertTriangle className="h-3 w-3" />
              Tidak ditemukan
            </span>
          )}
        </>
      ) : (
        <span className="text-slate-400">{emptyLabel}</span>
      )}
    </div>
  )
}

function FolderCard({
  folder,
  onEdit,
  onChanged,
}: {
  folder: WatchFolderItem
  onEdit: () => void
  onChanged: () => void
}) {
  const toggleMutation = useMutation({
    mutationFn: (next: boolean) => api.updateWatchFolder(folder.id, { is_active: next }),
    onSuccess: (saved) => {
      toast.success(saved.is_active ? `"${saved.name}" diaktifkan` : `"${saved.name}" dinonaktifkan`)
      onChanged()
    },
    onError: (err: Error) => toast.error(err.message),
  })

  const scanMutation = useMutation({
    mutationFn: () => api.scanWatchFolder(folder.id),
    onSuccess: (res) => {
      if (!res.directory_exists) {
        toast.error('Folder tidak ditemukan, scan dibatalkan')
      } else if (res.ingested > 0) {
        toast.success(`Scan selesai: +${res.ingested} video baru`, {
          description: `${res.scanned} file diperiksa, ${res.duplicates} duplikat dilewati`,
        })
      } else {
        toast.info('Scan selesai: tidak ada video baru', {
          description: `${res.scanned} file diperiksa${res.duplicates ? `, ${res.duplicates} duplikat` : ''}`,
        })
      }
      onChanged()
    },
    onError: (err: Error) => toast.error(err.message),
  })

  const deleteMutation = useMutation({
    mutationFn: () => api.deleteWatchFolder(folder.id),
    onSuccess: (res) => {
      toast.success(res.message)
      onChanged()
    },
    onError: (err: Error) => toast.error(err.message),
  })

  const handleDelete = () => {
    const ok = window.confirm(
      `Hapus folder pantauan "${folder.name}"?\n\nFile video di komputer TIDAK ikut terhapus, hanya berhenti dipantau.`,
    )
    if (ok) deleteMutation.mutate()
  }

  const isAuto = folder.schedule_mode === 'auto_slot'

  return (
    <div
      className={`rounded-2xl border bg-white p-4 shadow-xs transition sm:p-5 ${
        folder.is_active ? 'border-slate-200' : 'border-dashed border-slate-300 bg-slate-50/60'
      }`}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3">
          <div
            className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${
              folder.is_active ? 'bg-slate-100 text-slate-500' : 'bg-slate-200 text-slate-500'
            }`}
          >
            <FolderTree className="h-5 w-5" />
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="truncate text-[15px] font-semibold text-slate-900">{folder.name}</h3>
              <span
                className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                  isAuto ? 'bg-slate-100 text-slate-600' : 'bg-slate-100 text-slate-600'
                }`}
              >
                {isAuto ? <Sparkles className="h-3 w-3" /> : <Inbox className="h-3 w-3" />}
                {isAuto ? 'Auto-Slot' : 'Manual Inbox'}
              </span>
              {folder.recursive && (
                <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                  + subfolder
                </span>
              )}
            </div>
            <p className="mt-0.5 text-xs text-slate-500">
              {folder.is_active ? 'Sedang dipantau' : 'Nonaktif — tidak dipantau'}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <span className="text-xs font-medium text-slate-500">
            {folder.is_active ? 'Aktif' : 'Nonaktif'}
          </span>
          <Switch
            checked={folder.is_active}
            disabled={toggleMutation.isPending}
            onChange={(next) => toggleMutation.mutate(next)}
            label={`Aktifkan folder ${folder.name}`}
          />
        </div>
      </div>

      <div className="mt-4 space-y-1.5 rounded-xl bg-slate-50 px-3 py-2.5">
        <PathRow
          icon={<Video className="h-3.5 w-3.5" />}
          path={folder.folder_path}
          exists={folder.folder_exists}
          emptyLabel="—"
        />
        <PathRow
          icon={<ImageIcon className="h-3.5 w-3.5" />}
          path={folder.thumb_path}
          exists={folder.thumb_exists}
          emptyLabel="Tanpa folder thumbnail"
        />
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1.5 text-xs text-slate-600">
        <span>
          <strong className="tabular-nums text-slate-900">{folder.video_count}</strong> video terdeteksi
        </span>
        <span>
          <strong className="tabular-nums text-slate-900">{folder.queued_count}</strong> di antrean
        </span>
        <span className="inline-flex items-center gap-1">
          <Clock className="h-3.5 w-3.5 text-slate-400" />
          Scan terakhir:{' '}
          <span className="font-medium text-slate-800">
            {folder.last_scan_at ? formatDisplayDateTime(folder.last_scan_at) : 'belum pernah'}
          </span>
        </span>
        {isAuto && folder.auto_slots.length > 0 && (
          <span className="inline-flex flex-wrap items-center gap-1">
            Slot:
            {folder.auto_slots.map((s) => (
              <span
                key={s}
                className="rounded-md bg-slate-100 px-1.5 py-0.5 font-semibold tabular-nums text-slate-600"
              >
                {s}
              </span>
            ))}
          </span>
        )}
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3.5">
        <button
          type="button"
          onClick={() => scanMutation.mutate()}
          disabled={scanMutation.isPending || !folder.is_active}
          title={folder.is_active ? 'Pindai folder sekarang' : 'Aktifkan folder dulu untuk scan'}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[13px] font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
        >
          {scanMutation.isPending ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <FolderSearch className="h-4 w-4" />
          )}
          Scan Sekarang
        </button>
        <button
          type="button"
          onClick={onEdit}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[13px] font-semibold text-slate-700 transition hover:bg-slate-50"
        >
          <Pencil className="h-4 w-4" />
          Edit
        </button>
        <button
          type="button"
          onClick={handleDelete}
          disabled={deleteMutation.isPending}
          className="ml-auto inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-[13px] font-semibold text-slate-500 transition hover:bg-rose-50 hover:text-rose-600 disabled:opacity-50"
        >
          {deleteMutation.isPending ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Trash2 className="h-4 w-4" />
          )}
          Hapus
        </button>
      </div>
    </div>
  )
}

export function WatchFoldersPage() {
  const queryClient = useQueryClient()
  const [formOpen, setFormOpen] = useState(false)
  const [editing, setEditing] = useState<WatchFolderItem | null>(null)

  const foldersQuery = useQuery({
    queryKey: ['watch-folders'],
    queryFn: () => api.getWatchFolders(),
    refetchInterval: 15_000,
  })

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ['watch-folders'] })
    void queryClient.invalidateQueries({ queryKey: ['inbox'] })
    void queryClient.invalidateQueries({ queryKey: ['calendar'] })
  }

  const data = foldersQuery.data
  const items = data?.items ?? []

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-medium tracking-tight text-slate-900">Folder Pantauan</h1>
          <p className="mt-0.5 text-sm text-slate-500">
            Folder sumber video hasil render. Perubahan langsung dipakai watcher tanpa restart server.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            setEditing(null)
            setFormOpen(true)
          }}
          className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-[13px] font-semibold text-white shadow-sm shadow-indigo-600/25 transition hover:bg-indigo-700"
        >
          <FolderPlus className="h-4 w-4" />
          Tambah Folder
        </button>
      </div>

      {data && (
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span
            className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 font-semibold ${
              data.watcher_running
                ? 'border-slate-200 bg-slate-100 text-slate-600'
                : 'border-amber-200 bg-amber-50 text-amber-700'
            }`}
          >
            <Radar className="h-3.5 w-3.5" />
            {data.watcher_running ? 'Watcher berjalan' : 'Watcher berhenti'}
          </span>
          <span className="rounded-full border border-slate-200 bg-white px-3 py-1 text-slate-600">
            <strong className="tabular-nums text-slate-900">{data.watched_count}</strong> folder dipantau
          </span>
          {data.pending_stability_count > 0 && (
            <span className="rounded-full border border-amber-200 bg-amber-50 px-3 py-1 font-semibold text-amber-800">
              {data.pending_stability_count} file menunggu render selesai
            </span>
          )}
        </div>
      )}

      {foldersQuery.isLoading ? (
        <div className="flex items-center justify-center gap-2 rounded-2xl border border-slate-200 bg-white py-16 text-sm text-slate-400">
          <Loader2 className="h-5 w-5 animate-spin" />
          Memuat folder pantauan...
        </div>
      ) : foldersQuery.isError ? (
        <div className="rounded-2xl border border-rose-200 bg-rose-50 px-5 py-4 text-sm text-rose-800">
          Gagal memuat folder: {(foldersQuery.error as Error).message}
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white px-6 py-14 text-center">
          <FolderTree className="mx-auto mb-3 h-9 w-9 text-slate-300" />
          <p className="text-sm font-semibold text-slate-800">Belum ada folder pantauan</p>
          <p className="mt-1 text-sm text-slate-500">
            Tambahkan folder tempat hasil render video disimpan.
          </p>
        </div>
      ) : (
        <div className="grid gap-4 xl:grid-cols-2">
          {items.map((f) => (
            <FolderCard
              key={f.id}
              folder={f}
              onChanged={refresh}
              onEdit={() => {
                setEditing(f)
                setFormOpen(true)
              }}
            />
          ))}
        </div>
      )}

      {formOpen && (
        <WatchFolderFormModal
          key={editing?.id ?? 'new'}
          folder={editing}
          onClose={() => setFormOpen(false)}
          onSaved={() => {
            setFormOpen(false)
            refresh()
          }}
        />
      )}
    </div>
  )
}
