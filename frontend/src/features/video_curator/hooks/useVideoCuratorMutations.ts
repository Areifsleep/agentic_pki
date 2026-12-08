import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { saveWatchHistoryItem } from '@/lib/utils'
import type {
  FocusTargetConfig,
  FocusTargetResponse,
  ProcessVideoRequest,
  RadarDiscoverRequest,
  RadarDiscoverResponse,
  SaveVaultRequest,
  SaveVaultResponse,
  SynthesizeVideoResponse,
  VaultChatRequest,
  VaultChatResponse,
  VideoQARequest,
  VideoQAResponse,
  VideoQuizRequest,
  VideoQuizResponse,
  SaveQuizRequest,
  SaveQuizResponse,
} from '../types'
import { useVideoCuratorStore } from './useVideoCuratorStore'

export function useSynthesizeVideoMutation() {
  const {
    setStatus,
    setActiveDraft,
    setActiveNote,
    setIsSavedToVault,
    setSavedVaultInfo,
    setErrorMessage,
    clearQAHistory,
    videoUrl,
  } = useVideoCuratorStore()

  return useMutation({
    mutationFn: async (payload: ProcessVideoRequest) => {
      const response = await api.post<SynthesizeVideoResponse>(
        '/api/v1/video/synthesize',
        payload
      )
      return response.data
    },
    onMutate: () => {
      setStatus('PROCESSING')
      setErrorMessage(null)
    },
    onSuccess: (data, variables) => {
      setStatus('SUCCESS')
      setActiveDraft(data)
      setActiveNote({
        title: data.video_title,
        category: data.category,
        content: data.markdown_content,
        execution_time_seconds: data.execution_time_seconds,
        is_vault_file: false,
        video_id: data.video_id,
      })
      setIsSavedToVault(false)
      setSavedVaultInfo(null)
      clearQAHistory()

      // Record in local watch history
      saveWatchHistoryItem({
        title: data.video_title,
        videoUrl: variables.video_url || videoUrl,
        videoId: data.video_id,
        category: data.category,
        notesCount: 1,
      })

      toast.success('Sintesis materi selesai!', {
        description: `Kategori saran: "${data.category}" (${data.execution_time_seconds}s). Siap ditinjau.`,
      })
    },
    onError: (error: Error) => {
      setStatus('ERROR')
      setErrorMessage(error.message)
      toast.error('Gagal mensintesis materi video', {
        description: error.message,
      })
    },
  })
}

export function useSaveVaultMutation() {
  const { setIsSavedToVault, setSavedVaultInfo, setActiveNote, activeNote, videoUrl } =
    useVideoCuratorStore()
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: async (payload: SaveVaultRequest) => {
      const response = await api.post<SaveVaultResponse>(
        '/api/v1/vault/save',
        payload
      )
      return response.data
    },
    onSuccess: (data) => {
      setIsSavedToVault(true)
      setSavedVaultInfo(data)
      if (activeNote) {
        setActiveNote({
          ...activeNote,
          category: data.category,
          file_path: data.file_path,
          is_vault_file: true,
        })
        saveWatchHistoryItem({
          title: activeNote.title,
          videoUrl: videoUrl || `https://www.youtube.com/watch?v=${data.file_name.replace(/\.md$/, '')}`,
          category: data.category,
          notesCount: 1,
        })
      }
      queryClient.invalidateQueries({ queryKey: ['vault-notes'] })
      queryClient.invalidateQueries({ queryKey: ['vault-index'] })
      toast.success('Catatan berhasil diarsipkan ke Obsidian Vault!', {
        description: `Disimpan di folder "${data.category}" (${data.file_name})`,
      })
    },
    onError: (error: Error) => {
      toast.error('Gagal menyimpan ke Obsidian Vault', {
        description: error.message,
      })
    },
  })
}

export function useVideoQAMutation() {
  const { addQAItem } = useVideoCuratorStore()

  return useMutation({
    mutationFn: async (payload: VideoQARequest) => {
      const response = await api.post<VideoQAResponse>(
        '/api/v1/video/qa',
        payload
      )
      return { ...response.data, question: payload.question }
    },
    onSuccess: (data) => {
      addQAItem({
        id: crypto.randomUUID(),
        question: data.question,
        answer: data.answer,
        timestamp_reference: data.timestamp_reference,
        created_at: new Date().toLocaleTimeString([], {
          hour: '2-digit',
          minute: '2-digit',
        }),
      })
      toast.success('Pertanyaan materi dijawab!')
    },
    onError: (error: Error) => {
      toast.error('Gagal mendapatkan jawaban', {
        description: error.message,
      })
    },
  })
}

