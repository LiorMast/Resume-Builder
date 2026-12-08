// A keyword's aliases as a search pattern, matching the way tools/keywords.py tags text.
const HEB = /[֐-׿]/

function aliasPattern(alias: string): string {
  const body = alias.trim().split(/\s+/).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('\\s+')
  return HEB.test(alias)
    ? `(?<![\\u0590-\\u05FF])[והבלמשכ]{0,2}${body}(?![\\u0590-\\u05FF])`
    : `(?<![\\w#+.])${body}(?![\\w#+])`
}

/** A case-insensitive pattern for any alias (aliases as the index stores them: "a; b; c"). */
export function keywordPattern(keyword: string, aliases = ''): RegExp {
  const list = [keyword, ...aliases.split(';')].map((a) => a.trim()).filter(Boolean)
  return new RegExp([...new Set(list)].map(aliasPattern).join('|'), 'gi')
}
