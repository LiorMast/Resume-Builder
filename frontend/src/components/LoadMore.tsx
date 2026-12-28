import { Loader2 } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { Button } from '@/components/ui/button'

interface Props {
  loading: boolean
  /** The last try failed: wait to be pressed. */
  failed?: boolean
  onMore: () => void
  children: React.ReactNode
}

/** The button at the end of a list that goes on. It presses itself when it is about to scroll into view. */
export function LoadMore({ loading, failed, onMore, children }: Props) {
  const ref = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (loading || failed || typeof IntersectionObserver === 'undefined') return
    const near = new IntersectionObserver(([e]) => { if (e.isIntersecting) onMore() }, { rootMargin: '800px' })
    near.observe(ref.current!)
    return () => near.disconnect()
  }, [loading, failed, onMore])
  return (
    <Button ref={ref} variant="outline" className="bg-card w-full" disabled={loading} onClick={() => onMore()}>
      {loading && <Loader2 className="animate-spin" />}{children}
    </Button>
  )
}
