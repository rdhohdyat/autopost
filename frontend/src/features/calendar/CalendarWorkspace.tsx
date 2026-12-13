import { useCallback, useMemo, useRef, useState } from 'react'
import type {
  DatesSetArg,
  EventClickArg,
  EventDropArg,
  EventInput,
} from '@fullcalendar/core'
import idLocale from '@fullcalendar/core/locales/id'
import dayGridPlugin from '@fullcalendar/daygrid'
import interactionPlugin, {
  type DateClickArg,
  type EventReceiveArg,
} from '@fullcalendar/interaction'
import FullCalendar from '@fullcalendar/react'
import timeGridPlugin from '@fullcalendar/timegrid'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  CalendarPlus,
  ChevronLeft,
  ChevronRight,
  Search,
} from 'lucide-react'
import { toast } from 'sonner'
import { api } from '../../api/client'
import type { ScheduleItem } from '../../api/types'
import { isLockedStatus } from '../../utils/status'
import { toBackendWaktu } from '../../utils/format'
import { CalendarEventCard } from './CalendarEventCard'
import { JobDetailDrawer } from './JobDetailDrawer'
import { LiveSchedulerBar } from './LiveSchedulerBar'
import { ScheduleCreateModal } from './ScheduleCreateModal'
import { VideoInboxSidebar } from './VideoInboxSidebar'

type CalendarViewType = 'dayGridMonth' | 'timeGridWeek' | 'timeGridDay'

const VIEW_TABS: { key: CalendarViewType; label: string }[] = [
  { key: 'dayGridMonth', label: 'Bulan' },
  { key: 'timeGridWeek', label: 'Minggu' },
  { key: 'timeGridDay', label: 'Hari' },
]

const STATUS_FILTERS: { key: string; label: string; dotClass: string }[] = [
  { key: 'all', label: 'Semua', dotClass: 'bg-slate-400' },
  { key: 'scheduled', label: 'Menunggu', dotClass: 'bg-sky-500' },
  { key: 'uploading', label: 'Uploading', dotClass: 'bg-violet-500' },
  { key: 'retry_wait', label: 'Retry', dotClass: 'bg-amber-500' },
  { key: 'posted', label: 'Posted', dotClass: 'bg-emerald-500' },
  { key: 'failed', label: 'Gagal', dotClass: 'bg-rose-500' },
]

function getDefaultMonthRange(): { start: string; end: string } {
  const now = new Date()
  const start = new Date(now.getFullYear(), now.getMonth(), 1)
  const end = new Date(now.getFullYear(), now.getMonth() + 1, 0, 23, 59, 59)
  return {
    start: toBackendWaktu(start),
    end: toBackendWaktu(end),
  }
}

