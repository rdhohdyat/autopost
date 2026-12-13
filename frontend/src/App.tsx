import { useState } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { CalendarDays, FolderCog, Settings, Sparkles } from 'lucide-react'
import { Toaster } from 'sonner'
import { useRealtimeEvents } from './api/useRealtimeEvents'
import { CalendarWorkspace } from './features/calendar/CalendarWorkspace'
import { WatchFoldersPage } from './features/folders/WatchFoldersPage'
import { SettingsPage } from './features/settings/SettingsPage'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
})

type NavTab = 'calendar' | 'folders' | 'settings'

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
        {activeTab === 'folders' && <WatchFoldersPage />}
        {activeTab === 'settings' && <SettingsPage />}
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
