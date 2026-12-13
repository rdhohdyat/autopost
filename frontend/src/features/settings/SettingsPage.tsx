import { useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  CheckCircle2,
  Eye,
  EyeOff,
  FileText,
  KeyRound,
  Loader2,
  RefreshCw,
  Save,
  Search,
  ShieldCheck,
  Stethoscope,
  Trash2,
  XCircle,
} from 'lucide-react'
import { toast } from 'sonner'
import { api } from '../../api/client'
import type { SettingsResponse, SettingsUpdatePayload } from '../../api/types'

const inputClass =
  'w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-800 outline-none transition placeholder:text-slate-400 focus:border-indigo-400 focus:ring-2 focus:ring-indigo-100'

function Panel({
  icon,
  title,
  subtitle,
  actions,
  children,
  className = '',
}: {
  icon: ReactNode
  title: string
  subtitle?: string
  actions?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <section
      className={`flex flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs ${className}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-3.5">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
            {icon}
          </div>
          <div>
            <h2 className="text-[15px] font-semibold text-slate-900">{title}</h2>
            {subtitle && <p className="text-xs text-slate-500">{subtitle}</p>}
          </div>
        </div>
        {actions}
      </div>
      {children}
    </section>
  )
}

/* ------------------------------------------------------------------ */
/* Instagram configuration form                                        */
/* ------------------------------------------------------------------ */

function SettingsForm({ settings }: { settings: SettingsResponse }) {
  const queryClient = useQueryClient()
  const [token, setToken] = useState('')
  const [showToken, setShowToken] = useState(false)
  const [username, setUsername] = useState(settings.ig_username)
  const [labelAi, setLabelAi] = useState(settings.label_ai)
  const [cloudflaredPath, setCloudflaredPath] = useState(settings.cloudflared_path)
  const [intervalMenit, setIntervalMenit] = useState(String(settings.interval_menit))
  const [maxRetries, setMaxRetries] = useState(String(settings.max_retries))

  const intervalNum = Number(intervalMenit)
  const retriesNum = Number(maxRetries)
  const intervalValid = Number.isInteger(intervalNum) && intervalNum >= 1 && intervalNum <= 1440
  const retriesValid = Number.isInteger(retriesNum) && retriesNum >= 0 && retriesNum <= 10

  const dirty =
    token.trim() !== '' ||
    username.trim() !== settings.ig_username ||
    labelAi !== settings.label_ai ||
    cloudflaredPath.trim() !== settings.cloudflared_path ||
    intervalNum !== settings.interval_menit ||
    retriesNum !== settings.max_retries

  const saveMutation = useMutation({
    mutationFn: () => {
      const payload: SettingsUpdatePayload = {
        ig_username: username.trim(),
        label_ai: labelAi,
        cloudflared_path: cloudflaredPath.trim(),
        interval_menit: intervalNum,
        max_retries: retriesNum,
      }
      if (token.trim()) payload.ig_access_token = token.trim()
      return api.updateSettings(payload)
    },
    onSuccess: (saved) => {
      queryClient.setQueryData(['settings'], saved)
      void queryClient.invalidateQueries({ queryKey: ['system-check'] })
      void queryClient.invalidateQueries({ queryKey: ['scheduler'] })
      setToken('')
      setShowToken(false)
      toast.success('Pengaturan disimpan ke config.env')
    },
    onError: (err: Error) => toast.error(`Gagal menyimpan: ${err.message}`),
  })

  return (
    <form
      className="flex flex-1 flex-col"
      onSubmit={(e) => {
        e.preventDefault()
        if (dirty && intervalValid && retriesValid) saveMutation.mutate()
      }}
    >
      <div className="flex-1 space-y-4 px-5 py-5">
        <div>
          <label htmlFor="set-token" className="mb-1.5 flex items-center justify-between text-xs font-semibold text-slate-700">
            Access Token Instagram
            {settings.token_configured ? (
              <span className="inline-flex items-center gap-1 font-medium text-emerald-700">
                <ShieldCheck className="h-3.5 w-3.5" />
                Tersimpan
              </span>
            ) : (
              <span className="font-medium text-rose-600">Belum diisi</span>
            )}
          </label>
          <div className="relative">
            <input
              id="set-token"
              type={showToken ? 'text' : 'password'}
              value={token}
              onChange={(e) => setToken(e.target.value)}
              autoComplete="off"
              placeholder={
                settings.ig_access_token_masked
                  ? `${settings.ig_access_token_masked} — kosongkan jika tidak diganti`
                  : 'Tempel token baru di sini'
              }
              className={`${inputClass} pr-10 font-mono text-[13px]`}
            />
            <button
              type="button"
              onClick={() => setShowToken((v) => !v)}
              aria-label={showToken ? 'Sembunyikan token' : 'Tampilkan token'}
              className="absolute right-2 top-1/2 -translate-y-1/2 rounded-lg p-1 text-slate-400 transition hover:text-slate-700"
            >
              {showToken ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
            </button>
          </div>
          <p className="mt-1 text-[11px] text-slate-500">
            Token disimpan tersensor; isi kolom ini hanya bila ingin mengganti token.
          </p>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="set-username" className="mb-1.5 block text-xs font-semibold text-slate-700">
              Username akun target
            </label>
            <div className="relative">
              <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-sm text-slate-400">
                @
              </span>
              <input
                id="set-username"
                value={username}
                onChange={(e) => setUsername(e.target.value.replace(/^@/, ''))}
                placeholder="username_ig"
                className={`${inputClass} pl-7`}
              />
            </div>
          </div>
          <div>
            <label htmlFor="set-cf" className="mb-1.5 block text-xs font-semibold text-slate-700">
              Lokasi cloudflared
            </label>
            <input
              id="set-cf"
              value={cloudflaredPath}
              onChange={(e) => setCloudflaredPath(e.target.value)}
              placeholder="cloudflared"
              className={`${inputClass} font-mono text-[13px]`}
            />
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="set-interval" className="mb-1.5 block text-xs font-semibold text-slate-700">
              Interval cek jadwal (menit)
            </label>
            <input
              id="set-interval"
              type="number"
              min={1}
              max={1440}
              value={intervalMenit}
              onChange={(e) => setIntervalMenit(e.target.value)}
              aria-invalid={!intervalValid}
              className={`${inputClass} tabular-nums ${intervalValid ? '' : 'border-rose-300 focus:border-rose-400 focus:ring-rose-100'}`}
            />
            {!intervalValid && <p className="mt-1 text-[11px] text-rose-600">Isi angka 1–1440.</p>}
          </div>
          <div>
            <label htmlFor="set-retries" className="mb-1.5 block text-xs font-semibold text-slate-700">
              Maksimal retry jika gagal
            </label>
            <input
              id="set-retries"
              type="number"
              min={0}
              max={10}
              value={maxRetries}
              onChange={(e) => setMaxRetries(e.target.value)}
              aria-invalid={!retriesValid}
              className={`${inputClass} tabular-nums ${retriesValid ? '' : 'border-rose-300 focus:border-rose-400 focus:ring-rose-100'}`}
            />
            <p className={`mt-1 text-[11px] ${retriesValid ? 'text-slate-500' : 'text-rose-600'}`}>
              {retriesValid ? 'Berlaku untuk jadwal baru. Jeda retry: 2, 10, 30 menit.' : 'Isi angka 0–10.'}
            </p>
          </div>
        </div>

        <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-slate-200 px-3.5 py-3 transition hover:bg-slate-50">
          <input
            type="checkbox"
            checked={labelAi}
            onChange={(e) => setLabelAi(e.target.checked)}
            className="mt-0.5 h-4 w-4 rounded border-slate-300 accent-indigo-600"
          />
          <span>
            <span className="block text-[13px] font-semibold text-slate-800">Pasang label "AI info"</span>
            <span className="block text-xs text-slate-500">
              Default untuk semua posting yang memakai suara/visual AI.
            </span>
          </span>
        </label>
      </div>

      <div className="flex items-center justify-between gap-3 border-t border-slate-200 bg-slate-50 px-5 py-3">
        <p className="text-xs text-slate-500">{dirty ? 'Ada perubahan yang belum disimpan.' : 'Semua perubahan tersimpan.'}</p>
        <button
          type="submit"
          disabled={!dirty || !intervalValid || !retriesValid || saveMutation.isPending}
          className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-[13px] font-semibold text-white shadow-sm shadow-indigo-600/25 transition hover:bg-indigo-700 disabled:opacity-50"
        >
          {saveMutation.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
          Simpan
        </button>
      </div>
    </form>
  )
}

/* ------------------------------------------------------------------ */
/* System diagnostics                                                  */
/* ------------------------------------------------------------------ */

function CheckRow({ ok, title, detail }: { ok: boolean; title: string; detail: ReactNode }) {
  return (
    <li className="flex items-start gap-3 px-5 py-3">
      {ok ? (
        <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-500" />
      ) : (
        <XCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-500" />
      )}
      <div className="min-w-0">
        <p className="text-[13px] font-semibold text-slate-900">{title}</p>
        <div className="break-words text-xs text-slate-500">{detail}</div>
      </div>
    </li>
  )
}

function DiagnosticsPanel() {
  const checkQuery = useQuery({
    queryKey: ['system-check'],
    queryFn: () => api.getSystemCheck(),
    staleTime: 60_000,
  })
  const foldersQuery = useQuery({
    queryKey: ['watch-folders'],
    queryFn: () => api.getWatchFolders(),
  })

  const c = checkQuery.data
  const activeFolders = (foldersQuery.data?.items ?? []).filter((f) => f.is_active)
  const brokenFolders = activeFolders.filter((f) => !f.folder_exists)
  const foldersOk = activeFolders.length > 0 && brokenFolders.length === 0

  return (
    <Panel
      icon={<Stethoscope className="h-4.5 w-4.5" />}
      title="Diagnostik Sistem"
      subtitle="Cek koneksi Instagram, folder dan cloudflared"
      actions={
        <button
          type="button"
          onClick={() => void checkQuery.refetch()}
          disabled={checkQuery.isFetching}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-[13px] font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
        >
          <RefreshCw className={`h-4 w-4 ${checkQuery.isFetching ? 'animate-spin' : ''}`} />
          Cek Ulang
        </button>
      }
    >
      {checkQuery.isLoading ? (
        <div className="flex items-center justify-center gap-2 py-12 text-sm text-slate-400">
          <Loader2 className="h-5 w-5 animate-spin" />
          Menghubungi Instagram...
        </div>
      ) : checkQuery.isError || !c ? (
        <div className="px-5 py-4 text-sm text-rose-700">
          Diagnostik gagal dijalankan: {(checkQuery.error as Error | null)?.message ?? 'tidak diketahui'}
        </div>
      ) : (
        <>
          <div
            className={`mx-5 mt-4 rounded-xl px-4 py-2.5 text-[13px] font-semibold ${
              c.ok && foldersOk ? 'bg-emerald-50 text-emerald-800' : 'bg-amber-50 text-amber-800'
            }`}
          >
            {c.ok && foldersOk
              ? 'Semua komponen siap untuk posting otomatis.'
              : 'Ada komponen yang perlu diperbaiki sebelum posting otomatis.'}
          </div>
          <ul className="divide-y divide-slate-100 py-1">
            <CheckRow
              ok={c.token_configured && !c.error}
              title="Token Instagram"
              detail={
                !c.token_configured
                  ? 'Token belum diisi di pengaturan.'
                  : c.error
                    ? <span className="text-rose-600">{c.error}</span>
                    : `Valid — ${c.accounts.length} akun terhubung`
              }
            />
            <CheckRow
              ok={c.target_account !== null}
              title="Akun target"
              detail={
                c.target_account
                  ? <>Terhubung ke <strong className="text-slate-700">@{c.target_account.username}</strong></>
                  : 'Akun target tidak ditemukan di token ini.'
              }
            />
            <CheckRow
              ok={foldersOk}
              title="Folder pantauan"
              detail={
                activeFolders.length === 0
                  ? 'Belum ada folder pantauan aktif.'
                  : brokenFolders.length > 0
                    ? <span className="text-rose-600">Tidak ditemukan: {brokenFolders.map((f) => f.name).join(', ')}</span>
                    : `${activeFolders.length} folder aktif dan dapat diakses`
              }
            />
            <CheckRow
              ok={c.cloudflared_found}
              title="cloudflared"
              detail={
                c.cloudflared_found
                  ? <span className="font-mono">{c.cloudflared_path}</span>
                  : 'Tidak ditemukan. Isi lokasi cloudflared.exe di pengaturan.'
              }
            />
          </ul>
        </>
      )}
    </Panel>
  )
}

/* ------------------------------------------------------------------ */
/* Live log viewer                                                     */
/* ------------------------------------------------------------------ */

function logLineClass(line: string): string {
  const l = line.toLowerCase()
  if (/(gagal|error|exception|traceback|failed)/.test(l)) return 'text-rose-300'
  if (/(retry|warning|peringatan|menunggu)/.test(l)) return 'text-amber-200'
  if (/(berhasil|sukses|posted|selesai)/.test(l)) return 'text-emerald-300'
  return 'text-slate-300'
}

function LogViewerPanel() {
  const queryClient = useQueryClient()
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [autoRefresh, setAutoRefresh] = useState(true)
  const scrollRef = useRef<HTMLDivElement | null>(null)
  const stickToBottom = useRef(true)

  // Debounce the search box so typing does not hammer the API.
  useEffect(() => {
    const t = setTimeout(() => setSearch(searchInput), 300)
    return () => clearTimeout(t)
  }, [searchInput])

  const logsQuery = useQuery({
    queryKey: ['logs', search],
    queryFn: () => api.getLogs({ limit: 500, search }),
    refetchInterval: autoRefresh ? 3000 : false,
    placeholderData: (prev) => prev,
  })

  const lines = useMemo(() => logsQuery.data?.lines ?? [], [logsQuery.data])

  useEffect(() => {
    const el = scrollRef.current
    if (el && stickToBottom.current) el.scrollTop = el.scrollHeight
  }, [lines])

  const clearMutation = useMutation({
    mutationFn: () => api.clearLogs(),
    onSuccess: (res) => {
      toast.success(res.message)
      void queryClient.invalidateQueries({ queryKey: ['logs'] })
    },
    onError: (err: Error) => toast.error(err.message),
  })

  const handleClear = () => {
    if (window.confirm('Bersihkan seluruh isi autopost.log? Log yang dihapus tidak bisa dikembalikan.')) {
      clearMutation.mutate()
    }
  }

  const needle = search.trim().toLowerCase()

  return (
    <Panel
      icon={<FileText className="h-4.5 w-4.5" />}
      title="Log Aktivitas"
      subtitle={
        logsQuery.data
          ? needle
            ? `${logsQuery.data.matched_lines} dari ${logsQuery.data.total_lines} baris cocok`
            : `${logsQuery.data.total_lines} baris di autopost.log`
          : 'autopost.log'
      }
      className="min-h-[420px] lg:min-h-0 lg:flex-1"
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
            <input
              type="search"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Cari di log..."
              aria-label="Cari di log"
              className="w-44 rounded-xl border border-slate-200 bg-slate-50 py-1.5 pl-8 pr-3 text-[13px] text-slate-800 outline-none transition focus:border-indigo-400 focus:bg-white focus:ring-2 focus:ring-indigo-100"
            />
          </div>
          <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-[13px] font-semibold text-slate-700">
            <input
              type="checkbox"
              checked={autoRefresh}
              onChange={(e) => setAutoRefresh(e.target.checked)}
              className="h-3.5 w-3.5 accent-indigo-600"
            />
            Auto-refresh
          </label>
          <button
            type="button"
            onClick={handleClear}
            disabled={clearMutation.isPending}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-[13px] font-semibold text-slate-600 transition hover:border-rose-200 hover:bg-rose-50 hover:text-rose-600 disabled:opacity-50"
          >
            {clearMutation.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Trash2 className="h-4 w-4" />}
            Bersihkan
          </button>
        </div>
      }
    >
      <div
        ref={scrollRef}
        onScroll={(e) => {
          const el = e.currentTarget
          stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40
        }}
        className="relative min-h-[320px] flex-1 overflow-auto bg-slate-950 px-4 py-3 font-mono text-[12px] leading-relaxed"
      >
        {logsQuery.isLoading ? (
          <p className="text-slate-500">Memuat log...</p>
        ) : lines.length === 0 ? (
          <p className="text-slate-500">{needle ? 'Tidak ada baris yang cocok.' : 'Log masih kosong.'}</p>
        ) : (
          lines.map((line, i) => (
            <div key={i} className={`whitespace-pre-wrap break-all ${logLineClass(line)}`}>
              {line}
            </div>
          ))
        )}
      </div>
    </Panel>
  )
}

/* ------------------------------------------------------------------ */

export function SettingsPage() {
  const settingsQuery = useQuery({
    queryKey: ['settings'],
    queryFn: () => api.getSettings(),
  })

  return (
    <div className="flex flex-col gap-4 lg:min-h-0 lg:flex-1">
      <div>
        <h1 className="text-xl font-bold tracking-tight text-slate-900">Pengaturan & Log</h1>
        <p className="mt-0.5 text-sm text-slate-500">
          Atur integrasi Instagram, cek kesehatan sistem, dan pantau log aktivitas.
        </p>
      </div>

      <div className="grid gap-4 lg:min-h-0 lg:flex-1 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)]">
        <div className="flex flex-col gap-4 lg:min-h-0 lg:overflow-y-auto">
          <Panel
            icon={<KeyRound className="h-4.5 w-4.5" />}
            title="Integrasi Instagram"
            subtitle="Disimpan ke config.env, berlaku tanpa restart"
          >
            {settingsQuery.isLoading ? (
              <div className="flex items-center justify-center gap-2 py-12 text-sm text-slate-400">
                <Loader2 className="h-5 w-5 animate-spin" />
                Memuat pengaturan...
              </div>
            ) : settingsQuery.isError || !settingsQuery.data ? (
              <div className="px-5 py-4 text-sm text-rose-700">
                Gagal memuat pengaturan: {(settingsQuery.error as Error | null)?.message}
              </div>
            ) : (
              <SettingsForm
                key={settingsQuery.dataUpdatedAt}
                settings={settingsQuery.data}
              />
            )}
          </Panel>
          <DiagnosticsPanel />
        </div>

        <div className="flex flex-col lg:min-h-0">
          <LogViewerPanel />
        </div>
      </div>
    </div>
  )
}
