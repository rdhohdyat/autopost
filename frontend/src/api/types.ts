export type JobStatus =
  | 'queued'
  | 'scheduled'
  | 'uploading'
  | 'processing'
  | 'retry_wait'
  | 'posted'
  | 'failed'
  | 'cancelled'

export interface ScheduleStats {
  total: number
  queued: number
  scheduled: number
  pending: number
  uploading: number
  retry_wait: number
  posted: number
  failed: number
  gagal: number
}

export interface ScheduleItem {
  id: string
  video_id: number | null
  file: string
  caption: string
  waktu: string
  scheduled_at: string | null
  cover: string
  label_ai: boolean | null
  status: JobStatus | string
  current_stage: string | null
  attempt_count: number
  max_retries: number
  next_retry_at: string | null
  published_at: string | null
  external_media_id: string | null
  last_error_message: string | null
  keterangan: string
  video_exists: boolean
  video_url: string | null
  cover_preview_url: string | null
  is_due: boolean
}

export interface ScheduleListResponse {
  items: ScheduleItem[]
  stats: ScheduleStats
}

export interface CalendarResponse {
  start: string
  end: string
  items: ScheduleItem[]
  stats: ScheduleStats
}

export interface ScheduleCreatePayload {
  file: string
  caption?: string
  waktu?: string | null
  cover?: string
  label_ai?: boolean | null
  video_id?: number | null
  status?: string | null
}

export interface ScheduleUpdatePayload {
  file?: string
  caption?: string
  waktu?: string
  cover?: string
  label_ai?: boolean | null
  status?: string
  keterangan?: string
}

export interface PublishAttemptItem {
  id: number
  job_id: string
  attempt_no: number
  started_at: string
  finished_at: string | null
  status: string
  stage_reached: string | null
  error_category: string | null
  error_message: string | null
  external_container_id: string | null
  external_media_id: string | null
}

export interface VideoInboxItem {
  video_id: number
  job_id: string
  watch_folder_id: number | null
  watch_folder_name: string | null
  filename: string
  relative_path: string
  source_path: string
  file_size_bytes: number
  duration_sec: number | null
  width: number | null
  height: number | null
  sidecar_caption: string | null
  caption: string
  cover_value: string
  cover_url: string | null
  stream_url: string
  video_exists: boolean
  detected_at: string
}

export interface VideoInboxResponse {
  total: number
  items: VideoInboxItem[]
}

export interface WatchFolderItem {
  id: number
  name: string
  folder_path: string
  folder_exists: boolean
  thumb_path: string | null
  thumb_exists: boolean
  recursive: boolean
  is_active: boolean
  schedule_mode: 'manual' | 'auto_slot' | string
  auto_slots: string[]
  video_count: number
  queued_count: number
  last_scan_at: string | null
  created_at: string
}

export interface WatchFolderListResponse {
  watcher_running: boolean
  watched_count: number
  pending_stability_count: number
  items: WatchFolderItem[]
}

export interface WatchFolderScanResponse {
  folder_id: number
  folder_path: string
  directory_exists: boolean
  scanned: number
  ingested: number
  duplicates: number
  skipped: number
  ignored: number
  missing_marked: number
  errors: number
}

export interface SchedulerStatusResponse {
  loop_running: boolean
  is_posting: boolean
  current_file: string | null
  current_stage: string | null
  interval_menit: number
  last_run_at: string | null
  next_run_at: string | null
  last_error: string | null
  stats: ScheduleStats
}

export interface MediaFileItem {
  name: string
  relative_path: string
  size_bytes: number
  modified_at: string
  url: string
  caption_txt: string | null
  matched_cover: string | null
  matched_cover_url: string | null
}

export interface MediaListResponse {
  directory: string
  directory_exists: boolean
  items: MediaFileItem[]
}

export interface ActionResponse {
  ok: boolean
  message: string
}

export interface WatchFolderPayload {
  name: string
  folder_path: string
  thumb_path?: string | null
  recursive: boolean
  is_active: boolean
  schedule_mode: 'manual' | 'auto_slot'
  auto_slots: string[]
  scan_now?: boolean
}

export interface WatchFolderValidateResponse {
  path: string
  resolved_path: string
  exists: boolean
  is_dir: boolean
  readable: boolean
  video_count: number
  message: string
}

export interface SettingsResponse {
  token_configured: boolean
  ig_access_token_masked: string
  ig_username: string
  video_dir: string
  thumb_dir: string
  jadwal_file: string
  interval_menit: number
  label_ai: boolean
  api_version: string
  tunnel_port: number
  cloudflared_path: string
  max_retries: number
}

export interface SettingsUpdatePayload {
  ig_access_token?: string
  ig_username?: string
  interval_menit?: number
  label_ai?: boolean
  cloudflared_path?: string
  max_retries?: number
}

export interface InstagramAccount {
  id: string
  username: string | null
}

export interface SystemCheckResponse {
  ok: boolean
  token_configured: boolean
  accounts: InstagramAccount[]
  target_account: InstagramAccount | null
  video_dir: string
  video_dir_exists: boolean
  thumb_dir: string
  thumb_dir_exists: boolean
  jadwal_file: string
  jadwal_exists: boolean
  cloudflared_found: boolean
  cloudflared_path: string | null
  label_ai: boolean
  error: string | null
}

export interface LogsResponse {
  lines: string[]
  total_lines: number
  matched_lines: number
}

export interface IgnoredVideoItem {
  video_id: number
  watch_folder_id: number | null
  watch_folder_name: string | null
  filename: string
  relative_path: string
  source_path: string
  file_size_bytes: number
  duration_sec: number | null
  cover_url: string | null
  video_exists: boolean
  detected_at: string
}

export interface IgnoredVideoListResponse {
  total: number
  items: IgnoredVideoItem[]
}

export interface VideoRestoreResponse {
  ok: boolean
  message: string
  video_id: number
  job_id: string | null
  created_job: boolean
  video_exists: boolean
}
