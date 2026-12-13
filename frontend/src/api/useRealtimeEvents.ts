import { useEffect, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { API_BASE } from './client'

export type RealtimeState = 'connecting' | 'connected' | 'reconnecting'

interface VideoDetectedEvent {
  filename?: string
  status?: string
  scheduled_at?: string | null
}

interface JobUpdatedEvent {
  job_id?: string
  status?: string
  action?: string
  error_code?: string
}

export function useRealtimeEvents() {
  const queryClient = useQueryClient()
  const [state, setState] = useState<RealtimeState>('connecting')

  useEffect(() => {
    const source = new EventSource(`${API_BASE}/api/events`)

    const invalidateAll = () => {
      void queryClient.invalidateQueries({ queryKey: ['calendar'] })
      void queryClient.invalidateQueries({ queryKey: ['inbox'] })
      void queryClient.invalidateQueries({ queryKey: ['scheduler'] })
      void queryClient.invalidateQueries({ queryKey: ['watch-folders'] })
    }

    source.addEventListener('connected', () => {
      setState('connected')
    })

    source.onopen = () => {
      setState('connected')
    }

    source.onerror = () => {
      setState('reconnecting')
    }

    source.addEventListener('video_detected', (event) => {
      invalidateAll()
      try {
        const data = JSON.parse((event as MessageEvent).data) as VideoDetectedEvent
        if (data.status === 'scheduled' && data.scheduled_at) {
          toast.success(`Video baru dijadwalkan otomatis: ${data.filename || 'Video'}`, {
            description: `Slot tayang: ${data.scheduled_at.replace('T', ' ').slice(0, 16)}`,
          })
        } else {
          toast.info(`Video baru masuk Inbox: ${data.filename || 'Video'}`, {
            description: 'Tarik ke kalender untuk menjadwalkan posting.',
          })
        }
      } catch {
        toast.info('Video baru terdeteksi di folder pantauan')
      }
    })

    source.addEventListener('job_updated', (event) => {
      invalidateAll()
      try {
        const data = JSON.parse((event as MessageEvent).data) as JobUpdatedEvent
        if (data.job_id) {
          void queryClient.invalidateQueries({ queryKey: ['job', data.job_id] })
          void queryClient.invalidateQueries({ queryKey: ['job-attempts', data.job_id] })
        }
        if (data.status === 'posted' && data.action !== 'updated') {
          toast.success('Video berhasil diposting ke Instagram Reels!')
        } else if (data.status === 'failed' && data.action !== 'updated') {
          toast.error('Posting video gagal', {
            description: data.error_code ? `Kode: ${data.error_code}` : 'Cek detail di kalender.',
          })
        } else if (data.status === 'retry_wait') {
          toast.warning('Upload gagal sementara, retry otomatis dijadwalkan')
        }
      } catch {
        // Ignore malformed payloads
      }
    })

    source.addEventListener('job_stage_changed', (event) => {
      void queryClient.invalidateQueries({ queryKey: ['scheduler'] })
      void queryClient.invalidateQueries({ queryKey: ['calendar'] })
      try {
        const data = JSON.parse((event as MessageEvent).data) as { job_id?: string }
        if (data.job_id) {
          void queryClient.invalidateQueries({ queryKey: ['job', data.job_id] })
        }
      } catch {
        // Ignore
      }
    })

    source.addEventListener('scheduler_state_changed', () => {
      void queryClient.invalidateQueries({ queryKey: ['scheduler'] })
    })

    return () => {
      source.close()
    }
  }, [queryClient])

  return { realtimeState: state }
}
