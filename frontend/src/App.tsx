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

const NAV_ITEMS: { key: NavTab; label: string; hint: string; icon: typeof CalendarDays }[] = [
  { key: 'calendar', label: 'Kalender', hint: 'Jadwal & antrean video', icon: CalendarDays },
  { key: 'folders', label: 'Folder Pantauan', hint: 'Sumber video render', icon: FolderCog },
  { key: 'settings', label: 'Pengaturan & Log', hint: 'Integrasi & diagnostik', icon: Settings },
]

function ConnectionBadge({ isLive, compact = false }: { isLive: boolean; compact?: boolean }) {
  return (
    <span
      className={`inline-flex items-center gap-2 text-xs font-medium ${
        isLive ? 'text-slate-600' : 'text-amber-700'
      } ${compact ? '' : 'rounded-lg px-2.5 py-1.5 hover:bg-slate-200/50'}`}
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
      {isLive ? 'Terhubung ke backend' : 'Menghubungkan...'}
    </span>
  )
}

function BrandMark() {
  return (
    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-indigo-500 text-white">
      <Sparkles className="h-4 w-4" />
    </div>
  )
}

function AppShell() {
  const [activeTab, setActiveTab] = useState<NavTab>('calendar')
  const { realtimeState } = useRealtimeEvents()
  const isLive = realtimeState === 'connected'

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 text-slate-900 lg:h-screen lg:flex-row">
      {/* Desktop sidebar */}
      <aside className="hidden w-64 shrink-0 flex-col border-r border-slate-200 bg-slate-100/70 lg:flex">
        <div className="flex items-center gap-2.5 px-4 pb-4 pt-5">
          <BrandMark />
          <div className="min-w-0">
            <span className="block font-serif text-[17px] font-medium leading-tight text-slate-900">
              AutoPost Studio
            </span>
            <span className="block text-[11px] text-slate-500">Penjadwal Reels Instagram</span>
          </div>
        </div>

        <nav className="flex flex-col gap-0.5 px-2.5" aria-label="Navigasi utama">
          <p className="px-2.5 pb-1.5 pt-2 text-[11px] font-medium uppercase tracking-wider text-slate-400">
            Workspace
          </p>
          {NAV_ITEMS.map(({ key, label, hint, icon: Icon }) => {
            const active = activeTab === key
            return (
              <button
                key={key}
                type="button"
                onClick={() => setActiveTab(key)}
                aria-current={active ? 'page' : undefined}
                className={`group flex items-center gap-3 rounded-lg px-2.5 py-2 text-left transition ${
                  active
                    ? 'bg-white text-slate-900 shadow-xs ring-1 ring-slate-200'
                    : 'text-slate-600 hover:bg-slate-200/50 hover:text-slate-900'
                }`}
              >
                <Icon
                  className={`h-4 w-4 shrink-0 ${active ? 'text-indigo-600' : 'text-slate-400 group-hover:text-slate-600'}`}
                />
                <span className="min-w-0">
                  <span className="block text-[13px] font-medium">{label}</span>
                  <span className="block truncate text-[11px] text-slate-400">{hint}</span>
                </span>
              </button>
            )
          })}
        </nav>

        <div className="mt-auto border-t border-slate-200 px-2.5 py-3">
          <ConnectionBadge isLive={isLive} />
          <p className="px-2.5 pt-1 font-mono text-[10px] text-slate-400">127.0.0.1:8000</p>
        </div>
      </aside>

      {/* Mobile / tablet top bar */}
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-slate-50/90 backdrop-blur-md lg:hidden">
        <div className="flex items-center justify-between gap-3 px-4 py-2.5">
          <div className="flex items-center gap-2.5">
            <BrandMark />
            <span className="font-serif text-[16px] font-medium text-slate-900">AutoPost Studio</span>
          </div>
          <ConnectionBadge isLive={isLive} compact />
        </div>
        <nav className="flex gap-1 px-3 pb-2" aria-label="Navigasi utama">
          {NAV_ITEMS.map(({ key, label, icon: Icon }) => {
            const active = activeTab === key
            return (
              <button
                key={key}
                type="button"
                onClick={() => setActiveTab(key)}
                aria-current={active ? 'page' : undefined}
                className={`inline-flex flex-1 items-center justify-center gap-1.5 whitespace-nowrap rounded-lg px-2 py-1.5 text-xs font-medium transition ${
                  active
                    ? 'bg-white text-slate-900 shadow-xs ring-1 ring-slate-200'
                    : 'text-slate-500 hover:bg-slate-200/50'
                }`}
              >
                <Icon className={`hidden h-3.5 w-3.5 min-[420px]:block ${active ? 'text-indigo-600' : ''}`} />
                {label}
              </button>
            )
          })}
        </nav>
      </header>

      <main className="flex w-full min-w-0 flex-1 flex-col px-4 py-5 sm:px-6 lg:min-h-0 lg:overflow-y-auto lg:px-7 lg:py-6">
        {activeTab === 'calendar' && <CalendarWorkspace />}
        {activeTab === 'folders' && <WatchFoldersPage />}
        {activeTab === 'settings' && <SettingsPage />}
      </main>

      <Toaster
        position="bottom-right"
        toastOptions={{
          classNames: {
            toast: '!rounded-xl !border-slate-200 !bg-white !font-sans !text-slate-800 !shadow-lg',
          },
        }}
      />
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
