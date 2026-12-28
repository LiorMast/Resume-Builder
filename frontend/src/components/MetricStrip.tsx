/** A few numbers in one quiet row. */
export function MetricStrip({ items }: { items: { label: string; value: number | string; tone?: 'bad' | 'ok' }[] }) {
  return (
    <dl className="mb-5 flex flex-wrap gap-x-8 gap-y-2 max-md:mb-3 max-md:gap-x-4 max-md:gap-y-0.5 max-md:text-[13px]">
      {items.map((m) => (
        <div key={m.label} className="flex items-baseline gap-2 max-md:gap-1">
          <dt className="text-muted-foreground order-2">{m.label}</dt>
          <dd className={`order-1 text-2xl font-semibold tabular-nums max-md:text-[15px] ${m.tone === 'bad' ? 'text-bad' : m.tone === 'ok' ? 'text-ok' : ''}`}>
            {typeof m.value === 'number' ? m.value.toLocaleString() : m.value}
          </dd>
        </div>
      ))}
    </dl>
  )
}
