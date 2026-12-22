// The page backend/pdf.py prints a PDF from: only the sheet. It is handed the resume and its theme; it never calls the API.
import { useLayoutEffect } from 'react'
import { createRoot } from 'react-dom/client'
import type { Resume, Theme } from '@/api/types'
import { ResumePaper } from '@/components/ResumePaper'
import './index.css'

declare global {
  interface Window { __PRINT__: { resume: Resume; theme: Theme } }
}

const { resume, theme } = window.__PRINT__
document.title = `${resume.name} – ${resume.title}`  // the PDF's title

function PrintPage() {
  // The sheet ends with its text; its background goes on to the end of the last page.
  useLayoutEffect(() => {
    document.documentElement.style.background = getComputedStyle(document.querySelector('.paper')!).background
  }, [])
  return <ResumePaper resume={resume} theme={theme} print />
}

createRoot(document.getElementById('root')!).render(<PrintPage />)
