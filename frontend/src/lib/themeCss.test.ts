/// <reference types="node" />
import { globSync, readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { colorsOf, isBalanced, setSetting, settingsOf } from './themeCss'

const CSS = `/* After "moderncv": see https://example.com; a: b; */
--accent-ink: #004F90; /* the accent; dark */
--soft-ink: #555;
--dates: 1.05in;
--contact-separator: " ; ";
font-family: "Source Sans 3", Calibri, sans-serif;
line-height: 1.4;
color: rgb(0 0 0);

h1:hover {
  --accent-ink: #ffffff;
  font-size: 33px;
}
`

describe('settingsOf', () => {
  it('reads the declarations before the first rule, whatever is in strings and comments', () => {
    expect(settingsOf(CSS)).toEqual({
      '--accent-ink': '#004F90', '--soft-ink': '#555', '--dates': '1.05in', '--contact-separator': '" ; "',
      'font-family': '"Source Sans 3", Calibri, sans-serif', 'line-height': '1.4', color: 'rgb(0 0 0)',
    })
  })
  it('takes the last of two, as the browser does, and copes with little or nothing', () => {
    expect(settingsOf('color: red; color: blue')).toEqual({ color: 'blue' })
    expect(settingsOf('')).toEqual({})
    expect(settingsOf('h1 { color: red }')).toEqual({})
  })
})

describe('setSetting', () => {
  it('changes only the value, keeping comments and rules', () => {
    expect(setSetting(CSS, '--accent-ink', '#ff0000')).toBe(CSS.replace('#004F90', '#ff0000'))
    expect(setSetting(CSS, '--contact-separator', '" | "')).toBe(CSS.replace('" ; "', '" | "'))
  })
  it('adds a missing one before the others, after the opening comment', () => {
    const css = setSetting(CSS, '--name-size', '40px')
    expect(css).toBe(CSS.replace('--accent-ink: #004F90', '--name-size: 40px;\n--accent-ink: #004F90'))
    expect(setSetting('h1 { color: red }', 'color', '#111111')).toBe('color: #111111;\nh1 { color: red }')
    expect(setSetting('/* mine */\n', 'color', '#111111')).toBe('/* mine */\ncolor: #111111;\n')
    expect(settingsOf(setSetting('color: red', 'line-height', '1.5'))).toEqual({ color: 'red', 'line-height': '1.5' })
  })
})

describe('colorsOf', () => {
  it('lists the hex colours as pickers need them, named in words', () => {
    expect(colorsOf(CSS)).toEqual([
      { name: '--accent-ink', label: 'Accent', value: '#004f90' },
      { name: '--soft-ink', label: 'Quiet text', value: '#555555' },
    ])
    expect(colorsOf('')).toEqual([{ name: 'color', label: 'Text', value: '#1a1a1a' }])  // the sheet's own
    expect(colorsOf('--my-sea-blue: #abc;')[1]).toEqual({ name: '--my-sea-blue', label: 'My sea blue', value: '#aabbcc' })
  })
})

describe('isBalanced', () => {
  it.each(['', CSS, "h1::before { content: '}' }", '/* } */', '@media print { h1 { color: red } }', 'a\\} { color: red }'])('accepts %j', (css) => {
    expect(isBalanced(css)).toBe(true)
  })
  it.each(['h1 { color: red', '} body { display: none } .x {', '}'])('refuses %j', (css) => {
    expect(isBalanced(css)).toBe(false)
  })
})

it('every built-in theme has colours and sizes the editor can change', () => {
  const files = globSync('../themes/*/theme.css')
  expect(files.length).toBeGreaterThan(8)
  for (const id of files) {
    const css = readFileSync(id, 'utf8')
    expect(colorsOf(css).length, id).toBeGreaterThan(1)
    expect(settingsOf(css)['font-family'], id).toBeTruthy()
    expect(isBalanced(css), id).toBe(true)
  }
})
