// Published PyPI READMEs and old bookmarks use VitePress's .html routes.
import { lstatSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { languages, pages, url } from './navigation.mjs'

const htmlAlias = target => target.slice(0, -1) + '.html'
export const redirects = new Map([[htmlAlias(url('zh/handbook')), url('zh/')]])
// VitePress and Astro slugify periods, apostrophes and leading digits differently.
const sections = new Map([
  ['start/install', ['#install-0-9-0', '#install-090']],
  ['benchmarks', ['#archived-0-2-0-results-with-structured-facts', '#archived-020-results-with-structured-facts']],
  ['public', ['#_0-5-0-and-0-6-0-regression-checks', '#050-and-060-regression-checks']],
  ['experiments', ['#can-a-note-find-yesterday-s-photo', '#can-a-note-find-yesterdays-photo']]
])
export const legacySections = new Map()
for (const lang of languages) {
  for (const page of pages) {
    if (!lang && !page) continue // index.html already contains the overview.
    const target = url(lang + page)
    const alias = htmlAlias(target)
    redirects.set(alias, target)
    if (sections.has(page)) legacySections.set(alias, sections.get(page))
  }
}

function redirect(target, root, section) {
  const zh = target.startsWith(url('zh/'))
  const label = zh ? '打开新版文档' : 'Open the updated documentation'
  const hash = section
    ? '(location.hash === ' + JSON.stringify(section[0]) + ' ? ' + JSON.stringify(section[1]) + ' : location.hash)'
    : 'location.hash'
  return [
    '<!doctype html><html lang="' + (zh ? 'zh-CN' : 'en') + '"><head>',
    '<meta charset="utf-8"><meta name="robots" content="noindex">',
    '<title>' + label + ' | TiMem</title>',
    '<link rel="canonical" href="' + new URL(target, root).href + '">',
    '<script>location.replace(' + JSON.stringify(target) + ' + location.search + ' + hash + ')</script>',
    '<noscript><meta http-equiv="refresh" content="0;url=' + target + '"></noscript>',
    '</head><body><a href="' + target + '">' + label + '</a></body></html>\n'
  ].join('\n')
}

// Re-running verification must never replace a real page, even on a collision.
export function writeRedirects(root) {
  const pending = new Map()
  for (const [alias, target] of redirects) {
    const file = join('dist', alias.slice(root.pathname.length))
    const html = redirect(target, root, legacySections.get(alias))
    const existing = lstatSync(file, { throwIfNoEntry: false })
    if (existing) {
      // Only upgrade an exact copy of our previous, fragment-preserving stub.
      const current = existing.isFile() && existing.nlink === 1 && readFileSync(file, 'utf8')
      if (current === html) continue
      if (current !== redirect(target, root)) throw new Error('Refusing to overwrite ' + file)
    }
    pending.set(file, { html, flag: existing ? 'w' : 'wx' })
  }
  for (const [file, { html, flag }] of pending) writeFileSync(file, html, { flag })
}
