// A theme's CSS as the theme editor sees it: the settings declared at its top, before the first rule. The CSS stays the
// only place they are kept, so the editor's controls and its CSS tab always show the same thing.

const NOT_CODE = /\/\*[\s\S]*?(?:\*\/|$)|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|\\./g

/** The CSS with comments, strings and escapes blotted out, every other character where it was. */
const codeOf = (css: string) => css.replace(NOT_CODE, (m) => (m.startsWith('/*') ? ' ' : 'x').repeat(m.length))

/** Whether every brace has its pair, so the CSS can't end the block it is nested in and style the whole app
 *  (backend/themes.py checks the same before saving). */
export function isBalanced(css: string): boolean {
  let depth = 0
  for (const brace of codeOf(css).match(/[{}]/g) ?? []) {
    depth += brace === '{' ? 1 : -1
    if (depth < 0) return false
  }
  return depth === 0
}

interface Declaration { name: string; start: number; end: number }

/** The declarations at the top, with where each value is. */
function declarations(css: string): Declaration[] {
  const [top, ...rules] = codeOf(css).split('{')
  const closed = rules.length ? top : `${top};`  // the last one may go without its semicolon
  return [...closed.matchAll(/([\w-]+)(\s*:\s*)([^;]*?)\s*;/g)].map((m) => {
    const start = m.index + m[1].length + m[2].length
    return { name: m[1], start, end: start + m[3].length }
  })
}

/** The settings at the top of a theme's CSS: property → value. */
export const settingsOf = (css: string): Record<string, string> =>
  Object.fromEntries(declarations(css).map((d) => [d.name, css.slice(d.start, d.end)]))

/** The CSS with a setting changed in place, or added before the others. */
export function setSetting(css: string, name: string, value: string): string {
  const all = declarations(css)
  const found = all.findLast((d) => d.name === name)
  if (found) return css.slice(0, found.start) + value + css.slice(found.end)
  const code = codeOf(css).search(/\S/)
  const at = code < 0 ? css.length : code
  return `${css.slice(0, at)}${name}: ${value};\n${css.slice(at)}`
}

/** What the built-in themes call their colours; any other name is shown in its own words. */
const COLOR_LABELS: Record<string, string> = {
  color: 'Text', '--accent-ink': 'Accent', '--soft-ink': 'Quiet text', '--heading-ink': 'Headings', '--name-ink': 'Name',
  '--rule': 'Lines', '--band': 'Band', '--band-ink': 'Text on the band', '--bright': 'Bright accent', '--tint': 'Tint',
  '--tint-ink': 'Text on the tint', '--tag-ink': 'Skill tags', '--side-ink': 'Side column text',
}
const inWords = (name: string) => {
  const words = name.replace(/^--/, '').replaceAll('-', ' ')
  return words.charAt(0).toUpperCase() + words.slice(1)
}

export interface ThemeColor { name: string; label: string; value: string }

const HEX = /^#([\da-f]{3}|[\da-f]{6})$/i

/** The text colour and every variable, as #rrggbb. One that is not written as a hex colour is left to the CSS. */
export function colorsOf(css: string): ThemeColor[] {
  const { color = '#1a1a1a', ...settings } = settingsOf(css)  // the sheet's own text colour, in paper.css
  return Object.entries({ color, ...settings }).filter(([, value]) => HEX.test(value)).map(([name, value]) => ({
    name, label: COLOR_LABELS[name] ?? inWords(name),
    value: (value.length === 4 ? value.replace(/[\da-f]/gi, '$&$&') : value).toLowerCase(),
  }))
}
