/** Buttons as full-width rows, for a drawer that lists what can be done. `onPick` runs when one was chosen, but not for one
 *  that opens something of its own, which would close with the drawer. */
export function ToolList({ children, onPick }: { children: React.ReactNode; onPick?: () => void }) {
  return (
    <div onClick={(e) => {
      const button = (e.target as HTMLElement).closest('a, button:not([aria-haspopup])')
      if (button && e.currentTarget.contains(button)) onPick?.()  // not one in a dialog that was opened from here
    }}
      className="flex flex-col gap-1 [&>a]:justify-start [&>a]:px-3 [&>button]:bg-card [&>button]:border-border [&>button]:justify-start [&>button]:border [&>button]:px-3 [&>*]:h-12! [&>*]:w-full [&>*]:text-[15px] [&>div]:items-center [&>div>*]:flex-1">
      {children}
    </div>
  )
}
