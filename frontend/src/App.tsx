import { useState } from 'react'
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query'
import { CalendarDays, FolderCog, Settings, Sparkles } from 'lucide-react'
import { Toaster } from 'sonner'
import { api } from './api/client'
import { useRealtimeEvents } from './api/useRealtimeEvents'
import { CalendarWorkspace } from './features/calendar/CalendarWorkspace'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
})

type NavTab = 'calendar' | 'folders' | 'settings'

function FolderPreviewPlaceholder() {
  const { data } = useQuery({
    queryKey: ['watch-folders'],
    queryFn: () => api.getWatchFolders(),
  })

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
      <div className="flex items-center gap-2">
        <FolderCog className="h-5 w-5 text-indigo-600" />
        <h2 className="text-base font-bold text-slate-900">Folder Pantauan Aktif</h2>
      </div>
      <p className="mt-1 text-xs text-slate-500">
        Halaman manajemen lengkap tambah/edit folder pantauan akan hadir di Sprint 5 (AP-19).
      </p>

      <div className="mt-4 space-y-2.5">
        {(data?.items || []).map((f) => (
          <div
            key={f.id}
            className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-xs"
          >
            <div>
              <p className="font-semibold text-slate-900">{f.name}</p>
              <p className="font-mono text-[11px] text-slate-500">{f.folder_path}</p>
            </div>
            <div className="flex items-center gap-2">
              <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 font-semibold text-indigo-700">
                {f.video_count} video ({f.queued_count} inbox)
              </span>
              <span
                className={`rounded-full px-2.5 py-0.5 font-semibold ${
                  f.is_active
                    ? 'bg-emerald-50 text-emerald-700'
                    : 'bg-slate-200 text-slate-600'
                }`}
              >
                {f.is_active ? 'Aktif' : 'Nonaktif'}
              </span>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

function SettingsPlaceholder() {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
      <div className="flex items-center gap-2">
        <Settings className="h-5 w-5 text-indigo-600" />
        <h2 className="text-base font-bold text-slate-900">Pengaturan, Diagnostik & Log</h2>
      </div>
      <p className="mt-1 text-xs text-slate-500">
        Halaman pengaturan token Instagram, diagnostik cloudflared, dan Live Log Viewer akan
        dilengkapi pada Sprint 5 (AP-20).
      </p>
    </div>
  )
}

const NAV_ITEMS: { key: NavTab; label: string; icon: typeof CalendarDays }[] = [
  { key: 'calendar', label: 'Kalender', icon: CalendarDays },
  { key: 'folders', label: 'Folder Pantauan', icon: FolderCog },
  { key: 'settings', label: 'Pengaturan & Log', icon: Settings },
]

function AppShell() {
  const [activeTab, setActiveTab] = useState<NavTab>('calendar')
  const { realtimeState } = useRealtimeEvents()
  const isLive = realtimeState === 'connected'

  return (
    <div className="flex min-h-screen flex-col bg-slate-100/70 text-slate-900 lg:h-screen">
      <header className="sticky top-0 z-30 border-b border-slate-200/80 bg-white/90 backdrop-blur-md">
        <div className="mx-auto flex max-w-[1680px] flex-wrap items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-linear-to-br from-fuchsia-500 via-rose-500 to-amber-400 text-white shadow-sm shadow-rose-500/30">
              <Sparkles className="h-5 w-5" />
            </div>
            <div>
              <span className="block text-[15px] font-bold leading-tight tracking-tight text-slate-900">
                AutoPost Studio
              </span>
              <span className="block text-xs text-slate-500">
                Penjadwal Reels Instagram
              </span>
            </div>
          </div>

          <nav className="order-last flex w-full items-center gap-1 rounded-xl bg-slate-100 p-1 sm:order-none sm:w-auto">
            {NAV_ITEMS.map(({ key, label, icon: Icon }) => {
              const active = activeTab === key
              return (
                <button
                  key={key}
                  type="button"
                  onClick={() => setActiveTab(key)}
                  aria-current={active ? 'page' : undefined}
                  className={`inline-flex flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-lg px-2 py-2 text-xs font-semibold transition sm:flex-none sm:px-3.5 sm:text-[13px] ${
                    active
                      ? 'bg-white text-slate-900 shadow-sm ring-1 ring-slate-200'
                      : 'text-slate-500 hover:bg-white/60 hover:text-slate-900'
                  }`}
                >
                  <Icon className={`hidden h-4 w-4 min-[420px]:block ${active ? 'text-indigo-600' : ''}`} />
                  {label}
                </button>
              )
            })}
          </nav>

          <span
            className={`inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs font-semibold ${
              isLive
                ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                : 'border-amber-200 bg-amber-50 text-amber-700'
            }`}
            title="Status koneksi update real-time (SSE)"
          >
            <span className="relative flex h-2 w-2">
              {isLive && (
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-75" />
              )}
              <span
                className={`relative inline-flex h-2 w-2 rounded-full ${isLive ? 'bg-emerald-500' : 'bg-amber-500'}`}
              />
            </span>
            {isLive ? 'Terhubung' : 'Menghubungkan...'}
          </span>
        </div>
      </header>

      <main className="mx-auto flex w-full max-w-[1680px] flex-1 flex-col px-4 py-5 sm:px-6 lg:min-h-0">
        {activeTab === 'calendar' && <CalendarWorkspace />}
        {activeTab === 'folders' && <FolderPreviewPlaceholder />}
        {activeTab === 'settings' && <SettingsPlaceholder />}
      </main>

      <Toaster richColors position="bottom-right" />
    </div>
  )
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AppShell />
    </QueryClientProvider>
  )
}
