# Resume themes

Each folder here is one built-in theme. Its folder name is its id (saved with jobs and versions, so don't rename one in
use). Themes are read on every page load: edit a file, reload the page, and the job page, the theme picker and the PDF
all show it. Nothing to register, build or restart.

## In the app

The **Themes** page changes any theme and makes new ones from them, with controls or in the CSS. What you save there
goes to `~/.local/share/resume-builder/themes/<id>/` (`RESUME_THEMES_DIR` moves it), in the same two files, and never
into this folder. A theme there with the id of a built-in one is used in its place, so **Reset** only deletes your copy.
While you have a copy, changes to the built-in files don't show.

The controls read and write the declarations at the top of `theme.css`, above its first rule. For a theme to work with
them, declare there:

- every colour, as `#rrggbb` in a variable of its own (or `color`, the text). Each gets a colour picker.
- `font-family`, `font-size` and `line-height`, and the sizes in the table below. Sizes in `px`, line height as a number.

## Add a built-in one

1. Copy the folder nearest to what you want: `cp -r themes/classic themes/mine`
2. Edit `theme.json` (what goes where) and `theme.css` (how it looks).
3. Reload a job and pick it under **Theme**. `pytest tests/test_themes.py tests/test_pdf.py` checks it.

## theme.json

| Key | Meaning |
|---|---|
| `name`, `description` | shown in the picker |
| `margins` | the PDF page's margins in inches: `x` left and right, `y` top and bottom (default 0.7 and 0.6) |
| `first` | headings of sections to move up to right after the summary, in order |
| `side` | headings of sections to put in a side column, in order; `"CONTACT"` puts the contact details there too |

Headings: `PROFESSIONAL EXPERIENCE`, `PROJECTS`, `EDUCATION & CERTIFICATIONS`, `MILITARY SERVICE`, `SKILLS`. Sections you
don't name keep their usual order in the main column.

## theme.css

Write plain selectors: the file is nested inside this theme's sheet, so it can't affect anything else. Declarations
outside any selector style the sheet itself (font, size, colour). `@import` and `@font-face` don't work here.

```
.paper-header       h1 the name · .paper-contact (one span each) · .paper-title
.paper-body
  .paper-main       .paper-section: h2, then .paper-summary or .paper-entry
  .paper-side       the same, only when theme.json has a `side`
.paper-entry        .paper-entry-head (the title, .paper-dates) · .paper-line · ul li
                    a skills line: b (the category) · .paper-skill (one each) · .paper-comma (between them)
```

What all themes share is in `frontend/src/components/paper.css`. Variables to set on the sheet:

| Variable | Default | Meaning |
|---|---|---|
| `--name-size`, `--title-size`, `--contact-size`, `--heading-size` | `26px`, `16px`, `12.5px`, `13px` | text sizes: the name, the job title below it, the contact details, section headings |
| `--section-gap`, `--entry-gap` | `14px`, `8px` | the space above a heading and below an entry |
| `--contact-separator` | `" \| "` | between the contact details |
| `--side-width`, `--side-gap` | `32%`, `28px` | the side column and the space beside it |
| `--side-background` | none | the side column's colour, down to the page's edges on every page; needs `--side-width` as a length (`2.15in`), not a percentage |

Name your colours by their role, as the built-in themes do; the editor has labels for these: `--accent-ink`, `--soft-ink`,
`--heading-ink`, `--name-ink`, `--rule`, `--band`, `--band-ink`, `--bright`, `--tint`, `--tint-ink`, `--tag-ink`,
`--side-ink`. Don't use `--accent`, `--muted` or `--border`: those are the app's own colours.

`--page-x` and `--page-y` are there to use, not to set: the space around the text. Colour from edge to edge at the top is

```css
.paper-header {
  margin: calc(-1 * var(--page-y)) calc(-1 * var(--page-x)) 0;
  padding: 32px var(--page-x) 20px;
  background: #1f2a44;
  color: #fff;
}
```

- Fonts bundled with the app: Carlito (400, 700), Source Sans 3 and Source Serif 4 (400, 600, 700). For another, install
  its `@fontsource` package in `frontend/`, import it in `frontend/src/index.css` and rebuild. A font that is only
  installed on your computer makes the page length differ on other devices.
- Contrast: at least 4.5:1 between text and what is behind it, so it reads well and survives a black-and-white printer. A
  bright colour that works on a dark band is usually too pale for white paper: Banner uses two teals.
- Sizes: 14px is 10.5pt in print. Don't pad or resize `.paper` itself; the page's margins come from `theme.json`.
- Hiring systems read the text in the order it is stored in the PDF: header, main column, side column. To keep it so,
  don't use `position`, `z-index`, `opacity` or `transform` (Chrome stores such text last); move things with grid or
  margins, as Modern does. One column is the safest for them.
- Source Sans 3 needs `word-spacing: 0.06em`: its space is so narrow that some PDF readers run words together.
  Negative `letter-spacing` does the same in any font.
  `tests/test_pdf.py` catches these mistakes.

## Where these come from

Modern and Academic follow [RenderCV](https://github.com/rendercv/rendercv)'s `moderncv` and `harvard` themes, Compact
follows [sb2nov/resume](https://github.com/sb2nov/resume) and RenderCV's `engineeringresumes` (both MIT), and Sidebar the
layout of [AltaCV](https://github.com/liantze/AltaCV). Banner follows
[modern-typst-resume](https://github.com/peterpf/modern-typst-resume) (Unlicense), Forest
[vivid-cv](https://typst.app/universe/package/vivid-cv) and Midnight
[cobalt-cv](https://typst.app/universe/package/cobalt-cv) (both MIT); Coral is our own. The CSS is our own, written to look like them.
