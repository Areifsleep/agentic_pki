import React, { useMemo } from 'react'
import {
  Zap,
  BookOpen,
  Code2,
  Clock,
  AlertTriangle,
  Loader2,
  Plus,
  Sparkles,
  Play,
  ListOrdered,
  MessageSquare,
} from 'lucide-react'
import { useVideoCuratorStore } from '../hooks/useVideoCuratorStore'
import { useTheme } from '../hooks/useTheme'
import { useSynthesizeVideoMutation } from '../hooks/useVideoCuratorMutations'
import { type SummaryMode } from '../types'
import { EmbeddedVideoCompanion } from './EmbeddedVideoCompanion'
import { extractVideoId } from '@/lib/utils'

interface VideoChapter {
  id: string
  timestamp: string
  title: string
}

function extractVideoChapters(markdown?: string): VideoChapter[] {
  if (!markdown) return []
  const cleaned = markdown.replace(/\\r\\n/g, '\n').replace(/\\n/g, '\n')
  const lines = cleaned.split('\n')
  const chapters: VideoChapter[] = []
  const seen = new Set<string>()

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i].trim()
    const tsMatch = line.match(/\[(\d{1,2}:\d{2}(?::\d{2})?)\]/)
    if (!tsMatch) continue

    const timestamp = tsMatch[1]
    // Clean markdown heading markers, bullets, bolding, and the timestamp itself
    let title = line
      .replace(/^#+\s*/, '')
      .replace(/^[-*]\s*/, '')
      .replace(/\*\*/g, '')
      .replace(/\[(\d{1,2}:\d{2}(?::\d{2})?)\]/g, '')
      .replace(/^[:\-\s]+|[:\-\s]+$/g, '')
      .trim()

    if (!title) {
      title = `Section at ${timestamp}`
    }

    const key = `${timestamp}-${title}`
    if (seen.has(key)) continue
    seen.add(key)

    chapters.push({
      id: `ch-${i}-${timestamp}`,
      timestamp,
      title,
    })
  }

  return chapters
}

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
    activeNote,
    isFloatingPlayer,
    seekToTimestamp,
    setIsVaultChatOpen,
    setVaultChatMode,
  } = useVideoCuratorStore()

  const { isDark } = useTheme()
  const synthesizeMutation = useSynthesizeVideoMutation()

  const isSynthesizing = status === 'PROCESSING' || synthesizeMutation.isPending
  const detectedVideoId = extractVideoId(videoUrl.trim())
  const activeVideoId = activeNote?.video_id || activeDraft?.video_id || detectedVideoId

  const chapters = useMemo(
    () => extractVideoChapters(activeNote?.content || activeDraft?.markdown_content),
    [activeNote?.content, activeDraft?.markdown_content]
  )

  const modes: { id: SummaryMode; label: string; desc: string; icon: React.ReactNode }[] = [
    {
      id: 'cheatsheet',
      label: 'Cheat Sheet',
      desc: 'Concise & to-the-point',
      icon: <Zap className="w-3.5 h-3.5 shrink-0" />,
    },
    {
      id: 'deepdive',
      label: 'Deep Dive',
      desc: 'Comprehensive & mental model',
      icon: <BookOpen className="w-3.5 h-3.5 shrink-0" />,
    },
    {
      id: 'code_action',
      label: 'Code & Action',
      desc: 'Syntax & practical checklist',
      icon: <Code2 className="w-3.5 h-3.5 shrink-0" />,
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
      icon: <Clock className="w-3 h-3 shrink-0" />,
    },
    {
      key: 'include_pitfalls',
      label: 'Common Pitfalls',
      icon: <AlertTriangle className="w-3 h-3 shrink-0" />,
    },
    {
      key: 'include_code',
      label: 'Practical Snippets',
      icon: <Code2 className="w-3 h-3 shrink-0" />,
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

  const handleChapterClick = (timestamp: string) => {
    seekToTimestamp(timestamp)
    window.dispatchEvent(
      new CustomEvent('studytube-scroll-timestamp', { detail: { timestamp } })
    )
  }

  return (
    <section
      className={`w-full lg:w-[340px] xl:w-[360px] shrink-0 border rounded-xl shadow-xs flex flex-col h-full min-h-0 overflow-hidden select-none transition-colors ${
        isDark
          ? 'bg-[#141419] border-[#27272a] text-[#f4f4f5]'
          : 'bg-white border-slate-200/80 text-[#18181b]'
      }`}
    >
      {/* Top Header */}
      <div className={`px-4 py-3 border-b shrink-0 ${isDark ? 'border-[#27272a]' : 'border-slate-100'}`}>
        <span className={`text-[11px] font-mono uppercase tracking-wider font-semibold ${isDark ? 'text-zinc-400' : 'text-zinc-500'}`}>
          Workspace
        </span>
      </div>

      {/* Scrollable Control Area */}
      <div className="flex-1 overflow-y-auto px-4 py-3.5 space-y-4">
        {/* Embedded 16:9 YouTube Player (collapsible to compact thumbnail bar) */}
        {!isFloatingPlayer && activeVideoId ? (
          <EmbeddedVideoCompanion videoId={activeVideoId} mode="docked" />
        ) : !activeVideoId ? (
          <div
            className={`aspect-video w-full rounded-xl border border-dashed flex flex-col items-center justify-center p-4 text-center ${
              isDark
                ? 'bg-[#1a1a20] border-[#27272a] text-zinc-500'
                : 'bg-slate-50 border-slate-200 text-zinc-400'
            }`}
          >
            <Play className="w-6 h-6 mb-1.5 opacity-60" />
            <p className="text-[11px]">Paste a YouTube link in the top bar to load a video</p>
          </div>
        ) : null}

        {/* Summary Format (Chips - no ellipsis truncation) */}
        <div className="space-y-1.5">
          <div className={`text-[11px] font-mono uppercase tracking-wider ${isDark ? 'text-zinc-400' : 'text-zinc-500'}`}>
            Summary Format
          </div>
          <div className="flex flex-wrap gap-1.5">
            {modes.map((mode) => {
              const isSelected = config.mode === mode.id
              return (
                <button
                  type="button"
                  key={mode.id}
                  onClick={() => setConfigMode(mode.id)}
                  disabled={isSynthesizing}
                  className={`py-1.5 px-3 rounded-full text-xs font-medium transition-all flex items-center gap-1.5 cursor-pointer whitespace-nowrap border ${
                    isSelected
                      ? isDark
                        ? 'bg-zinc-800 border-zinc-300 text-white font-semibold'
                        : 'bg-zinc-100 border-zinc-900 text-zinc-900 font-semibold'
                      : isDark
                        ? 'bg-transparent border-[#27272a] text-zinc-400 hover:text-white hover:border-[#3f3f46]'
                        : 'bg-transparent border-slate-200 text-zinc-600 hover:border-zinc-400 hover:text-zinc-900'
                  }`}
                  title={mode.desc}
                >
                  {mode.icon}
                  <span>{mode.label}</span>
                </button>
              )
            })}
          </div>
        </div>

        {/* Include Sections (Chips) */}
        <div className="space-y-1.5">
          <div className={`text-[11px] font-mono uppercase tracking-wider ${isDark ? 'text-zinc-400' : 'text-zinc-500'}`}>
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
                        : 'bg-white text-zinc-600 border-slate-200 hover:text-zinc-900 hover:border-slate-300'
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
                    : 'bg-white text-zinc-600 border-slate-200 hover:text-[#ff7759] hover:border-[#ffad9b]'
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
                    : 'bg-slate-50 border-[#ffad9b] text-[#18181b] focus:border-[#ff7759]'
                }`}
              />
            </div>
          )}
        </div>

        {/* Primary Action Button */}
        <div className="space-y-2">
          <button
            type="button"
            onClick={handleSynthesize}
            disabled={isSynthesizing || !videoUrl.trim()}
            className={`w-full py-2.5 px-5 rounded-full font-medium text-xs flex items-center justify-center gap-2 transition-all cursor-pointer shadow-xs disabled:opacity-40 disabled:cursor-not-allowed ${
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
              onClick={() => {
                setVaultChatMode('video')
                setIsVaultChatOpen(true)
              }}
              className={`w-full py-2 px-4 rounded-full text-xs font-medium border flex items-center justify-center gap-2 transition-colors cursor-pointer ${
                isDark
                  ? 'bg-[#1a1a20] border-[#27272a] text-zinc-300 hover:text-white hover:border-[#3f3f46]'
                  : 'bg-white border-slate-200 text-zinc-700 hover:text-zinc-900 hover:border-zinc-400'
              }`}
            >
              <MessageSquare className="w-3.5 h-3.5 text-emerald-500" />
              <span>Ask Video Assistant</span>
            </button>
          )}
        </div>

        {/* Bottom: Video Chapters / Timestamp Outline */}
        <div className={`pt-3 border-t space-y-2 ${isDark ? 'border-[#27272a]' : 'border-slate-100'}`}>
          <div className="flex items-center justify-between">
            <div className={`flex items-center gap-1.5 text-[11px] font-mono uppercase tracking-wider ${isDark ? 'text-zinc-400' : 'text-zinc-500'}`}>
              <ListOrdered className="w-3.5 h-3.5" />
              <span>Video Chapters</span>
            </div>
            {chapters.length > 0 && (
              <span className={`text-[10px] font-mono ${isDark ? 'text-zinc-500' : 'text-zinc-400'}`}>
                {chapters.length}
              </span>
            )}
          </div>

          {chapters.length === 0 ? (
            <div
              className={`py-4 px-3 rounded-xl border border-dashed text-center text-[11px] ${
                isDark
                  ? 'bg-[#1a1a20] border-[#27272a] text-zinc-500'
                  : 'bg-slate-50/70 border-slate-200 text-zinc-400'
              }`}
            >
              Timestamped chapters will appear here once notes are generated.
            </div>
          ) : (
            <div className="space-y-1 max-h-56 overflow-y-auto pr-0.5">
              {chapters.map((chapter) => (
                <button
                  key={chapter.id}
                  type="button"
                  onClick={() => handleChapterClick(chapter.timestamp)}
                  className={`w-full text-left px-2.5 py-2 rounded-lg flex items-start gap-2.5 transition-colors cursor-pointer group ${
                    isDark
                      ? 'hover:bg-[#1f1f25] text-zinc-300 hover:text-white'
                      : 'hover:bg-slate-100/80 text-zinc-700 hover:text-zinc-900'
                  }`}
                >
                  <span
                    className={`shrink-0 px-1.5 py-0.5 rounded font-mono text-[10px] font-medium flex items-center gap-1 ${
                      isDark
                        ? 'bg-[#003c33]/60 text-emerald-300 border border-emerald-500/30'
                        : 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                    }`}
                  >
                    <Play className="w-2 h-2 fill-current" />
                    {chapter.timestamp}
                  </span>
                  <span className="text-xs leading-snug line-clamp-2">
                    {chapter.title}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
    </section>
  )
}
