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

function AppShell() {
  const [activeTab, setActiveTab] = useState<NavTab>('calendar')
  const { realtimeState } = useRealtimeEvents()

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-[1600px] items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-xs">
              <Sparkles className="h-4 w-4" />
            </div>
            <div>
              <span className="block text-sm font-bold leading-tight text-slate-900">
                AutoPost Studio
              </span>
              <span className="block text-[11px] text-slate-500">
                Instagram Reels Calendar & Folder Automation
              </span>
            </div>
          </div>

          <nav className="flex items-center gap-1 rounded-xl bg-slate-100 p-1">
            <button
              type="button"
              onClick={() => setActiveTab('calendar')}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                activeTab === 'calendar'
                  ? 'bg-white text-indigo-700 shadow-2xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <CalendarDays className="h-3.5 w-3.5" />
              Kalender
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('folders')}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                activeTab === 'folders'
                  ? 'bg-white text-indigo-700 shadow-2xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <FolderCog className="h-3.5 w-3.5" />
              Folder Pantauan
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('settings')}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                activeTab === 'settings'
                  ? 'bg-white text-indigo-700 shadow-2xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <Settings className="h-3.5 w-3.5" />
              Pengaturan & Log
            </button>
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-[1600px] px-4 py-5 sm:px-6">
        {activeTab === 'calendar' && <CalendarWorkspace realtimeState={realtimeState} />}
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
