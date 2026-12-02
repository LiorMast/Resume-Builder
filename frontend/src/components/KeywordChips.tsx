import { cn } from '@/lib/utils'

interface Props {
  keywords: string[]
  tone?: 'matched' | 'gap' | 'plain'
  onHover?: (keyword: string | null) => void
  onClick?: (keyword: string) => void
  active?: string | null
}

/** Keywords as small chips. Matched ones are neutral, gaps are red; hover and click are optional. */
export function KeywordChips({ keywords, tone = 'plain', onHover, onClick, active }: Props) {
  if (!keywords.length) return null
  const Tag = onClick ? 'button' : 'span'
  return (
    <div className="flex flex-wrap gap-1">
      {keywords.map((k) => (
        <Tag
          key={k}
          type={onClick ? 'button' : undefined}
          onMouseEnter={onHover && (() => onHover(k))}
          onMouseLeave={onHover && (() => onHover(null))}
          onFocus={onHover && (() => onHover(k))}
          onBlur={onHover && (() => onHover(null))}
          onClick={onClick && (() => onClick(k))}
          className={cn(
            'rounded-md px-1.5 py-0.5 text-xs ring-1 ring-inset transition-colors',
            tone === 'gap' ? 'bg-bad/8 text-bad ring-bad/30' : 'bg-card text-foreground ring-border',
            onClick && 'cursor-pointer hover:ring-foreground/40 focus-visible:outline-2',
            active === k && 'bg-mark text-[#1a1a1a] ring-transparent',
          )}
        >
          {k}
        </Tag>
      ))}
    </div>
  )
}
