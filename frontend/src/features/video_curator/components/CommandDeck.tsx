import React from 'react'
import {
  Zap,
  BookOpen,
  Code2,
  Clock,
  AlertTriangle,
  Loader2,
  ExternalLink,
  Plus,
  MessageSquare,
  Sparkles,
  Tv,
} from 'lucide-react'
import { useVideoCuratorStore } from '../hooks/useVideoCuratorStore'
import { useTheme } from '../hooks/useTheme'
import { useSynthesizeVideoMutation } from '../hooks/useVideoCuratorMutations'
import { type SummaryMode } from '../types'
import { EmbeddedVideoCompanion } from './EmbeddedVideoCompanion'
import { extractVideoId } from '@/lib/utils'

export function CommandDeck() {
  const {
    videoUrl,
    config,
    setConfigMode,
    toggleModifier,
    customPromptEnabled,
    setCustomPromptEnabled,
    setCustomPrompt,
    status,
    activeDraft,
    isPlayerOpen,
    togglePlayer,
    isFloatingPlayer,
    setIsVaultChatOpen,
    setVaultChatMode,
  } = useVideoCuratorStore()

  const { isDark } = useTheme()
  const synthesizeMutation = useSynthesizeVideoMutation()

  const isSynthesizing = status === 'PROCESSING' || synthesizeMutation.isPending
  const detectedVideoId = extractVideoId(videoUrl.trim())
  const activeVideoId = activeDraft?.video_id || detectedVideoId

  const modes: { id: SummaryMode; label: string; desc: string; icon: React.ReactNode }[] = [
    {
      id: 'cheatsheet',
      label: 'Cheat-Sheet',
      desc: 'Concise & to-the-point',
      icon: <Zap className="w-3.5 h-3.5" />,
    },
    {
      id: 'deepdive',
      label: 'Deep Dive',
      desc: 'Comprehensive & mental model',
      icon: <BookOpen className="w-3.5 h-3.5" />,
    },
    {
      id: 'code_action',
      label: 'Code & Action',
      desc: 'Syntax & practical checklist',
      icon: <Code2 className="w-3.5 h-3.5" />,
    },
  ]

  const modifiers: {
    key: 'include_timestamps' | 'include_pitfalls' | 'include_code'
    label: string
    icon: React.ReactNode
  }[] = [
    {
      key: 'include_timestamps',
      label: 'Timestamp [MM:SS]',
      icon: <Clock className="w-3 h-3" />,
    },
    {
      key: 'include_pitfalls',
      label: 'Common Pitfalls',
      icon: <AlertTriangle className="w-3 h-3" />,
    },
    {
      key: 'include_code',
      label: 'Practical Snippets',
      icon: <Code2 className="w-3 h-3" />,
    },
  ]

  const handleSynthesize = () => {
    const trimmed = videoUrl.trim()
    if (!trimmed) return

    synthesizeMutation.mutate({
      video_url: trimmed,
      config,
    })
  }

  const handleOpenAskVideo = () => {
    setVaultChatMode('video')
    setIsVaultChatOpen(true)
  }

  return (
    <section
      className={`w-full lg:w-[390px] shrink-0 border-r flex flex-col h-full min-h-0 overflow-hidden select-none transition-colors ${
        isDark
          ? 'bg-[#141419] border-[#27272a] text-[#f4f4f5]'
          : 'bg-[#ffffff] border-[#e4e4e7] text-[#18181b]'
      }`}
    >
      {/* Top Header / Title */}
      <div className={`px-5 pt-5 pb-3 border-b ${isDark ? 'border-[#27272a]' : 'border-[#f4f4f5]'}`}>
        <div className="flex items-center justify-between">
          <span className={`text-[11px] font-mono uppercase tracking-wider ${isDark ? 'text-zinc-400' : 'text-[#71717a]'}`}>
            Workspace
          </span>
          {activeVideoId && (
            <button
              type="button"
              onClick={() => togglePlayer()}
              className={`px-2.5 py-0.5 rounded-full text-[10px] font-mono font-medium border flex items-center gap-1 transition-colors cursor-pointer ${
                isPlayerOpen
                  ? isDark
                    ? 'bg-zinc-800 border-zinc-300 text-white'
                    : 'bg-zinc-100 border-zinc-900 text-zinc-900'
                  : isDark
                    ? 'bg-[#1f1f25] text-zinc-300 border-[#27272a] hover:bg-[#27272a]'
                    : 'bg-[#f4f4f5] text-[#52525b] border-[#e4e4e7] hover:bg-[#eeece7]'
              }`}
              title={isPlayerOpen ? 'Hide Video Player' : 'Show Video Player'}
            >
              <Tv className="w-3 h-3" />
              <span>{isPlayerOpen ? 'Player Active' : 'Video Player'}</span>
            </button>
          )}
        </div>
      </div>

      {/* Scrollable Control Area */}
      <div className="flex-1 overflow-y-auto px-5 py-4 space-y-5 pb-24">
        {/* Docked Embedded Video Player */}
        {!isFloatingPlayer && (
          <EmbeddedVideoCompanion
            videoId={activeVideoId}
            mode="docked"
          />
        )}

        {/* Mini Video Preview Card */}
        {detectedVideoId && (
          <div
            className={`border rounded-xl p-3 flex gap-3 items-center ${
              isDark ? 'bg-[#1a1a20] border-[#27272a]' : 'bg-[#f9f9fb] border-[#e4e4e7]'
            }`}
          >
            <div className="relative w-20 h-12 bg-black rounded-lg overflow-hidden shrink-0 shadow-xs">
              <img
                src={`https://img.youtube.com/vi/${detectedVideoId}/hqdefault.jpg`}
                alt="Thumbnail"
                className="w-full h-full object-cover"
                onError={(e) => {
                  ;(e.target as HTMLElement).style.display = 'none'
                }}
              />
            </div>
            <div className="min-w-0 flex-1">
              <div className={`flex items-center gap-1.5 text-[10px] font-mono ${isDark ? 'text-zinc-400' : 'text-[#71717a]'}`}>
                <span>ID: {detectedVideoId}</span>
              </div>
              <a
                href={`https://www.youtube.com/watch?v=${detectedVideoId}`}
                target="_blank"
                rel="noreferrer"
                className={`text-xs font-medium hover:underline flex items-center gap-1 mt-0.5 truncate ${
                  isDark ? 'text-blue-400' : 'text-[#18181b]'
                }`}
              >
                <span>Open Original Video</span>
                <ExternalLink className={`w-3 h-3 ${isDark ? 'text-blue-400' : 'text-[#71717a]'}`} />
              </a>
            </div>
          </div>
        )}

        {/* Summary Format (Pills) */}
        <div className="space-y-2">
          <div className={`text-[11px] font-mono uppercase tracking-wider ${isDark ? 'text-zinc-400' : 'text-[#71717a]'}`}>
            Summary Format
          </div>
          <div className="grid grid-cols-3 gap-1.5">
            {modes.map((mode) => {
              const isSelected = config.mode === mode.id
              return (
                <button
                  type="button"
                  key={mode.id}
                  onClick={() => setConfigMode(mode.id)}
                  disabled={isSynthesizing}
                  className={`py-2 px-2.5 rounded-full text-xs font-medium transition-all flex items-center justify-center gap-1.5 cursor-pointer text-center border ${
                    isSelected
                      ? isDark
                        ? 'bg-zinc-800 border-zinc-300 text-white font-semibold'
                        : 'bg-zinc-100 border-zinc-900 text-zinc-900 font-semibold'
                      : isDark
                        ? 'bg-transparent border-[#27272a] text-zinc-400 hover:text-white hover:border-[#3f3f46]'
                        : 'bg-transparent border-[#e4e4e7] text-[#52525b] hover:border-[#17171c] hover:text-[#18181b]'
                  }`}
                  title={mode.desc}
                >
                  {mode.icon}
                  <span className="truncate">{mode.label}</span>
                </button>
              )
            })}
          </div>
        </div>

        {/* Include Sections (Chips) */}
        <div className="space-y-2">
          <div className={`text-[11px] font-mono uppercase tracking-wider ${isDark ? 'text-zinc-400' : 'text-[#71717a]'}`}>
            Include Sections
          </div>
          <div className="flex flex-wrap gap-1.5">
            {modifiers.map((mod) => {
              const isActive = config[mod.key]
              return (
                <button
                  type="button"
                  key={mod.key}
                  onClick={() => toggleModifier(mod.key)}
                  disabled={isSynthesizing}
                  className={`py-1.5 px-3 rounded-full text-[11px] font-medium transition-all flex items-center gap-1.5 cursor-pointer border ${
                    isActive
                      ? isDark
                        ? 'bg-zinc-800 border-zinc-300 text-white font-semibold'
                        : 'bg-zinc-100 border-zinc-900 text-zinc-900 font-semibold'
                      : isDark
                        ? 'bg-[#1a1a20] text-zinc-400 border-[#27272a] hover:text-white'
                        : 'bg-white text-[#71717a] border-[#e4e4e7] hover:text-[#18181b] hover:border-[#d4d4d8]'
                  }`}
                >
                  {mod.icon}
                  <span>{mod.label}</span>
                </button>
              )
            })}

            {/* Custom Prompt Toggle Pill */}
            <button
              type="button"
              onClick={() => setCustomPromptEnabled(!customPromptEnabled)}
              disabled={isSynthesizing}
              className={`py-1.5 px-3 rounded-full text-[11px] font-medium transition-all flex items-center gap-1.5 cursor-pointer border ${
                customPromptEnabled
                  ? 'bg-[#ff7759] text-white border-[#ff7759]'
                  : isDark
                    ? 'bg-[#1a1a20] text-zinc-400 border-[#27272a] hover:text-[#ff7759]'
                    : 'bg-white text-[#71717a] border-[#e4e4e7] hover:text-[#ff7759] hover:border-[#ffad9b]'
              }`}
            >
              <Plus className="w-3 h-3" />
              <span>Custom Prompt...</span>
            </button>
          </div>

          {/* Expandable Custom Prompt Input */}
          {customPromptEnabled && (
            <div className="pt-1">
              <input
                type="text"
                placeholder="Add custom instructions (e.g., focus on microservices architecture)..."
                value={config.custom_prompt || ''}
                onChange={(e) => setCustomPrompt(e.target.value)}
                disabled={isSynthesizing}
                className={`w-full px-3 py-2 border rounded-lg text-xs placeholder-[#a1a1aa] focus:outline-none ${
                  isDark
                    ? 'bg-[#1a1a20] border-[#ff7759] text-white'
                    : 'bg-[#f9f9fb] border-[#ffad9b] text-[#18181b] focus:border-[#ff7759]'
                }`}
              />
            </div>
          )}
        </div>

        {/* Primary Action Button */}
        <div className="space-y-2.5">
          <button
            type="button"
            onClick={handleSynthesize}
            disabled={isSynthesizing || !videoUrl.trim()}
            className={`w-full py-3 px-6 rounded-full font-medium text-xs flex items-center justify-center gap-2 transition-all cursor-pointer shadow-xs disabled:opacity-40 disabled:cursor-not-allowed ${
              isSynthesizing
                ? 'bg-[#71717a] text-white cursor-wait'
                : isDark
                  ? 'bg-white hover:bg-zinc-200 text-black font-semibold'
                  : 'bg-zinc-900 hover:bg-black text-white'
            }`}
          >
            {isSynthesizing ? (
              <>
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                <span>Generating Notes...</span>
              </>
            ) : (
              <>
                <Sparkles className="w-3.5 h-3.5" />
                <span>Generate Notes</span>
              </>
            )}
          </button>

          {activeVideoId && (
            <button
              type="button"
              onClick={handleOpenAskVideo}
              className={`w-full py-2.5 px-4 rounded-full text-xs font-medium border flex items-center justify-center gap-2 transition-colors cursor-pointer ${
                isDark
                  ? 'bg-[#1a1a20] border-[#27272a] text-zinc-300 hover:text-white hover:border-[#3f3f46]'
                  : 'bg-white border-[#e4e4e7] text-zinc-700 hover:text-zinc-900 hover:border-zinc-400'
              }`}
            >
              <MessageSquare className="w-3.5 h-3.5 text-emerald-500" />
              <span>Ask Video Assistant</span>
            </button>
          )}
        </div>
      </div>
    </section>
  )
}
