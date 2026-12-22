# Resume themes — design

2026-12-22. Themes that restyle and rearrange the resume, easy to add and change.

## Asked for

- Themes based on real templates: Modern, Compact, Academic and Sidebar beside today's look (Classic, the default).
- Web page templates printed to PDF by Chrome. The Word file stays in the Classic layout.
- Send application uploads the job's theme.
- Adding or changing a theme is easy.

## Approaches

- **HTML/CSS themes printed by Chrome** (picked): freer designs; the Word file doesn't follow the theme.
- **One list of settings read by the Word maker and the sheet**: Word, PDF and page would match, but designs are limited to
  what Word can lay out.

## Design

- A theme is a folder in `themes/`: `theme.json` (name, margins, which sections go first or aside) and `theme.css`.
  `backend/themes.py` reads them on every call and `GET /api/themes` hands them to the app, CSS included, so a theme needs
  no build. `themes/README.md` is the guide.
- There is one renderer, `ResumePaper`. It draws the page, the page meter's hidden copy, the picker's pictures and the
  PDF, so a theme can't look different in one of them. A theme therefore can't bring HTML of its own: its CSS styles fixed
  class names, and structure is limited to `first` and `side`.
- `backend/pdf.py` opens the built `print.html` in a headless Chrome of its own, answers its requests from `frontend/dist`
  and hands it the resume. It runs in a separate thread because the apply worker already runs Playwright in its own.
  Classic goes this way too, so LibreOffice is no longer used.
- The theme is one of a job's options (`options.theme`, default in Settings). `job_resume` copies it into the resume, so
  saved versions, downloads and sent files keep it. A version without one, or with one whose folder is gone, is Classic.
- The version id covers the theme (Classic excepted, which keeps the old ids): the same text in another theme is another
  version.

## Colourful themes (added the same day)

Banner, Forest, Coral and Midnight, to stand out by colour and contrast.

- Colour reaches the paper's edge, so the PDF is printed without page margins and the sheet brings them as padding,
  repeated on every page (`box-decoration-break: clone`). The page meter and the picker use the same sheet.
- A theme sets `--side-background` for a coloured side column; the shared CSS paints it to the edges and, through the print
  page's own background, to the end of the last page.
- Each skill is an element of its own, so a theme can show tags. Coral does, and leaves out the commas.
- Text keeps at least 4.5:1 contrast. Hover shading and icons on the sheet follow the text's colour, so editing works on dark.

## Limits

- Some hiring systems misread two columns. The PDF's text order is header, main column, side column, which helps.
- A form that takes only Word gets the Classic layout, and so does a send when the PDF can't be made.
