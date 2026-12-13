import type {
  ActionResponse,
  CalendarResponse,
  IgnoredVideoListResponse,
  LogsResponse,
  MediaListResponse,
  PublishAttemptItem,
  ScheduleCreatePayload,
  ScheduleItem,
  ScheduleListResponse,
  ScheduleUpdatePayload,
  SchedulerStatusResponse,
  SettingsResponse,
  SettingsUpdatePayload,
  SystemCheckResponse,
  VideoInboxResponse,
  VideoRestoreResponse,
  WatchFolderItem,
  WatchFolderListResponse,
  WatchFolderPayload,
  WatchFolderScanResponse,
  WatchFolderValidateResponse,
} from './types'

export const API_BASE = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/$/, '')

export function resolveApiUrl(path: string | null | undefined): string | undefined {
  if (!path) return undefined
  if (path.startsWith('http://') || path.startsWith('https://')) return path
  return `${API_BASE}${path.startsWith('/') ? '' : '/'}${path}`
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
      ...(init?.headers || {}),
    },
  })

  if (!res.ok) {
    let detail = `HTTP ${res.status}`
    try {
      const json = (await res.json()) as { detail?: string; message?: string }
      detail = json.detail || json.message || detail
    } catch {
      const text = await res.text().catch(() => '')
      if (text) detail = text.slice(0, 200)
    }
    throw new Error(detail)
  }

  return (await res.json()) as T
}

export const api = {
  getCalendar(params: { start: string; end: string; status?: string; search?: string }) {
    const q = new URLSearchParams({ start: params.start, end: params.end })
    if (params.status && params.status !== 'all') q.set('status', params.status)
    if (params.search && params.search.trim()) q.set('search', params.search.trim())
    return request<CalendarResponse>(`/api/calendar?${q.toString()}`)
  },

  getJobs(params?: { status?: string; search?: string }) {
    const q = new URLSearchParams()
    if (params?.status && params.status !== 'all') q.set('status', params.status)
    if (params?.search && params.search.trim()) q.set('search', params.search.trim())
    const suffix = q.toString() ? `?${q.toString()}` : ''
    return request<ScheduleListResponse>(`/api/jobs${suffix}`)
  },

  getJob(id: string) {
    return request<ScheduleItem>(`/api/jobs/${encodeURIComponent(id)}`)
  },

  createJob(payload: ScheduleCreatePayload) {
    return request<ScheduleItem>('/api/jobs', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  updateJob(id: string, payload: ScheduleUpdatePayload) {
    return request<ScheduleItem>(`/api/jobs/${encodeURIComponent(id)}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    })
  },

  rescheduleJob(id: string, scheduledAt: string) {
    return request<ScheduleItem>(`/api/jobs/${encodeURIComponent(id)}/reschedule`, {
      method: 'PATCH',
      body: JSON.stringify({ scheduled_at: scheduledAt }),
    })
  },

  unscheduleJob(id: string) {
    return request<ScheduleItem>(`/api/jobs/${encodeURIComponent(id)}/unschedule`, {
      method: 'POST',
    })
  },

  autoScheduleJob(id: string) {
    return request<ScheduleItem>(`/api/jobs/${encodeURIComponent(id)}/auto-schedule`, {
      method: 'POST',
    })
  },

  retryJob(id: string) {
    return request<ScheduleItem>(`/api/jobs/${encodeURIComponent(id)}/retry`, {
      method: 'POST',
    })
  },

  postJobNow(id: string) {
    return request<ActionResponse>(`/api/jobs/${encodeURIComponent(id)}/post-now`, {
      method: 'POST',
    })
  },

  deleteJob(id: string) {
    return request<ActionResponse>(`/api/jobs/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    })
  },

  getJobAttempts(id: string) {
    return request<PublishAttemptItem[]>(`/api/jobs/${encodeURIComponent(id)}/attempts`)
  },

  getVideoInbox() {
    return request<VideoInboxResponse>('/api/videos/inbox')
  },

  ignoreVideo(videoId: number) {
    return request<ActionResponse>(`/api/videos/${videoId}/ignore`, {
      method: 'POST',
    })
  },

  getIgnoredVideos() {
    return request<IgnoredVideoListResponse>('/api/videos/ignored')
  },

  restoreVideo(videoId: number) {
    return request<VideoRestoreResponse>(`/api/videos/${videoId}/restore`, {
      method: 'POST',
    })
  },

  getWatchFolders() {
    return request<WatchFolderListResponse>('/api/watch-folders')
  },

  scanWatchFolder(folderId: number) {
    return request<WatchFolderScanResponse>(`/api/watch-folders/${folderId}/scan`, {
      method: 'POST',
    })
  },

  createWatchFolder(payload: WatchFolderPayload) {
    return request<WatchFolderItem>('/api/watch-folders', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },

  updateWatchFolder(folderId: number, payload: Partial<WatchFolderPayload>) {
    return request<WatchFolderItem>(`/api/watch-folders/${folderId}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    })
  },

  deleteWatchFolder(folderId: number) {
    return request<ActionResponse>(`/api/watch-folders/${folderId}`, { method: 'DELETE' })
  },

  validateWatchFolderPath(path: string, recursive: boolean) {
    return request<WatchFolderValidateResponse>('/api/watch-folders/validate-path', {
      method: 'POST',
      body: JSON.stringify({ path, recursive }),
    })
  },

  getSettings() {
    return request<SettingsResponse>('/api/settings')
  },

  updateSettings(payload: SettingsUpdatePayload) {
    return request<SettingsResponse>('/api/settings', {
      method: 'PUT',
      body: JSON.stringify(payload),
    })
  },

  getSystemCheck() {
    return request<SystemCheckResponse>('/api/system/check')
  },

  getLogs(params?: { limit?: number; search?: string }) {
    const q = new URLSearchParams({ limit: String(params?.limit ?? 300) })
    if (params?.search && params.search.trim()) q.set('search', params.search.trim())
    return request<LogsResponse>(`/api/logs?${q.toString()}`)
  },

  clearLogs() {
    return request<ActionResponse>('/api/logs', { method: 'DELETE' })
  },

  getSchedulerStatus() {
    return request<SchedulerStatusResponse>('/api/scheduler/status')
  },

  startScheduler() {
    return request<ActionResponse>('/api/scheduler/start', { method: 'POST' })
  },

  stopScheduler() {
    return request<ActionResponse>('/api/scheduler/stop', { method: 'POST' })
  },

  runSchedulerNow() {
    return request<ActionResponse>('/api/scheduler/run-now', { method: 'POST' })
  },

  getMediaVideos() {
    return request<MediaListResponse>('/api/media/videos')
  },

  getMediaThumbs() {
    return request<MediaListResponse>('/api/media/thumbs')
  },
}
