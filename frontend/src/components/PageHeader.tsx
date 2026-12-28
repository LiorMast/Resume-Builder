import { PhoneBar } from '@/components/PhoneBar'
import { usePhone } from '@/lib/usePhone'

interface Props {
  title: React.ReactNode
  description?: React.ReactNode
  /** Whether what the page holds is saved, and the like. */
  status?: React.ReactNode
  /** Buttons for now and then: with the others on the PC, behind ⋮ on a phone. */
  more?: React.ReactNode
  /** The main buttons. */
  actions?: React.ReactNode
  /** On a phone: the page the back arrow goes to. */
  back?: string
}

/** A page's title, a line on what it is for, and its actions on the right; on a phone a slim bar without the line. */
export function PageHeader({ title, description, status, more, actions, back }: Props) {
  if (usePhone()) return <PhoneBar title={title} back={back} more={more}>{status}{actions}</PhoneBar>
  return (
    <header className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="text-muted-foreground mt-0.5">{description}</p>}
      </div>
      {(status || more || actions) && <div className="flex flex-wrap items-center gap-2">{status}{more}{actions}</div>}
    </header>
  )
}
