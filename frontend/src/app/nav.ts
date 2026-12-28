import { Briefcase, FileText, Library, Palette, Plus, Rss, Send, Settings, Settings2, Tags, User } from 'lucide-react'

/** The app's pages, as the sidebar and the phone's navigation bar list them. */
export const PAGES = {
  feed: { to: '/', label: 'Job feed', icon: Rss, end: true },
  setup: { to: '/feed/setup', label: 'Job search setup', icon: Settings2 },
  add: { to: '/add', label: 'Add a job', icon: Plus },
  jobs: { to: '/jobs', label: 'Jobs', icon: Briefcase },
  applications: { to: '/applications', label: 'Applications', icon: Send },
  resumes: { to: '/resumes', label: 'Resumes', icon: FileText },
  themes: { to: '/themes', label: 'Themes', icon: Palette },
  parts: { to: '/library/parts', label: 'Parts', icon: Library },
  keywords: { to: '/library/keywords', label: 'Keywords', icon: Tags },
  profile: { to: '/profile', label: 'Profile', icon: User },
  settings: { to: '/settings', label: 'Settings', icon: Settings },
}
