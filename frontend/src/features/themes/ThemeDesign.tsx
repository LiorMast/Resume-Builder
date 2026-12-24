import { ChoiceSelect } from '@/components/ChoiceSelect'
import { ColorField } from '@/components/ColorField'
import { SliderField } from '@/components/SliderField'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { colorsOf, setSetting, settingsOf } from '@/lib/themeCss'
import { SectionOrder } from './SectionOrder'
import type { ThemeDraft } from './themeChanges'

/** The fonts that come with the app, and the space between words each needs for every PDF reader to see it. */
const FONTS: Record<string, { family: string; spacing: string }> = {
  Carlito: { family: 'Carlito, Calibri, "Segoe UI", sans-serif', spacing: 'normal' },
  'Source Sans 3': { family: '"Source Sans 3", Calibri, Arial, sans-serif', spacing: '0.06em' },
  'Source Serif 4': { family: '"Source Serif 4", "Times New Roman", serif', spacing: 'normal' },
}
const OTHER = 'Set in the CSS'

/** The sizes every theme has. `initial` is what the sheet uses when a theme doesn't say (paper.css). */
const SIZES = [
  { name: 'font-size', label: 'Text size', initial: '14px', min: 11, max: 17, step: 0.5, unit: 'px' },
  { name: 'line-height', label: 'Line spacing', initial: '1.45', min: 1.1, max: 1.8, step: 0.01, unit: '' },
  { name: '--name-size', label: 'Name size', initial: '26px', min: 18, max: 60, step: 1, unit: 'px' },
  { name: '--title-size', label: 'Job title size', initial: '16px', min: 12, max: 28, step: 0.5, unit: 'px' },
  { name: '--contact-size', label: 'Contact size', initial: '12.5px', min: 10, max: 17, step: 0.5, unit: 'px' },
  { name: '--heading-size', label: 'Heading size', initial: '13px', min: 11, max: 24, step: 0.5, unit: 'px' },
  { name: '--section-gap', label: 'Above headings', initial: '14px', min: 0, max: 32, step: 1, unit: 'px' },
  { name: '--entry-gap', label: 'Between entries', initial: '8px', min: 0, max: 20, step: 1, unit: 'px' },
]

/** The number of a size such as 14px; null when it is written another way (an em, a calculation). */
function numberOf(value: string, unit: string): number | null {
  const number = value.endsWith(unit) ? value.slice(0, value.length - unit.length) : ''
  return /^\d*\.?\d+$/.test(number) ? Number(number) : null
}

function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return <section className="space-y-2.5 border-b py-4 first:pt-0 last:border-0"><h2 className="font-semibold">{title}</h2>{children}</section>
}

/** A theme's settings as controls. Those of its look are read from its CSS and written back to it. */
export function ThemeDesign({ draft, onChange }: { draft: ThemeDraft; onChange: (patch: Partial<ThemeDraft>) => void }) {
  const settings = settingsOf(draft.css)
  const set = (name: string, value: string) => onChange({ css: setSetting(draft.css, name, value) })
  const family = settings['font-family']?.split(',')[0].replace(/["']/g, '').trim()
  const font = family && family in FONTS ? family : OTHER
  const setFont = (name: string) => {
    const css = setSetting(draft.css, 'font-family', FONTS[name].family)
    onChange({ css: 'word-spacing' in settings || FONTS[name].spacing !== 'normal' ? setSetting(css, 'word-spacing', FONTS[name].spacing) : css })
  }
  return (
    <div className="text-[13px]">
      <Group title="Theme">
        <label className="block space-y-1"><span className="text-muted-foreground text-xs">Theme name</span>
          <Input value={draft.name} maxLength={60} className="bg-card h-8" onChange={(e) => onChange({ name: e.target.value })} /></label>
        <label className="block space-y-1"><span className="text-muted-foreground text-xs">Description</span>
          <Textarea value={draft.description} maxLength={300} rows={2} className="bg-card min-h-0 md:text-[13px]" onChange={(e) => onChange({ description: e.target.value })} /></label>
      </Group>
      <Group title="Text">
        <ChoiceSelect label="Font" showLabel value={font} onChange={(name) => name !== OTHER && setFont(name)}
          options={Object.fromEntries([...(font === OTHER ? [OTHER] : []), ...Object.keys(FONTS)].map((f) => [f, f]))} />
        {SIZES.map(({ name, initial, ...field }) => {
          const value = numberOf(settings[name] ?? initial, field.unit)
          return value !== null && <SliderField key={name} {...field} value={value} live labelClass="w-28" onChange={(v) => set(name, `${v}${field.unit}`)} />
        })}
      </Group>
      <Group title="Colours">
        <div className="grid grid-cols-2 gap-x-3 gap-y-2.5">
          {colorsOf(draft.css).map((c) => <ColorField key={c.name} label={c.label} value={c.value} onChange={(v) => set(c.name, v)} />)}
        </div>
      </Group>
      <Group title="Page margins">
        {([['x', 'Left and right'], ['y', 'Top and bottom']] as const).map(([side, label]) => (
          <SliderField key={side} label={label} value={draft.margins[side]} min={0.25} max={1.5} step={0.05} unit="in" live labelClass="w-28"
            onChange={(v) => onChange({ margins: { ...draft.margins, [side]: v } })} />
        ))}
      </Group>
      <Group title="Sections"><SectionOrder first={draft.first} side={draft.side} onChange={onChange} /></Group>
    </div>
  )
}
