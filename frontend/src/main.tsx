import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, Navigate, RouterProvider } from 'react-router'
import { AppShell } from '@/app/AppShell'
import { Toaster } from '@/components/ui/sonner'
import { TooltipProvider } from '@/components/ui/tooltip'
import { applyTheme } from '@/lib/theme'
import { AddJobPage } from '@/pages/AddJobPage'
import { FeedPage } from '@/pages/FeedPage'
import { FeedSetupPage } from '@/pages/FeedSetupPage'
import { JobPage } from '@/pages/JobPage'
import { JobsPage } from '@/pages/JobsPage'
import { ApplicationsPage } from '@/pages/ApplicationsPage'
import { KeywordsPage } from '@/pages/KeywordsPage'
import { PartsPage } from '@/pages/PartsPage'
import { ProfilePage } from '@/pages/ProfilePage'
import { ResumesPage } from '@/pages/ResumesPage'
import { SettingsPage } from '@/pages/SettingsPage'
import { ThemeEditorPage } from '@/pages/ThemeEditorPage'
import { ThemesPage } from '@/pages/ThemesPage'
import './index.css'

applyTheme()

const queryClient = new QueryClient({ defaultOptions: { queries: { staleTime: 30_000, retry: 1 } } })

const router = createBrowserRouter([
  {
    element: <AppShell />,
    children: [
      { index: true, element: <FeedPage /> },
      { path: 'add', element: <AddJobPage /> },
      { path: 'jobs', element: <JobsPage /> },
      { path: 'jobs/:id', element: <JobPage /> },
      { path: 'applications', element: <ApplicationsPage /> },
      { path: 'feed', element: <Navigate to="/" replace /> },
      { path: 'feed/setup', element: <FeedSetupPage /> },
      { path: 'resumes', element: <ResumesPage /> },
      { path: 'themes', element: <ThemesPage /> },
      { path: 'themes/:id', element: <ThemeEditorPage /> },
      { path: 'library/parts', element: <PartsPage /> },
      { path: 'library/keywords', element: <KeywordsPage /> },
      { path: 'profile', element: <ProfilePage /> },
      { path: 'settings', element: <SettingsPage /> },
      { path: '*', element: <Navigate to="/" replace /> },
    ],
  },
])

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        <RouterProvider router={router} />
        <Toaster position="bottom-center" offset={{ bottom: 'calc(var(--dock) + 1.5rem)' }} mobileOffset={{ bottom: 'calc(var(--dock) + 4rem)' }} />
      </TooltipProvider>
    </QueryClientProvider>
  </StrictMode>,
)
