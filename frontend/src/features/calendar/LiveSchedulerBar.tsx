import type { ReactNode } from 'react'
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  FolderCheck,
  Loader2,
  Pause,
  Play,
  Zap,
} from 'lucide-react'
import type { SchedulerStatusResponse, WatchFolderListResponse } from '../../api/types'

interface LiveSchedulerBarProps {
  scheduler: SchedulerStatusResponse | undefined
  watchFolders: WatchFolderListResponse | undefined
  isToggling: boolean
  isRunningNow: boolean
  onToggleScheduler: () => void
  onRunNow: () => void
}

function StatTile({
  icon,
  label,
  value,
  hint,
  tone,
}: {
  icon: ReactNode
  label: string
  value: number | string
  hint?: ReactNode
  tone: 'sky' | 'emerald' | 'rose' | 'indigo'
}) {
  const toneClass = {
    sky: 'bg-sky-50 text-sky-600',
    emerald: 'bg-emerald-50 text-emerald-600',
    rose: 'bg-rose-50 text-rose-600',
    indigo: 'bg-indigo-50 text-indigo-600',
  }[tone]

  return (
    <div className="flex items-center gap-3 rounded-2xl border border-slate-200 bg-white px-3 py-3 shadow-xs sm:px-4">
      <div className={`hidden h-10 w-10 shrink-0 items-center justify-center rounded-xl sm:flex ${toneClass}`}>
        {icon}
      </div>
      <div className="min-w-0">
        <p className="text-xs font-medium text-slate-500">{label}</p>
        <p className="text-xl font-bold leading-tight tabular-nums text-slate-900">{value}</p>
        {hint && <p className="truncate text-[11px] text-slate-500">{hint}</p>}
      </div>
    </div>
  )
}

export function LiveSchedulerBar({
  scheduler,
  watchFolders,
  isToggling,
  isRunningNow,
  onToggleScheduler,
  onRunNow,
}: LiveSchedulerBarProps) {
  const loopRunning = scheduler?.loop_running ?? false
  const isPosting = scheduler?.is_posting ?? false
  const watchedCount = watchFolders?.watched_count ?? 0
  const pendingStability = watchFolders?.pending_stability_count ?? 0
  const stats = scheduler?.stats
  const fmt = (n: number | undefined) => (typeof n === 'number' ? n : '–')

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-3 xl:grid-cols-[minmax(320px,1.4fr)_repeat(4,minmax(0,1fr))]">
        {/* Scheduler control */}
        <div
          className={`flex flex-col justify-between gap-3 rounded-2xl border px-4 py-3 shadow-xs col-span-2 xl:col-span-1 ${
            loopRunning ? 'border-emerald-200 bg-emerald-50/60' : 'border-slate-200 bg-white'
          }`}
        >
          <div className="flex items-center gap-2">
            <span
              className={`h-2.5 w-2.5 rounded-full ${loopRunning ? 'bg-emerald-500' : 'bg-slate-300'}`}
            />
            <p className="text-sm font-semibold text-slate-900">
              {loopRunning ? 'Scheduler berjalan' : 'Scheduler dijeda'}
            </p>
            {scheduler?.interval_menit ? (
              <span className="text-xs text-slate-500">· cek tiap {scheduler.interval_menit} menit</span>
            ) : null}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={onToggleScheduler}
              disabled={isToggling}
              className={`inline-flex items-center gap-2 rounded-xl px-3.5 py-2 text-[13px] font-semibold text-white shadow-xs transition disabled:opacity-50 ${
                loopRunning ? 'bg-slate-900 hover:bg-slate-800' : 'bg-emerald-600 hover:bg-emerald-700'
              }`}
            >
              {isToggling ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : loopRunning ? (
                <Pause className="h-4 w-4" />
              ) : (
                <Play className="h-4 w-4" />
              )}
              {loopRunning ? 'Jeda Scheduler' : 'Mulai Scheduler'}
            </button>

            <button
              type="button"
              onClick={onRunNow}
              title="Posting semua jadwal yang sudah jatuh tempo sekarang"
              disabled={isRunningNow || isPosting}
              className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-[13px] font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
            >
              {isRunningNow || isPosting ? (
                <Loader2 className="h-4 w-4 animate-spin text-indigo-600" />
              ) : (
                <Zap className="h-4 w-4 text-amber-500" />
              )}
              Posting Sekarang
            </button>
          </div>
        </div>

        <StatTile
          tone="sky"
          icon={<Clock className="h-5 w-5" />}
          label="Menunggu tayang"
          value={fmt(stats?.scheduled)}
        />
        <StatTile
          tone="emerald"
          icon={<CheckCircle2 className="h-5 w-5" />}
          label="Berhasil diposting"
          value={fmt(stats?.posted)}
        />
        <StatTile
          tone="rose"
          icon={<AlertTriangle className="h-5 w-5" />}
          label="Gagal"
          value={fmt(stats?.failed)}
          hint={stats?.retry_wait ? `${stats.retry_wait} menunggu retry` : undefined}
        />
        <StatTile
          tone="indigo"
          icon={<FolderCheck className="h-5 w-5" />}
          label="Folder dipantau"
          value={watchedCount}
          hint={
            pendingStability > 0 ? (
              <span className="font-semibold text-amber-700">
                {pendingStability} menunggu render stabil
              </span>
            ) : undefined
          }
        />
      </div>

      {isPosting && (
        <div className="flex items-center justify-between gap-3 rounded-2xl border border-violet-300 bg-violet-50 px-4 py-2.5 text-violet-950 shadow-xs">
          <div className="flex min-w-0 items-center gap-2.5">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-violet-600 text-white">
              <Loader2 className="h-4 w-4 animate-spin" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <span className="text-xs font-bold uppercase tracking-wide text-violet-700">
                  Sedang Mempublikasikan
                </span>
                {scheduler?.current_file && (
                  <span className="truncate rounded bg-violet-100 px-2 py-0.5 text-xs font-semibold text-violet-900">
                    {scheduler.current_file}
                  </span>
                )}
              </div>
              <p className="truncate text-xs text-violet-800">
                {scheduler?.current_stage || 'Memproses antrean publikasi...'}
              </p>
            </div>
          </div>
          <Activity className="h-4 w-4 shrink-0 animate-pulse text-violet-600" />
        </div>
      )}
    </div>
  )
}
