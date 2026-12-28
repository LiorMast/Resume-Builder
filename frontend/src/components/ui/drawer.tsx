import { Drawer as Base } from '@base-ui/react/drawer'
import { XIcon } from 'lucide-react'
import { memo } from 'react'
import { cn } from '@/lib/utils'

export interface DrawerProps {
  open?: boolean
  /** `details.cancel()` keeps it open. */
  onOpenChange?: (open: boolean, details: Base.Root.ChangeEventDetails) => void
  /** The button that opens it. */
  trigger?: React.ReactElement
  title: React.ReactNode
  description?: React.ReactNode
  /** Stays below the content while that scrolls. */
  footer?: React.ReactNode
  /** The content brings its own space around it. */
  flush?: boolean
  /** Covers the lower part of the page only and leaves the rest usable: a tap there doesn't close it. */
  beside?: boolean
  children: React.ReactNode
}

const MOTION = 'duration-300 ease-[cubic-bezier(0.32,0.72,0,1)] data-swiping:duration-0 data-ending-style:duration-[calc(var(--drawer-swipe-strength,1)*300ms)]'

/** Whether a dialog opened from the drawer takes this Escape or Back press, so that the drawer stays. */
function takenByDialog({ reason, event }: Base.Root.ChangeEventDetails) {
  if (reason === 'escape-key') return event.defaultPrevented
  if (reason !== 'close-watcher' || !document.querySelector('[data-slot="dialog-content"][data-state="open"]')) return false
  // Dialogs know Escape but not Android's Back.
  return !document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', cancelable: true }))
}

/** What a drawer shows. Once it is closed this no longer changes, so it slides away with what it held. */
const Body = memo(function Body({ title, description, footer, flush, children }: DrawerProps) {
  return (
    <>
      <header className="shrink-0 touch-none px-4 pt-2 pb-2 select-none">
        <div aria-hidden className="bg-input mx-auto h-1 w-9 rounded-full" />
        <div className="flex min-h-10 items-center gap-2">
          <Base.Title className="min-w-0 flex-1 font-semibold" dir="auto">{title}</Base.Title>
          <Base.Close aria-label="Close" className="text-muted-foreground -mr-2 grid size-10 shrink-0 place-items-center rounded-full"><XIcon className="size-5" /></Base.Close>
        </div>
        {description && <Base.Description render={<div />} className="text-muted-foreground text-[13px]">{description}</Base.Description>}
      </header>
      <Base.Content className={cn('min-h-0 flex-1 overflow-y-auto overscroll-contain', !flush && 'px-4 pt-1 pb-4', !footer && 'pb-[calc(1rem+env(safe-area-inset-bottom))]')}>
        {children}
      </Base.Content>
      {footer && <footer className="bg-background shrink-0 border-t px-4 pt-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))] has-[>div:empty]:hidden">{footer}</footer>}
    </>
  )
}, (_, next) => next.open === false)

/** A panel from the bottom of the screen, for phones: swipe it down, press Back or tap beside it to close it. Drawers
 *  opened from within one stack on top of it. On the PC the same content goes in a popover (Flyout) or a side panel
 *  (DetailDrawer). */
export function Drawer(props: DrawerProps) {
  const { open, onOpenChange, trigger, beside } = props
  const change = (next: boolean, details: Base.Root.ChangeEventDetails) => {
    if (!next && takenByDialog(details)) details.cancel()
    else onOpenChange?.(next, details)
  }
  return (
    <Base.Root open={open} onOpenChange={change} modal={!beside} disablePointerDismissal={beside}>
      {trigger && <Base.Trigger render={trigger} />}
      <Base.VirtualKeyboardProvider>
        <Base.Portal>
          {!beside && (
            <Base.Backdrop forceRender className={cn(MOTION, 'fixed inset-0 z-50 min-h-dvh bg-black/50 opacity-[calc(1-var(--drawer-swipe-progress,0))] transition-opacity data-ending-style:opacity-0 data-starting-style:opacity-0')} />
          )}
          <Base.Viewport className="pointer-events-none fixed inset-0 z-50 flex items-end">
            {/* The strip below the screen's edge shows when it is pulled up. */}
            <Base.Popup data-slot="drawer" className={cn(MOTION, 'bg-background text-foreground pointer-events-auto relative flex w-full flex-col rounded-t-2xl border-t shadow-[0_-8px_30px_rgb(0_0_0/0.18)] outline-none will-change-transform',
              'translate-y-(--drawer-swipe-movement-y) transition-transform data-ending-style:translate-y-[calc(100%+2px)] data-starting-style:translate-y-[calc(100%+2px)]',
              'after:bg-background after:absolute after:inset-x-0 after:top-full after:h-12',
              'max-h-[calc(100dvh-2.5rem)] pb-(--drawer-keyboard-inset,0px)', beside && 'h-[calc(60svh+0.4*var(--drawer-keyboard-inset,0px))]')}>
              <Body {...props} />
            </Base.Popup>
          </Base.Viewport>
        </Base.Portal>
      </Base.VirtualKeyboardProvider>
    </Base.Root>
  )
}
