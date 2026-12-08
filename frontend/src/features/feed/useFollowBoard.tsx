import { useState } from 'react'
import { api } from '@/api/client'
import type { BoardSuggestion } from '@/api/types'
import { FollowBoardDialog } from './FollowBoardDialog'

/** Offers to follow the job board a pasted link comes from. `offer(url, company)` asks the server which board that is;
 * when the feed does not follow it yet, `dialog` shows it, prefilled, asking for what the link did not say. */
export function useFollowBoard() {
  const [suggestion, setSuggestion] = useState<BoardSuggestion | null>(null)
  const offer = (url: string, company = '') => {
    if (!url.trim()) return
    // A side offer: when the board cannot be worked out, nothing is shown.
    api<{ suggestion: BoardSuggestion | null }>('/feed/boards/suggest', { json: { url, company } })
      .then((r) => r.suggestion && setSuggestion(r.suggestion))
      .catch(() => {})
  }
  const dialog = suggestion && <FollowBoardDialog key={suggestion.key} suggestion={suggestion} onClose={() => setSuggestion(null)} />
  return { offer, dialog }
}
