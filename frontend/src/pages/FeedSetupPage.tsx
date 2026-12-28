import { Rss } from 'lucide-react'
import { Link } from 'react-router'
import { useFeedCompanies, useFeedProfile } from '@/api/hooks'
import { PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { CompaniesTab } from '@/features/feed/setup/CompaniesTab'
import { FiltersTab } from '@/features/feed/setup/FiltersTab'
import { RolesTab } from '@/features/feed/setup/RolesTab'

export function FeedSetupPage() {
  const { data: profile } = useFeedProfile()
  const { data: companies } = useFeedCompanies()
  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader title="Job search setup" description="Which companies the job feed fetches from, and which jobs count as yours."
        back="/" actions={<Button variant="outline" className="bg-card max-md:hidden" asChild><Link to="/"><Rss />Job feed</Link></Button>} />
      <Tabs defaultValue="roles">
        <TabsList><TabsTrigger value="roles">Roles</TabsTrigger><TabsTrigger value="filters">Filters</TabsTrigger><TabsTrigger value="companies">Companies</TabsTrigger></TabsList>
        {/* Each tab edits a copy; the key starts a fresh copy once a save comes back cleaned by the server. */}
        <TabsContent value="roles" className="pt-3">{profile && <RolesTab key={JSON.stringify(profile.roles)} profile={profile} />}</TabsContent>
        <TabsContent value="filters" className="pt-3">{profile && <FiltersTab key={JSON.stringify(profile)} profile={profile} />}</TabsContent>
        <TabsContent value="companies" className="pt-3">{companies && <CompaniesTab key={JSON.stringify(companies.companies)} data={companies} />}</TabsContent>
      </Tabs>
    </div>
  )
}