// Focus Studio Queries & Mutations
export function useFocusTargetsQuery() {
  const { setFocusTargets } = useVideoCuratorStore()

  return useQuery({
    queryKey: ['focus-targets'],
    queryFn: async () => {
      const res = await api.get<FocusTargetResponse>('/api/v1/focus')
      setFocusTargets(res.data)
      return res.data
    },
  })
}

export function useSaveFocusMutation() {
  const { setFocusTargets } = useVideoCuratorStore()
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: async (payload: FocusTargetConfig) => {
      const res = await api.post<FocusTargetResponse>('/api/v1/focus', payload)
      return res.data
    },
    onSuccess: (data) => {
      setFocusTargets(data)
      queryClient.invalidateQueries({ queryKey: ['focus-targets'] })
      toast.success('Target belajar berhasil disinkronkan ke my_focus.md!')
    },
    onError: (error: Error) => {
      toast.error('Gagal menyimpan target belajar', {
        description: error.message,
      })
    },
  })
}

// Autonomous Learning Radar Mutations
export function useDiscoverRadarMutation() {
  const {
    setRadarVideos,
    setIsRadarLoading,
    setRadarSearchId,
    setRadarHasMore,
    dismissedVideoIds,
    radarSortBy,
  } = useVideoCuratorStore()

  return useMutation({
    mutationFn: async (payload: RadarDiscoverRequest) => {
      setIsRadarLoading(true)
      const res = await api.post<RadarDiscoverResponse>('/api/v1/radar/discover', {
        sort_by: radarSortBy,
        dismissed_ids: dismissedVideoIds,
        ...payload,
      })
      return res.data
    },
    onSuccess: (data) => {
      setRadarVideos(data.videos)
      setRadarSearchId(data.search_id || null)
      setRadarHasMore(Boolean(data.has_more))
      setIsRadarLoading(false)
      toast.success(`Ditemukan ${data.videos.length} video rekomendasi!`, {
        description: `Berdasarkan query "${data.query_used}"`,
      })
    },
    onError: (error: Error) => {
      setIsRadarLoading(false)
      toast.error('Gagal menemukan rekomendasi video', {
        id: 'radar-discover-toast',
        description: error.message,
      })
    },
  })
}

export function useLoadMoreRadarMutation() {
  const {
    appendRadarVideos,
    setIsRadarLoadingMore,
    setRadarSearchId,
    setRadarHasMore,
    radarSearchId,
    dismissedVideoIds,
  } = useVideoCuratorStore()

  return useMutation({
    mutationFn: async () => {
      if (!radarSearchId) {
        throw new Error('Sesi buffer pencarian tidak ditemukan.')
      }
      setIsRadarLoadingMore(true)
      const res = await api.post<RadarDiscoverResponse>('/api/v1/radar/discover', {
        search_id: radarSearchId,
        dismissed_ids: dismissedVideoIds,
      })
      return res.data
    },
    onSuccess: (data) => {
      appendRadarVideos(data.videos)
      setRadarSearchId(data.search_id || null)
      setRadarHasMore(Boolean(data.has_more))
      setIsRadarLoadingMore(false)
      toast.success(`Dimuat ${data.videos.length} video tambahan dari buffer!`)
    },
    onError: (error: Error) => {
      setIsRadarLoadingMore(false)
      toast.error('Gagal memuat rekomendasi berikutnya', {
        description: error.message,
      })
    },
  })
}

export function useGenerateQueryVariationsMutation() {
  return useMutation({
    mutationFn: async (payload: FocusTargetConfig) => {
      const res = await api.post<{ success: boolean; variations: Record<string, string[]> }>(
        '/api/v1/focus/variations',
        payload
      )
      return res.data
    },
    onSuccess: () => {
      toast.success('Variasi kueri YouTube berhasil dihasilkan oleh AI!')
    },
    onError: (error: Error) => {
      toast.error('Gagal menghasilkan variasi kueri', {
        description: error.message,
      })
    },
  })
}

