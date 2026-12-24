# Theme editor and default theme — design

2026-12-24. See, change and make resume themes in the app, and choose the default one.

## Asked for

- Choose the default theme.
- Make new themes by changing existing ones, and a place to view, edit and create them.
- Add whole jobs or projects of the profile to a resume with all their facts, not only the best ones.

## Approaches

- **Controls plus the CSS** (picked): sliders, colour pickers and section order for most changes, and the theme's CSS for
  the rest.
- **Controls only**: simpler, but the nine themes differ in ways no short list of controls covers.
- **A CSS editor only**: the least to build, but every small change needs CSS.

## Design

- The CSS is the only source. The controls read and write the declarations above the first rule of `theme.css`
  (`lib/themeCss.ts`), so both tabs edit one text and a theme made by hand opens in the editor. For this the nine themes
  now declare their sizes and colours there; their printed pages stayed the same, pixel for pixel.
- Your themes are in `~/.local/share/resume-builder/themes`, outside this public repository, in the same two-file format.
  One with a built-in's id is used in its place: that is how a built-in is edited, and resetting it deletes the copy.
- `backend/themes.py` checks a theme before saving it: name, margins, known sections in one place only, and paired braces
  in the CSS. A stray `}` would end the block the CSS is nested in and style the whole app, so the editor also doesn't
  draw such CSS.
- The default is the `theme` of the resume defaults, as in Settings. A job whose options were never changed follows it.
- The preview is `ResumePaper` in its printed form, a page wide and scaled to fit, with the resume of the job you came
  from, your newest job, or a sample. Its lines break where the PDF's do.
- Whole entries: `POST /jobs/<id>/entries` takes `all_facts`. It adds the entry if it is missing, then every verified
  fact the resume doesn't say yet, as `added` bullets like those picked by hand. Unconfirmed facts are still added one by one.

## Limits

- Changing a theme changes how saved and sent versions look when opened again. The files that were sent don't change.
- A resume whose theme was deleted shows in Classic. The Word file always looks like Classic.
- A colour not written as `#rgb` or `#rrggbb`, or a size not in `px`, has no control; the CSS tab has it.
- Improvements to a built-in theme don't reach a copy you saved of it, until you reset it.
