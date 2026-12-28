/** A page's main actions on a phone, in reach of the thumb: above what is docked at the bottom, and at the bottom once
 *  that slides away. The page leaves room for it below its content (`max-md:pb-14`). */
export function PhoneActionBar({ children }: { children: React.ReactNode }) {
  return (
    <div className="bg-card m-0 bars-hidden:translate-y-[calc(var(--dock)-env(safe-area-inset-bottom))] after:bg-card fixed inset-x-0 bottom-(--dock) z-30 flex h-14 items-center gap-1.5 border-t px-3 transition-transform duration-200 after:absolute after:inset-x-0 after:top-full after:h-[env(safe-area-inset-bottom)]">
      {children}
    </div>
  )
}
