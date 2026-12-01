import { type ClassValue, clsx } from 'clsx'
import { twMerge } from 'tailwind-merge'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

const YOUTUBE_URL_REGEX =
  /(?:https?:\/\/)?(?:www\.)?(?:m\.)?(?:youtube\.com\/(?:watch\?(?:.*&)?v=|embed\/|v\/|shorts\/)|youtu\.be\/)([a-zA-Z0-9_-]{11})/
const RAW_ID_REGEX = /^[a-zA-Z0-9_-]{11}$/

export function extractVideoId(urlOrId: string): string | null {
  if (!urlOrId || typeof urlOrId !== 'string') return null
  const cleaned = urlOrId.trim()
  if (RAW_ID_REGEX.test(cleaned)) {
    return cleaned
  }
  const match = cleaned.match(YOUTUBE_URL_REGEX)
  return match ? match[1] : null
}

export function parseTimestampToSeconds(ts: string): number {
  if (!ts) return 0
  const cleaned = ts.replaceAll('[', '').replaceAll(']', '').trim()
  const parts = cleaned.split(':').map((p) => Number.parseInt(p, 10))
  if (parts.some(Number.isNaN)) return 0
  if (parts.length === 2) {
    return parts[0] * 60 + parts[1]
  }
  if (parts.length === 3) {
    return parts[0] * 3600 + parts[1] * 60 + parts[2]
  }
  return 0
}

export interface WatchHistoryPayload {
  title: string
  videoUrl: string
  videoId?: string
  channel?: string
  duration?: string
  category?: string
  resumeTime?: string
  notesCount?: number
}

export function saveWatchHistoryItem(item: WatchHistoryPayload) {
  if (typeof window === 'undefined') return
  try {
    const raw = localStorage.getItem('studytube_watch_history')
    let list: any[] = raw ? JSON.parse(raw) : []
    const vidId = item.videoId || extractVideoId(item.videoUrl) || ''
    const now = Date.now()
    const newItem = {
      id: `hist-${vidId || now}`,
      title: item.title || 'Untitled Lecture',
      channel: item.channel || 'Curated Study Track',
      views: 'Active Study',
      watchedAgo: 'Just now',
      duration: item.duration || 'Session',
      matchBadge: 'Studied',
      thumbnail: vidId
        ? `https://img.youtube.com/vi/${vidId}/hqdefault.jpg`
        : 'https://images.unsplash.com/photo-1555066931-4365d14bab8c?w=640',
      retention: 'Retention: 95% Cognitive Alignment',
      flashcardBadge: 'Study Active',
      resumeTime: item.resumeTime,
      notesCount: item.notesCount || 1,
      timeline: 'today',
      category: item.category || 'General',
      videoUrl: item.videoUrl,
      videoId: vidId,
      timestamp: now,
    }

    list = list.filter((x) => (vidId ? x.videoId !== vidId : true) && x.videoUrl !== item.videoUrl)
    list.unshift(newItem)
    if (list.length > 50) list = list.slice(0, 50)
    localStorage.setItem('studytube_watch_history', JSON.stringify(list))
    window.dispatchEvent(new Event('studytube_history_updated'))
  } catch {
    // Ignore local storage error
  }
}

/**
 * Masks full OS filesystem paths to display only a clean vault-relative path
 * (e.g., "Agentic Curator / Backend / note").
 */
export function formatRelativeVaultPath(filePath: string, vaultPath?: string): string {
  if (!filePath) return ''
  let rel = filePath.replaceAll('\\', '/').trim()

  if (vaultPath) {
    const normVault = vaultPath.replaceAll('\\', '/').replace(/\/+$/, '')
    if (normVault && rel.startsWith(normVault)) {
      rel = rel.slice(normVault.length).replace(/^\/+/, '')
    }
  }

  // Fallback: strip OS prefix up to common vault folder markers
  const markerMatch = rel.match(/(?:^|\/)(?:Obsidian Vault|my_vault)\/(.+)$/i)
  if (markerMatch) {
    rel = markerMatch[1]
  } else if (rel.startsWith('/')) {
    // If still an absolute path, show only the last 2-3 segments
    const parts = rel.split('/').filter(Boolean)
    rel = parts.slice(-3).join('/')
  }

  return rel.replace(/\.md$/i, '').split('/').filter(Boolean).join(' / ')
}

/**
 * Strips trailing raw timestamps (e.g. "20261201 110348", "20261201_110348")
 * from note titles or filenames.
 */
export function cleanNoteTitle(rawTitle: string): string {
  if (!rawTitle) return ''
  return rawTitle
    .replace(/\.md$/i, '')
    .replace(/[\s_-]+\d{8}(?:[\s_-]+\d{6})?$/g, '')
    .trim()
}

/**
 * Extracts structured metadata (sourceUrl, topics/wikilinks) from markdown body
 * and strips those raw metadata lines from the body so they render in a clean card.
 */
