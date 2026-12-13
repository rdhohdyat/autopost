import type { ReactNode } from 'react'
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Loader2,
  Pause,
  Play,
  Zap,
} from 'lucide-react'
import type { SchedulerStatusResponse } from '../../api/types'

interface LiveSchedulerBarProps {
  scheduler: SchedulerStatusResponse | undefined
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
  alert = false,
}: {
  icon: ReactNode
  label: string
  value: number | string
  hint?: ReactNode
  alert?: boolean
}) {

  return (
    <div className="flex items-center gap-3 rounded-2xl border border-slate-200 bg-white px-3 py-3 shadow-xs sm:px-4">
      <div className={`hidden h-10 w-10 shrink-0 items-center justify-center rounded-xl sm:flex bg-slate-100 text-slate-500`}>
        {icon}
      </div>
      <div className="min-w-0">
        <p className="text-xs font-medium text-slate-500">{label}</p>
        <p
          className={`text-xl font-bold leading-tight tabular-nums ${alert ? 'text-rose-600' : 'text-slate-900'}`}
        >
          {value}
        </p>
        {hint && <p className="truncate text-[11px] text-slate-500">{hint}</p>}
      </div>
    </div>
  )
}

export function LiveSchedulerBar({
  scheduler,
  isToggling,
  isRunningNow,
  onToggleScheduler,
  onRunNow,
}: LiveSchedulerBarProps) {
  const loopRunning = scheduler?.loop_running ?? false
  const isPosting = scheduler?.is_posting ?? false
  const stats = scheduler?.stats
  const fmt = (n: number | undefined) => (typeof n === 'number' ? n : '–')

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-3 gap-3 xl:grid-cols-[minmax(320px,1.4fr)_repeat(3,minmax(0,1fr))]">
        {/* Scheduler control */}
        <div
          className={`flex flex-col justify-between gap-3 rounded-2xl border px-4 py-3 shadow-xs col-span-3 xl:col-span-1 ${
            'border-slate-200 bg-white'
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
                'bg-slate-900 hover:bg-slate-800'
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
                <Loader2 className="h-4 w-4 animate-spin text-slate-500" />
              ) : (
                <Zap className="h-4 w-4 text-slate-500" />
              )}
              Posting Sekarang
            </button>
          </div>
        </div>

        <StatTile
          icon={<Clock className="h-5 w-5" />}
          label="Menunggu tayang"
          value={fmt(stats?.scheduled)}
        />
        <StatTile
          icon={<CheckCircle2 className="h-5 w-5" />}
          label="Berhasil diposting"
          value={fmt(stats?.posted)}
        />
        <StatTile
          icon={<AlertTriangle className="h-5 w-5" />}
          label="Gagal"
          value={fmt(stats?.failed)}
          alert={(stats?.failed ?? 0) > 0}
          hint={stats?.retry_wait ? `${stats.retry_wait} menunggu retry` : undefined}
        />
      </div>

      {isPosting && (
        <div className="flex items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white px-4 py-2.5 text-slate-900 shadow-xs">
          <div className="flex min-w-0 items-center gap-2.5">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-900 text-white">
              <Loader2 className="h-4 w-4 animate-spin" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <span className="text-xs font-bold uppercase tracking-wide text-slate-500">
                  Sedang Mempublikasikan
                </span>
                {scheduler?.current_file && (
                  <span className="truncate rounded bg-slate-100 px-2 py-0.5 text-xs font-semibold text-slate-800">
                    {scheduler.current_file}
                  </span>
                )}
              </div>
              <p className="truncate text-xs text-slate-600">
                {scheduler?.current_stage || 'Memproses antrean publikasi...'}
              </p>
            </div>
          </div>
          <Activity className="h-4 w-4 shrink-0 animate-pulse text-slate-400" />
        </div>
      )}
    </div>
  )
}
