// A made-up resume with something in every section, to show a theme on while there is no job yet.
import type { Bullet, Resume } from '@/api/types'

const bullet = (slot: string, text: string): Bullet => ({ slot, source: '', label: '', text, status: 'verified', matched: [] })

export const SAMPLE_RESUME: Resume = {
  name: 'Dana Example', title: 'Backend Engineer', contact: ['050-000-0000', 'dana@example.com', 'Haifa', 'github.com/dana-example'],
  summary: { ...bullet('summary', 'Backend engineer who builds and runs Python services, from the database to the deployment.'), entity: '' },
  sections: [
    { heading: 'PROFESSIONAL EXPERIENCE', entries: [
      { title: 'Backend Engineer — Acme', dates: '2022–2026', lines: [], bullets: [
        bullet('a1', 'Built the billing API that serves every customer invoice.'),
        bullet('a2', 'Cut the nightly report from forty minutes to three by rewriting its SQL.'),
        bullet('a3', 'Moved six services to containers with automated tests on every change.')] },
      { title: 'Support Engineer — Birch Systems', dates: '2020–2022', lines: [], bullets: [
        bullet('b1', 'Solved Linux and network problems for two hundred users.'),
        bullet('b2', 'Wrote the scripts that set up a new workstation in one step.')] }] },
    { heading: 'PROJECTS', entries: [{ title: 'Trail Finder', dates: '2024', lines: ['Personal project'], bullets: [
      bullet('c1', 'Maps hiking trails from open data, with offline search.')] }] },
    { heading: 'EDUCATION & CERTIFICATIONS', entries: [
      { title: 'B.Sc. in Computer Science', dates: '2017–2020', lines: ['Example College', 'GPA 90'], bullets: [] }] },
    { heading: 'MILITARY SERVICE', entries: [{ title: 'Network Technician — Signal Corps', dates: '2014–2017', lines: [], bullets: [
      bullet('d1', 'Kept field networks running and trained new technicians.')] }] },
    { heading: 'SKILLS', entries: [{ title: '', dates: '', bullets: [], lines: [
      'Programming Languages: Python, SQL, TypeScript', 'Cloud: AWS, Docker, Linux', 'Languages: Hebrew (Native), English (Fluent)'] }] },
  ],
  wanted: [], matched: [], gaps: [],
}