export function CalendarWorkspace() {
  const queryClient = useQueryClient()
  const calendarRef = useRef<FullCalendar | null>(null)

  const [viewType, setViewType] = useState<CalendarViewType>('dayGridMonth')
  const [periodTitle, setPeriodTitle] = useState('')
  const [range, setRange] = useState(getDefaultMonthRange)
  const [statusFilter, setStatusFilter] = useState('all')
  const [search, setSearch] = useState('')

  const [selectedJobId, setSelectedJobId] = useState<string | null>(null)
  const [createModalDate, setCreateModalDate] = useState<Date | null>(null)
  const [createModalOpen, setCreateModalOpen] = useState(false)

  const [autoSchedulingId, setAutoSchedulingId] = useState<string | null>(null)
  const [ignoringVideoId, setIgnoringVideoId] = useState<number | null>(null)
  const [isScanningAll, setIsScanningAll] = useState(false)

  const calendarQuery = useQuery({
    queryKey: ['calendar', range.start, range.end, statusFilter, search],
    queryFn: () =>
      api.getCalendar({
        start: range.start,
        end: range.end,
        status: statusFilter,
        search,
      }),
    placeholderData: (prev) => prev,
  })

  const inboxQuery = useQuery({
    queryKey: ['inbox'],
    queryFn: () => api.getVideoInbox(),
    refetchInterval: 30_000,
  })

  const schedulerQuery = useQuery({
    queryKey: ['scheduler'],
    queryFn: () => api.getSchedulerStatus(),
    refetchInterval: 10_000,
  })

  const watchFoldersQuery = useQuery({
    queryKey: ['watch-folders'],
    queryFn: () => api.getWatchFolders(),
    refetchInterval: 30_000,
  })

  const invalidateDashboard = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ['calendar'] })
    void queryClient.invalidateQueries({ queryKey: ['inbox'] })
    void queryClient.invalidateQueries({ queryKey: ['scheduler'] })
    void queryClient.invalidateQueries({ queryKey: ['watch-folders'] })
    void queryClient.invalidateQueries({ queryKey: ['ignored-videos'] })
  }, [queryClient])

  const rescheduleMutation = useMutation({
    mutationFn: ({ id, scheduledAt }: { id: string; scheduledAt: string }) =>
      api.rescheduleJob(id, scheduledAt),
    onSuccess: (updated) => {
      toast.success(`Jadwal diperbarui: ${updated.file}`, {
        description: `Tayang pada ${updated.waktu}`,
      })
      invalidateDashboard()
    },
    onError: (err: Error) => {
      toast.error(`Gagal memindahkan jadwal: ${err.message}`)
      invalidateDashboard()
    },
  })

  const toggleSchedulerMutation = useMutation({
    mutationFn: () =>
      schedulerQuery.data?.loop_running ? api.stopScheduler() : api.startScheduler(),
    onSuccess: (res) => {
      toast.success(res.message)
      void queryClient.invalidateQueries({ queryKey: ['scheduler'] })
    },
    onError: (err: Error) => toast.error(err.message),
  })

  const runNowMutation = useMutation({
    mutationFn: () => api.runSchedulerNow(),
    onSuccess: (res) => {
      toast.info(res.message)
      void queryClient.invalidateQueries({ queryKey: ['scheduler'] })
    },
    onError: (err: Error) => toast.error(err.message),
  })

  const handleAutoSchedule = async (jobId: string) => {
    setAutoSchedulingId(jobId)
    try {
      const updated = await api.autoScheduleJob(jobId)
      toast.success(`Dijadwalkan otomatis: ${updated.file}`, {
        description: `Slot tayang: ${updated.waktu}`,
      })
      invalidateDashboard()
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Gagal auto-schedule')
    } finally {
      setAutoSchedulingId(null)
    }
  }

  const handleIgnoreVideo = async (videoId: number) => {
    setIgnoringVideoId(videoId)
    try {
      const res = await api.ignoreVideo(videoId)
      toast.info(res.message)
      invalidateDashboard()
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Gagal mengabaikan video')
    } finally {
      setIgnoringVideoId(null)
    }
  }

  const handleScanAllFolders = async () => {
    const activeFolders = (watchFoldersQuery.data?.items || []).filter((f) => f.is_active)
    if (activeFolders.length === 0) {
      toast.warning('Belum ada folder pantauan aktif')
      return
    }
    setIsScanningAll(true)
    try {
      let totalIngested = 0
      let totalDup = 0
      for (const f of activeFolders) {
        const res = await api.scanWatchFolder(f.id)
        totalIngested += res.ingested
        totalDup += res.duplicates
      }
      if (totalIngested > 0) {
        toast.success(`Scan selesai: +${totalIngested} video baru ditemukan`)
      } else {
        toast.info(
          `Scan selesai: tidak ada video baru${totalDup > 0 ? ` (${totalDup} duplikat dilewati)` : ''}`,
        )
      }
      invalidateDashboard()
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Gagal memindai folder')
    } finally {
      setIsScanningAll(false)
    }
  }

  const events: EventInput[] = useMemo(() => {
    return (calendarQuery.data?.items || [])
      .filter((item) => Boolean(item.scheduled_at))
      .map((item) => {
        const start = new Date(item.scheduled_at!)
        const end = new Date(start.getTime() + 45 * 60 * 1000)
        return {
          id: item.id,
          title: item.file,
          start,
          end,
          editable: !isLockedStatus(item.status),
          durationEditable: false,
          extendedProps: { job: item },
        }
      })
  }, [calendarQuery.data?.items])

  const handleDatesSet = useCallback((arg: DatesSetArg) => {
    setPeriodTitle(arg.view.title)
    setRange({
      start: arg.startStr,
      end: arg.endStr,
    })
  }, [])

  const switchView = (next: CalendarViewType) => {
    setViewType(next)
    calendarRef.current?.getApi().changeView(next)
  }

  const handleNavigate = (action: 'prev' | 'next' | 'today') => {
    const fcApi = calendarRef.current?.getApi()
    if (!fcApi) return
    if (action === 'prev') fcApi.prev()
    else if (action === 'next') fcApi.next()
    else fcApi.today()
  }

  const handleEventClick = (arg: EventClickArg) => {
    const job = arg.event.extendedProps.job as ScheduleItem | undefined
    if (job) {
      setSelectedJobId(job.id)
    }
  }

  const handleEventDrop = (arg: EventDropArg) => {
    const job = arg.event.extendedProps.job as ScheduleItem | undefined
    if (!job || !arg.event.start) {
      arg.revert()
      return
    }
    if (isLockedStatus(job.status)) {
      arg.revert()
      toast.warning(`Jadwal berstatus "${job.status}" tidak bisa digeser`)
      return
    }

    const dropped = new Date(arg.event.start)
    // In month view, preserve original posting HH:MM instead of snapping to 00:00
    if (arg.view.type === 'dayGridMonth' && job.scheduled_at) {
      const orig = new Date(job.scheduled_at)
      if (!Number.isNaN(orig.getTime())) {
        dropped.setHours(orig.getHours(), orig.getMinutes(), 0, 0)
      }
    }

    rescheduleMutation.mutate(
      { id: job.id, scheduledAt: toBackendWaktu(dropped) },
      {
        onError: () => {
          arg.revert()
        },
      },
    )
  }

  const handleEventReceive = (arg: EventReceiveArg) => {
    const jobId = String(arg.event.extendedProps.jobId || '')
    const dropStart = arg.event.start ? new Date(arg.event.start) : null
    // Remove temporary client-side ghost event; server refetch renders the authoritative card
    arg.event.remove()

    if (!jobId || !dropStart) return
    // Month cells drop at 00:00 all-day -> default to evening prime time 18:00
    if (arg.event.allDay) {
      dropStart.setHours(18, 0, 0, 0)
    }

    rescheduleMutation.mutate({
      id: jobId,
      scheduledAt: toBackendWaktu(dropStart),
    })
  }

  const handleDateClick = (arg: DateClickArg) => {
    const clicked = new Date(arg.date)
    if (arg.allDay) {
      clicked.setHours(18, 0, 0, 0)
    }
    setCreateModalDate(clicked)
    setCreateModalOpen(true)
  }

  const stats = calendarQuery.data?.stats

  return (
    <div className="flex flex-col gap-4 lg:min-h-0 lg:flex-1">
      <LiveSchedulerBar
        scheduler={schedulerQuery.data}
        isToggling={toggleSchedulerMutation.isPending}
        isRunningNow={runNowMutation.isPending}
        onToggleScheduler={() => toggleSchedulerMutation.mutate()}
        onRunNow={() => runNowMutation.mutate()}
      />

      <div className="flex flex-col gap-4 lg:min-h-0 lg:flex-1 lg:flex-row">
        <VideoInboxSidebar
          items={inboxQuery.data?.items || []}
          isLoading={inboxQuery.isLoading}
          isScanning={isScanningAll}
          autoSchedulingId={autoSchedulingId}
          ignoringVideoId={ignoringVideoId}
          onSelectJob={(id) => setSelectedJobId(id)}
          onAutoSchedule={handleAutoSchedule}
          onIgnoreVideo={handleIgnoreVideo}
          onScanAllFolders={handleScanAllFolders}
        />

        <section className="flex min-w-0 flex-1 flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs">
          {/* Calendar Toolbar */}
          <div className="space-y-3 border-b border-slate-200 px-4 py-3.5 sm:px-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <div className="inline-flex items-center rounded-xl border border-slate-200 bg-white p-0.5 shadow-2xs">
                  <button
                    type="button"
                    onClick={() => handleNavigate('prev')}
                    className="rounded-lg p-1.5 text-slate-600 transition hover:bg-slate-100 hover:text-slate-900"
                    aria-label="Periode sebelumnya"
                  >
                    <ChevronLeft className="h-4 w-4" />
                  </button>
                  <button
                    type="button"
                    onClick={() => handleNavigate('today')}
                    className="rounded-lg px-3 py-1 text-[13px] font-semibold text-slate-700 transition hover:bg-slate-100 hover:text-slate-900"
                  >
                    Hari Ini
                  </button>
                  <button
                    type="button"
                    onClick={() => handleNavigate('next')}
                    className="rounded-lg p-1.5 text-slate-600 transition hover:bg-slate-100 hover:text-slate-900"
                    aria-label="Periode berikutnya"
                  >
                    <ChevronRight className="h-4 w-4" />
                  </button>
                </div>

                <h1 className="ml-1 text-lg font-medium capitalize tracking-tight text-slate-900 sm:text-xl">
                  {periodTitle || 'Kalender AutoPost'}
                </h1>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <div className="inline-flex rounded-xl bg-slate-100 p-0.5">
                  {VIEW_TABS.map((tab) => (
                    <button
                      key={tab.key}
                      type="button"
                      onClick={() => switchView(tab.key)}
                      className={`rounded-lg px-3.5 py-1.5 text-[13px] font-semibold transition ${
                        viewType === tab.key
                          ? 'bg-white text-indigo-700 shadow-2xs'
                          : 'text-slate-600 hover:text-slate-900'
                      }`}
                    >
                      {tab.label}
                    </button>
                  ))}
                </div>

                <button
                  type="button"
                  onClick={() => {
                    const nextHour = new Date()
                    nextHour.setHours(nextHour.getHours() + 1, 0, 0, 0)
                    setCreateModalDate(nextHour)
                    setCreateModalOpen(true)
                  }}
                  className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-[13px] font-semibold text-white shadow-sm shadow-indigo-600/25 transition hover:bg-indigo-700"
                >
                  <CalendarPlus className="h-4 w-4" />
                  Jadwal Baru
                </button>
              </div>
            </div>

            {/* Search & Status Filter Chips */}
            <div className="flex flex-wrap items-center justify-between gap-2.5">
              <div className="flex flex-wrap items-center gap-1.5">
                {STATUS_FILTERS.map((f) => {
                  const active = statusFilter === f.key
                  const count =
                    f.key === 'all'
                      ? stats?.total
                      : f.key === 'scheduled'
                        ? stats?.scheduled
                        : f.key === 'uploading'
                          ? stats?.uploading
                          : f.key === 'retry_wait'
                            ? stats?.retry_wait
                            : f.key === 'posted'
                              ? stats?.posted
                              : stats?.failed

                  return (
                    <button
                      key={f.key}
                      type="button"
                      onClick={() => setStatusFilter(f.key)}
                      className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition ${
                        active
                          ? 'border-slate-900 bg-slate-900 text-white'
                          : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
                      }`}
                    >
                      <span className={`h-2 w-2 rounded-full ${f.dotClass}`} />
                      <span>{f.label}</span>
                      {typeof count === 'number' && (
                        <span
                          className={`rounded-full px-1.5 text-[10px] font-bold tabular-nums ${
                            active ? 'bg-white/20' : 'bg-slate-100 text-slate-500'
                          }`}
                        >
                          {count}
                        </span>
                      )}
                    </button>
                  )
                })}
              </div>

              <div className="relative w-full sm:w-64">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                <input
                  type="search"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Cari file atau caption..."
                  className="w-full rounded-xl border border-slate-200 bg-slate-50 py-2 pl-8 pr-3 text-[13px] text-slate-800 outline-none transition focus:border-indigo-400 focus:bg-white focus:ring-2 focus:ring-indigo-100"
                />
              </div>
            </div>
          </div>

          {/* Interactive FullCalendar */}
          <div className="autopost-calendar relative min-h-[640px] flex-1 lg:min-h-0">
            <div className="absolute inset-0 overflow-auto p-3 sm:p-4">
            <FullCalendar
              ref={calendarRef}
              plugins={[dayGridPlugin, timeGridPlugin, interactionPlugin]}
              initialView={viewType}
              locale={idLocale}
              headerToolbar={false}
              firstDay={1}
              height="100%"
              expandRows
              nowIndicator
              editable
              droppable
              dayMaxEvents
              allDaySlot={false}
              slotMinTime="00:00:00"
              scrollTime="06:00:00"
              slotMaxTime="24:00:00"
              slotLabelFormat={{
                hour: '2-digit',
                minute: '2-digit',
                hour12: false,
              }}
              events={events}
              datesSet={handleDatesSet}
              eventClick={handleEventClick}
              eventDrop={handleEventDrop}
              eventReceive={handleEventReceive}
              dateClick={handleDateClick}
              eventContent={(eventInfo) => <CalendarEventCard eventInfo={eventInfo} />}
            />
            </div>
          </div>
        </section>
      </div>

      <JobDetailDrawer jobId={selectedJobId} onClose={() => setSelectedJobId(null)} />

      <ScheduleCreateModal
        open={createModalOpen}
        initialDate={createModalDate}
        inboxItems={inboxQuery.data?.items || []}
        onClose={() => setCreateModalOpen(false)}
      />
    </div>
  )
}
