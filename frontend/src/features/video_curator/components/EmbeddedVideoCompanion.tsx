import { useEffect, useRef, useState } from 'react'
import {
  Minimize2,
  X,
  ExternalLink,
  Clock,
  Layers,
  AlertCircle,
} from 'lucide-react'
import { useVideoCuratorStore } from '../hooks/useVideoCuratorStore'
import { extractVideoId } from '@/lib/utils'

interface EmbeddedVideoCompanionProps {
  videoId?: string | null
  mode?: 'docked' | 'floating'
}

export function EmbeddedVideoCompanion({
  videoId,
  mode = 'docked',
}: EmbeddedVideoCompanionProps) {
  const {
    isPlayerOpen,
    togglePlayer,
    isFloatingPlayer,
    setIsFloatingPlayer,
    playerSeekSeconds,
    playerActionCounter,
    activeDraft,
    videoUrl,
  } = useVideoCuratorStore()

  const iframeRef = useRef<HTMLIFrameElement>(null)
  const [lastSoughtTime, setLastSoughtTime] = useState<number | null>(null)

  const effectiveVideoId =
    videoId ||
    activeDraft?.video_id ||
    (videoUrl ? extractVideoId(videoUrl) : null)

  // Listen to seekTo commands and trigger postMessage to YouTube iframe
  useEffect(() => {
    if (playerSeekSeconds === null || !iframeRef.current?.contentWindow) return

    setLastSoughtTime(playerSeekSeconds)

    const seekPayload = JSON.stringify({
      event: 'command',
      func: 'seekTo',
      args: [playerSeekSeconds, true],
    })

    const playPayload = JSON.stringify({
      event: 'command',
      func: 'playVideo',
      args: [],
    })

    try {
      iframeRef.current.contentWindow.postMessage(seekPayload, '*')
      iframeRef.current.contentWindow.postMessage(playPayload, '*')
    } catch {
      // Ignore cross-origin postMessage warnings
    }
  }, [playerSeekSeconds, playerActionCounter])

  const isFloating = isFloatingPlayer || mode === 'floating'

  if (!effectiveVideoId) {
    return null
  }

  if (isFloating && !isPlayerOpen) {
    return null
  }

  // Compact thumbnail bar when collapsed in docked mode
  if (!isFloating && !isPlayerOpen) {
    return (
      <div className="w-full bg-slate-50/80 dark:bg-[#1a1a20] border border-slate-200/80 dark:border-[#27272a] rounded-xl p-2.5 flex items-center gap-3">
        <button
          type="button"
          onClick={() => togglePlayer(true)}
          className="relative w-16 h-10 bg-black rounded-lg overflow-hidden shrink-0 shadow-xs cursor-pointer group"
          title="Expand Video Player"
        >
          <img
            src={`https://img.youtube.com/vi/${effectiveVideoId}/hqdefault.jpg`}
            alt="Video thumbnail"
            className="w-full h-full object-cover group-hover:scale-105 transition-transform"
          />
          <div className="absolute inset-0 bg-black/30 flex items-center justify-center">
            <span className="w-5 h-5 rounded-full bg-white/90 text-black flex items-center justify-center text-[9px] font-bold">
              ▶
            </span>
          </div>
        </button>
        <div className="min-w-0 flex-1">
          <div className="text-[10px] font-mono text-zinc-500 dark:text-zinc-400">
            ID: {effectiveVideoId}
          </div>
          <div className="flex items-center gap-2 mt-0.5">
            <button
              type="button"
              onClick={() => togglePlayer(true)}
              className="text-xs font-medium text-zinc-900 dark:text-white hover:underline cursor-pointer"
            >
              Show Player
            </button>
            <span className="text-zinc-300 dark:text-zinc-600">•</span>
            <a
              href={`https://www.youtube.com/watch?v=${effectiveVideoId}`}
              target="_blank"
              rel="noreferrer"
              className="text-xs text-zinc-500 dark:text-zinc-400 hover:underline flex items-center gap-1"
            >
              <span>YouTube</span>
              <ExternalLink className="w-2.5 h-2.5" />
            </a>
          </div>
        </div>
      </div>
    )
  }

  // Format seconds to MM:SS
  const formatSec = (totalSec: number) => {
    const m = Math.floor(totalSec / 60)
    const s = Math.floor(totalSec % 60)
    return `${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`
  }

  return (
    <div
      className={
        isFloating
          ? 'fixed bottom-5 right-5 z-50 w-80 md:w-96 bg-[#17171c] text-white rounded-2xl shadow-2xl border border-[#27272a] overflow-hidden transition-all'
          : 'w-full bg-[#ffffff] dark:bg-[#141419] border border-slate-200/80 dark:border-[#27272a] rounded-xl overflow-hidden shadow-xs transition-all'
      }
    >
      {/* Companion Header */}
      <div
        className={`px-3 py-2 flex items-center justify-between text-xs border-b ${
          isFloating
            ? 'bg-[#1c1c22] border-[#2e2e36] text-[#e4e4e7]'
            : 'bg-[#fafafa] dark:bg-[#181820] border-[#e4e4e7] dark:border-[#27272a] text-[#52525b] dark:text-[#a1a1aa]'
        }`}
      >
        <div className="flex items-center gap-1.5 font-mono text-[11px] font-medium truncate">
          <span className="w-2 h-2 rounded-full bg-[#10b981] animate-pulse shrink-0" />
          <span className="truncate">Active Video Player</span>
          {lastSoughtTime !== null && (
            <span
              className={`inline-flex items-center gap-0.5 px-1.5 py-0.2 rounded-md font-mono text-[10px] ${
                isFloating
                  ? 'bg-[#27272a] text-[#a1a1aa]'
                  : 'bg-[#edfce9] text-[#003c33] border border-[#b2e5aa]'
              }`}
            >
              <Clock className="w-2.5 h-2.5" />
              {formatSec(lastSoughtTime)}
            </span>
          )}
        </div>

        <div className="flex items-center gap-1">
          {/* Mode Switcher: Docked <-> Floating PiP */}
          <button
            type="button"
            onClick={() => setIsFloatingPlayer(!isFloatingPlayer)}
            className="p-1 rounded hover:bg-black/10 dark:hover:bg-white/10 transition-colors cursor-pointer"
            title={isFloating ? 'Pin to Left Panel' : 'Pop out Floating PiP'}
          >
            {isFloating ? (
              <Minimize2 className="w-3.5 h-3.5" />
            ) : (
              <Layers className="w-3.5 h-3.5" />
            )}
          </button>

          {/* External Link */}
          <a
            href={`https://www.youtube.com/watch?v=${effectiveVideoId}${
              lastSoughtTime ? `&t=${lastSoughtTime}s` : ''
            }`}
            target="_blank"
            rel="noreferrer"
            className="p-1 rounded hover:bg-black/10 dark:hover:bg-white/10 transition-colors"
            title="Open on YouTube"
          >
            <ExternalLink className="w-3.5 h-3.5" />
          </a>

          {/* Collapse / Close Player */}
          <button
            type="button"
            onClick={() => togglePlayer(false)}
            className="p-1 rounded hover:bg-black/10 dark:hover:bg-white/10 transition-colors cursor-pointer"
            title={isFloating ? 'Close Player' : 'Collapse to Thumbnail'}
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* 16:9 Responsive Video Frame */}
      <div className="relative w-full aspect-video bg-black">
        <iframe
          ref={iframeRef}
          src={`https://www.youtube.com/embed/${effectiveVideoId}?autoplay=0&enablejsapi=1&rel=0`}
          title="YouTube Video Player"
          allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
          allowFullScreen
          className="w-full h-full border-0"
        />
      </div>

      {/* Direct YouTube Fallback helper in case creator disabled embeds */}
      <div className="px-3 py-1.5 bg-slate-50 dark:bg-[#121216] border-t border-slate-200/60 dark:border-[#27272a] flex items-center justify-between text-[10px] text-zinc-500">
        <span className="flex items-center gap-1">
          <AlertCircle className="w-3 h-3 text-zinc-400" />
          Embed restricted?
        </span>
        <a
          href={`https://www.youtube.com/watch?v=${effectiveVideoId}`}
          target="_blank"
          rel="noreferrer"
          className="text-emerald-600 dark:text-emerald-500 hover:underline font-medium flex items-center gap-0.5"
        >
          <span>Open Original Video</span>
          <ExternalLink className="w-2.5 h-2.5" />
        </a>
      </div>
    </div>
  )
}