// Vault-Wide Multi-Note Chat Mutation
// File: frontend/src/features/video_curator/hooks/useVideoCuratorMutations.ts
export function useVaultChatMutation() {
  const { addVaultChatItem, setStreamingVaultState, resetStreamingVaultState } =
    useVideoCuratorStore()
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: async (payload: VaultChatRequest) => {
      let history = payload.history
      if (!history) {
        const currentHistory = useVideoCuratorStore.getState().vaultChatHistory
        // Store keeps newest-first; take last 4 turn pairs (8 messages) in chronological order
        const recentTurns = [...currentHistory].slice(0, 4).reverse()
        history = recentTurns.flatMap((item) => [
          { role: 'user' as const, content: item.question },
          { role: 'model' as const, content: item.answer },
        ])
      }

      setStreamingVaultState({
        question: payload.question,
        answer: '',
        toolStatus: 'Thinking...',
      })

      const baseUrl = api.defaults.baseURL || 'http://localhost:8000'
      const response = await fetch(`${baseUrl}/api/v1/vault/chat/stream`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          question: payload.question,
          history,
        }),
      })

      if (!response.ok || !response.body) {
        throw new Error(`HTTP ${response.status}: Gagal memulai streaming chat.`)
      }

      const reader = response.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      let accumulatedAnswer = ''
      let finalData: VaultChatResponse | null = null

      while (true) {
        const { value, done } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })

        const frames = buffer.split('\n\n')
        buffer = frames.pop() ?? ''

        for (const frame of frames) {
          for (const line of frame.split('\n')) {
            if (!line.startsWith('data: ')) continue
            const rawJson = line.slice(6).trim()
            if (!rawJson) continue

            const evt = JSON.parse(rawJson) as {
              type: string
              name?: string
              text?: string
              message?: string
              answer?: string
              cited_files?: string[]
              routed_count?: number
              tool_trace?: string[]
            }

            if (evt.type === 'tool' && evt.name) {
              setStreamingVaultState({ toolStatus: `Running ${evt.name}...` })
            } else if (evt.type === 'token' && evt.text) {
              accumulatedAnswer += evt.text
              setStreamingVaultState({ answer: accumulatedAnswer, toolStatus: null })
            } else if (evt.type === 'error') {
              throw new Error(evt.message || 'Gagal menjalankan agen.')
            } else if (evt.type === 'done') {
              finalData = {
                success: true,
                answer: evt.answer || accumulatedAnswer,
                cited_files: evt.cited_files || [],
                routed_count: evt.routed_count ?? (evt.cited_files?.length || 0),
                tool_trace: evt.tool_trace || [],
              }
            }
          }
        }
      }

      if (!finalData) {
        finalData = {
          success: true,
          answer: accumulatedAnswer || 'Tugas selesai dieksekusi oleh agen.',
          cited_files: [],
          routed_count: 0,
          tool_trace: [],
        }
      }

      return { ...finalData, question: payload.question }
    },
    onSuccess: (data) => {
      resetStreamingVaultState()
      addVaultChatItem({
        id: crypto.randomUUID(),
        question: data.question,
        answer: data.answer,
        cited_files: data.cited_files,
        routed_count: data.routed_count,
        tool_trace: data.tool_trace,
        created_at: new Date().toLocaleTimeString([], {
          hour: '2-digit',
          minute: '2-digit',
        }),
      })
      queryClient.invalidateQueries({ queryKey: ['vault-notes'] })
      queryClient.invalidateQueries({ queryKey: ['vault-settings'] })
      toast.success('Jawaban berbasis vault dihasilkan!')
    },
    onError: (error: Error) => {
      resetStreamingVaultState()
      toast.error('Gagal berdialog dengan vault', {
        description: error.message,
      })
    },
  })
}

// Active Recall Quiz & Flashcards Mutation
export function useVideoQuizMutation() {
  const { setActiveQuiz, resetQuizAnswers } = useVideoCuratorStore()

  return useMutation({
    mutationFn: async (payload: VideoQuizRequest) => {
      const res = await api.post<VideoQuizResponse>('/api/v1/video/quiz', payload)
      return res.data
    },
    onSuccess: (data) => {
      setActiveQuiz(data)
      resetQuizAnswers()
      toast.success(`Kuis Active Recall & Flashcard berhasil disusun (${data.total_questions} konsep)!`)
    },
    onError: (error: Error) => {
      toast.error('Gagal menghasilkan kuis Active Recall', {
        description: error.message,
      })
    },
  })
}

export function useSaveQuizMutation() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: async (payload: SaveQuizRequest) => {
      const res = await api.post<SaveQuizResponse>('/api/v1/vault/quiz/save', payload)
      return res.data
    },
    onSuccess: (data) => {
      toast.success(data.message || 'Kuis Active Recall berhasil disimpan ke Obsidian Vault!')
      queryClient.invalidateQueries({ queryKey: ['vault-notes'] })
    },
    onError: (error: Error) => {
      toast.error('Gagal menyimpan kuis ke Obsidian Vault', {
        description: error.message,
      })
    },
  })
}
