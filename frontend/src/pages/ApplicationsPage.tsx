import { useSearchParams } from 'react-router'
import { PageHeader } from '@/components/PageHeader'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { FieldBankTab } from '@/features/apply/FieldBankTab'
import { MacrosTab } from '@/features/apply/MacrosTab'
import { QueueTab } from '@/features/apply/QueueTab'
import { ReviewPanel } from '@/features/apply/ReviewPanel'

/** Applications the app fills and sends: what needs you, what's under way, what was sent. `?open=<id>` opens one. */
export function ApplicationsPage() {
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') ?? 'queue'
  const open = Number(params.get('open')) || null
  const change = (key: string, value: string | null) => setParams((p) => {
    if (value) p.set(key, value)
    else p.delete(key)
    return p
  }, { preventScrollReset: key === 'open' })

  const openInQueue = (id: number) => setParams((p) => {
    p.delete('tab')
    p.set('open', String(id))
    return p
  })

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader title="Applications" description="Send application on a job puts it here: filled and sent for you, stopping only where you're needed." />
      <Tabs value={tab} onValueChange={(t) => change('tab', t === 'queue' ? null : t)}>
        <TabsList>
          <TabsTrigger value="queue">Queue</TabsTrigger>
          <TabsTrigger value="bank">Field bank</TabsTrigger>
          <TabsTrigger value="macros">Site macros</TabsTrigger>
        </TabsList>
        <TabsContent value="queue" className="pt-3"><QueueTab selected={open} onOpen={(id) => change('open', String(id))} /></TabsContent>
        <TabsContent value="bank" className="pt-3"><FieldBankTab /></TabsContent>
        <TabsContent value="macros" className="pt-3"><MacrosTab onOpen={openInQueue} /></TabsContent>
      </Tabs>
      {open && <ReviewPanel id={open} onClose={() => change('open', null)} />}
    </div>
  )
}
