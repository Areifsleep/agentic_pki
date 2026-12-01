import {
  Home,
  Sparkles,
  Layers,
  Target,
  BookOpen,
  History,
  Settings,
} from 'lucide-react'
import { useVideoCuratorStore } from '../hooks/useVideoCuratorStore'
import { useTheme } from '../hooks/useTheme'
import type { ActiveStage } from '../types'

interface MinimalistRailProps {
  backendOnline: boolean | null
}

export function MinimalistRail({ backendOnline }: MinimalistRailProps) {
  const { activeStage, setActiveStage } = useVideoCuratorStore()
  const { isDark } = useTheme()

  const navItems: {
    id: ActiveStage
    label: string
    icon: typeof Home
  }[] = [
    { id: 'home', label: 'Home', icon: Home },
    { id: 'curate', label: 'Workspace', icon: Sparkles },
    { id: 'vault', label: 'Vault', icon: Layers },
    { id: 'focus', label: 'Focus', icon: Target },
    { id: 'library', label: 'Library', icon: BookOpen },
    { id: 'history', label: 'History', icon: History },
    { id: 'settings', label: 'Settings', icon: Settings },
  ]

  const isItemActive = (id: ActiveStage) => {
    if (id === 'home') {
      return activeStage === 'home' || activeStage === 'radar'
    }
    return activeStage === id
  }

  return (
    <aside
      className={`w-14 shrink-0 border-r flex flex-col items-center justify-between py-3 px-1.5 select-none z-20 transition-colors ${
        isDark
          ? 'bg-[#0d0d11] border-[#27272a]'
          : 'bg-white border-slate-200/80'
      }`}
    >
      {/* Icon-Only Navigation Items with Hover Tooltips */}
      <nav className="flex flex-col items-center gap-1.5 w-full">
        {navItems.map((item) => {
          const Icon = item.icon
          const active = isItemActive(item.id)

          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setActiveStage(item.id)}
              title={item.label}
              aria-label={item.label}
              className={`w-10 h-10 rounded-xl flex items-center justify-center transition-all cursor-pointer group relative ${
                active
                  ? isDark
                    ? 'bg-[#1f1f23] text-white shadow-xs'
                    : 'bg-slate-100 text-zinc-900 shadow-xs'
                  : isDark
                    ? 'text-[#71717a] hover:text-[#f4f4f5] hover:bg-[#18181b]'
                    : 'text-zinc-500 hover:text-zinc-900 hover:bg-slate-100/70'
              }`}
            >
              <Icon className="w-4.5 h-4.5 transition-transform group-hover:scale-105" />
              {item.id === 'curate' && (
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 absolute top-2 right-2" />
              )}

              {/* Crisp Hover Tooltip */}
              <span
                className={`pointer-events-none absolute left-12 px-2.5 py-1 rounded-md text-[11px] font-medium whitespace-nowrap opacity-0 group-hover:opacity-100 transition-opacity shadow-md border z-50 ${
                  isDark
                    ? 'bg-[#1f1f25] border-[#27272a] text-white'
                    : 'bg-zinc-900 border-zinc-800 text-white'
                }`}
              >
                {item.label}
              </span>
            </button>
          )
        })}
      </nav>

      {/* Bottom Engine Status Dot */}
      <div className="flex flex-col items-center pt-3 border-t border-inherit w-full">
        <div
          className={`w-2 h-2 rounded-full transition-all ${
            backendOnline
              ? 'bg-emerald-500 shadow-[0_0_8px_rgba(16,185,129,0.5)]'
              : 'bg-rose-500'
          }`}
          title={backendOnline ? 'StudyTube Engine Online' : 'StudyTube Engine Offline'}
        />
      </div>
    </aside>
  )
}
