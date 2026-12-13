import {
  Activity,
  FolderCheck,
  Loader2,
  Pause,
  Play,
  Radio,
  Zap,
} from 'lucide-react'
import type { SchedulerStatusResponse, WatchFolderListResponse } from '../../api/types'
import type { RealtimeState } from '../../api/useRealtimeEvents'

interface LiveSchedulerBarProps {
  scheduler: SchedulerStatusResponse | undefined
  watchFolders: WatchFolderListResponse | undefined
  realtimeState: RealtimeState
  isToggling: boolean
  isRunningNow: boolean
  onToggleScheduler: () => void
  onRunNow: () => void
}

export function LiveSchedulerBar({
  scheduler,
  watchFolders,
  realtimeState,
  isToggling,
  isRunningNow,
  onToggleScheduler,
  onRunNow,
}: LiveSchedulerBarProps) {
  const loopRunning = scheduler?.loop_running ?? false
  const isPosting = scheduler?.is_posting ?? false
  const watchedCount = watchFolders?.watched_count ?? 0
  const pendingStability = watchFolders?.pending_stability_count ?? 0

  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white px-4 py-3 shadow-xs">
        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={onToggleScheduler}
            disabled={isToggling}
            className={`inline-flex items-center gap-2 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
              loopRunning
                ? 'bg-emerald-600 text-white hover:bg-emerald-700'
                : 'bg-slate-900 text-white hover:bg-slate-800'
            } disabled:opacity-50`}
          >
            {isToggling ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : loopRunning ? (
              <Pause className="h-3.5 w-3.5" />
            ) : (
              <Play className="h-3.5 w-3.5" />
            )}
            {loopRunning ? 'Scheduler Aktif' : 'Scheduler Dijeda'}
          </button>

          <button
            type="button"
            onClick={onRunNow}
            disabled={isRunningNow || isPosting}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
          >
            {isRunningNow || isPosting ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-indigo-600" />
            ) : (
              <Zap className="h-3.5 w-3.5 text-amber-500" />
            )}
            Jalankan Jatuh Tempo
          </button>

          <div className="hidden h-5 w-px bg-slate-200 sm:block" />

          <div className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs text-slate-600">
            <FolderCheck className="h-3.5 w-3.5 text-indigo-600" />
            <span className="font-medium tabular-nums">{watchedCount}</span>
            <span>folder dipantau</span>
            {pendingStability > 0 && (
              <span className="ml-1 rounded-full bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                {pendingStability} menunggu render stabil
              </span>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3 text-xs text-slate-500">
          {scheduler?.stats && (
            <div className="hidden items-center gap-3 md:flex">
              <span className="inline-flex items-center gap-1">
                <span className="h-2 w-2 rounded-full bg-sky-500" />
                <strong className="tabular-nums text-slate-800">{scheduler.stats.scheduled}</strong>
                menunggu
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="h-2 w-2 rounded-full bg-emerald-500" />
                <strong className="tabular-nums text-slate-800">{scheduler.stats.posted}</strong>
                posted
              </span>
              {scheduler.stats.failed > 0 && (
                <span className="inline-flex items-center gap-1">
                  <span className="h-2 w-2 rounded-full bg-rose-500" />
                  <strong className="tabular-nums text-rose-700">{scheduler.stats.failed}</strong>
                  gagal
                </span>
              )}
            </div>
          )}

          <span
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold ${
              realtimeState === 'connected'
                ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                : 'border-amber-200 bg-amber-50 text-amber-700'
            }`}
          >
            <Radio
              className={`h-3 w-3 ${realtimeState === 'connected' ? 'animate-pulse' : ''}`}
            />
            {realtimeState === 'connected' ? 'Live SSE' : 'Menghubungkan...'}
          </span>
        </div>
      </div>

      {isPosting && (
        <div className="flex items-center justify-between gap-3 rounded-2xl border border-violet-300 bg-violet-50 px-4 py-2.5 text-violet-950 shadow-xs">
          <div className="flex items-center gap-2.5 min-w-0">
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
