/** What an empty page says, and the one thing to do next. */
export function EmptyState({ title, children, action }: { title: string; children?: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="mx-auto max-w-md py-16 text-center">
      <h2 className="text-lg font-semibold">{title}</h2>
      {children && <div className="text-muted-foreground mt-1">{children}</div>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}
