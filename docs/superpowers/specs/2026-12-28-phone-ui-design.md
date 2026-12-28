# Phone layout

Date: 2026-12-28. Status: approved.

## Why

The app opens on a phone through `scripts/serve-lan.sh`, but showed the PC screens squeezed narrow. Measured at 390×844:
the first job card of the feed started 1,601 px down (the filter panel alone took 1,057 px), the tables of jobs and
applications were 865–1,282 px wide in a 356 px box, the 11 page links were a strip scrolling sideways, and the tools of
a resume's sentences appeared only on mouse hover, with the editor below the whole resume.

## Goals

- Browsing the feed, tailoring resumes, handling applications and updating the profile each get a layout made for a phone.
- A navigation bar at the bottom, drawers for tools and details, and as much of the height as possible for the content.
- The PC layout stays as it is. A feature added to it reaches the phone without being built twice.

Not goals: a tablet layout; installing the app, offline use or the phone's Share menu (they need HTTPS, and the app is
served over plain `http://`); swipe gestures on feed cards. A phone held sideways is usually wider than 768 px and gets the
PC layout.

## Approaches

| Approach | Trade-off |
|---|---|
| **One app that adapts (chosen)** | New features reach the phone on their own; phone screens stay fairly close to the PC ones |
| Separate phone pages | Full freedom per screen; every feature is placed twice, and the two can drift apart |

## How it works

Below 768 px (Tailwind's `md`) the shared components change shape. How things look changes with CSS (`max-md:`); what is
rendered changes with one hook, `usePhone()`, used only where a different component is needed.

| Shared piece | PC | Phone |
|---|---|---|
| `Flyout` | popover | bottom drawer |
| `DetailDrawer` | panel from the right | bottom drawer, with a pinned footer |
| `Dialog` | centred | docked at the bottom, no handle: it asks for a choice |
| `DataTable` | table | one card per row |
| `PageHeader` | title, description, buttons | slim top bar, minor buttons behind ⋮ |

- **Drawer:** Base UI's (`@base-ui/react`), as in shadcn. It brings swipe to close, stacked drawers, Android's Back button
  and room for the on-screen keyboard. Only `components/ui/drawer.tsx` imports it.
- **Navigation bar:** Feed, Jobs, Add, Applications (with how many need you), More. More holds the other pages and the
  light/dark switch.
- **Scrolling:** the top bar and the navigation bar slide away while scrolling down and return when scrolling up.
- **Feed:** search, filters and fetch are icons in the top bar; filters open in a drawer; more jobs load on the way down.
- **Resume page:** the resume edge to edge, and an action bar with its keywords and length, Tools and Send. Tapping a
  sentence opens its editor in a drawer that leaves the page usable: the sentence changes above it, and tapping another
  switches to it. Closing it with a change that was not applied asks first.
- **Applications:** the buttons of an application are pinned at the bottom of its drawer. What opens a browser window says
  that it opens on the computer running the app.
- **Profile:** the list fills the screen and an entry opens as a screen of its own.
- **Plain http:** browsers block the clipboard there, so copying falls back to an older way.
