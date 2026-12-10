import { Link } from 'react-router'
import type { ApplicationStatus } from '@/api/types'
import { Pill } from '@/components/Pill'
import { STATUS_LABEL, statusTone } from '@/lib/apply'

/** An application's status, linking to it on the Applications page. */
export function ApplicationChip({ application }: { application: { id: number; status: ApplicationStatus } }) {
  return (
    <Link to={`/applications?open=${application.id}`} onClick={(e) => e.stopPropagation()} className="hover:opacity-80">
      <Pill tone={statusTone(application.status)}>{STATUS_LABEL[application.status]}</Pill>
    </Link>
  )
}