export function extractNoteMetadata(
  rawBody: string,
  frontmatter?: Record<string, string> | null
): {
  sourceUrl: string | null
  topics: { label: string; target: string }[]
  bodyWithoutMeta: string
} {
  let sourceUrl = frontmatter?.source || null
  const topics: { label: string; target: string }[] = []
  const seenTopics = new Set<string>()

  const addTopic = (target: string, label?: string) => {
    const cleanTarget = target.trim()
    const cleanLabel = (label || cleanTarget).trim()
    if (!cleanLabel || seenTopics.has(cleanLabel.toLowerCase())) return
    seenTopics.add(cleanLabel.toLowerCase())
    topics.push({ label: cleanLabel, target: cleanTarget })
  }

  // Parse frontmatter tags if present (e.g., "[fastapi, python]")
  if (frontmatter?.tags) {
    const rawTags = frontmatter.tags.replace(/^\[|\]$/g, '').split(',')
    for (const t of rawTags) {
      const cleaned = t.trim().replace(/^['"]|['"]$/g, '')
      if (cleaned) addTopic(cleaned)
    }
  }

  const normalized = (rawBody || '').replace(/\\r\\n/g, '\n').replace(/\\n/g, '\n')
  const lines = normalized.split('\n')
  const keptLines: string[] = []

  for (const line of lines) {
    const trimmed = line.trim()
    const plain = trimmed.replace(/^[-*]\s*/, '').replace(/\*\*/g, '')

    // Match Source Video / Sumber Video
    if (/^(?:Source Video|Sumber Video)\s*:/i.test(plain)) {
      const urlMatch = trimmed.match(/https?:\/\/[^\s)>\]]+/i)
      if (urlMatch && !sourceUrl) {
        sourceUrl = urlMatch[0]
      }
      continue
    }

    // Match ID Video / Video ID
    if (/^(?:ID Video|Video ID)\s*:/i.test(plain)) {
      continue
    }

    // Match Topics / Topik / Pilar Topik
    if (/^(?:Topics|Topik|Pilar Topik)\s*:/i.test(plain)) {
      // Extract [[Target|Alias]] or [[Target]]
      const wikiRegex = /\[\[([^\]|]+)(?:\|([^\]]+))?\]\]/g
      let m: RegExpExecArray | null
      let foundWiki = false
      while ((m = wikiRegex.exec(trimmed)) !== null) {
        foundWiki = true
        addTopic(m[1], m[2] || m[1])
      }
      if (!foundWiki) {
        const afterColon = plain.replace(/^(?:Topics|Topik|Pilar Topik)\s*:/i, '').trim()
        for (const part of afterColon.split(',')) {
          const cleaned = part.trim().replace(/^#/, '')
          if (cleaned) addTopic(cleaned)
        }
      }
      continue
    }

    keptLines.push(line)
  }

  return {
    sourceUrl,
    topics,
    bodyWithoutMeta: keptLines.join('\n').trim(),
  }
}

/**
 * Sanitizes raw backend markdown before rendering:
 * 1. Converts literal escaped "\n" into real newlines and trims.
 * 2. Strips duplicate leading H1 or slugified filename+timestamp lines.
 * 3. Normalizes Indonesian metadata labels ("Sumber Video:", "Topik:").
 * 4. Converts Obsidian [[Target|Alias]] and [[Target]] wikilinks into #wikilink- links.
 */
export function sanitizeNoteMarkdown(rawBody: string, title?: string): string {
  if (!rawBody) return ''

  let text = rawBody.replace(/\\r\\n/g, '\n').replace(/\\n/g, '\n').trim()

  const lines = text.split('\n')
  // Drop leading empty lines
  while (lines.length > 0 && !lines[0].trim()) {
    lines.shift()
  }

  if (lines.length > 0) {
    const first = lines[0].trim()
    const isLeadingH1 = /^#\s+/.test(first)
    const isSlugTimestamp =
      /^[a-zA-Z0-9_-]+(?:[\s_-]+[a-zA-Z0-9_-]+)*[\s_-]+\d{8}(?:[\s_-]+\d{6})?$/.test(first)
    const normFirst = first.replace(/^#+\s*/, '').toLowerCase().replace(/[^a-z0-9]/g, '')
    const normTitle = (title || '').toLowerCase().replace(/[^a-z0-9]/g, '')

    if (isLeadingH1 || isSlugTimestamp || (normTitle && normFirst === normTitle)) {
      lines.shift()
    }
  }

  text = lines.join('\n').trim()

  // Normalize legacy Indonesian metadata prefixes
  text = text
    .replace(/^(\*\*|-\s*\*\*)?Sumber Video(\*\*)?:/gim, '$1Source Video$2:')
    .replace(/^(\*\*|-\s*\*\*)?Topik(\*\*)?:/gim, '$1Topics$2:')

  // Convert Obsidian wikilinks [[Target|Alias]] or [[Target]] into markdown links
  text = text.replace(/\[\[([^\]|]+)\|([^\]]+)\]\]/g, (_m, target: string, alias: string) => {
    return `[${alias.trim()}](#wikilink-${encodeURIComponent(target.trim())})`
  })
  text = text.replace(/\[\[([^\]]+)\]\]/g, (_m, target: string) => {
    const clean = target.trim()
    return `[${clean}](#wikilink-${encodeURIComponent(clean)})`
  })

  return text
}
