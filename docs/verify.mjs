// Check what GitHub Pages serves, including links from older PyPI releases.
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { parse } from 'parse5'
import { base, languages, pages, sidebar, source, url } from './navigation.mjs'
import { legacySections, redirects, resolveRedirect, writeRedirects } from './redirects.mjs'

const root = new URL('https://2049lab.github.io' + base + '/')
const paths = new Map()
const refs = []
const errors = new Set()
// Match the generated image bytes, independent of Astro's asset hashes.
const brand = ['logo.png', 'logo-dark.png', 'icon.png'].map(name => {
  const original = readFileSync('../src/timem/brand/' + name)
  if (!original.equals(readFileSync('dist/' + name))) errors.add('Stale public artwork: ' + name)
  return { name, original }
})
const wordmarks = new Map()
const read = file => readFileSync(file, 'utf8').replaceAll('\r\n', '\n')
const text = node => node.value ?? node.childNodes?.map(text).join('') ?? ''
const disk = path => join('dist', decodeURIComponent(path.slice(root.pathname.length)), path.endsWith('/') ? 'index.html' : '')

function check(page, name, actual, expected) {
  if (JSON.stringify(actual) !== JSON.stringify(expected)) errors.add(page + ' — check ' + name)
}

function collectLink(page, href, articleLanguage) {
  const dest = new URL(href, new URL(page, root))
  if (dest.origin !== root.origin) return
  if (!dest.pathname.startsWith(root.pathname)) errors.add(page + ' leaves the project at ' + href)
  else refs.push([page, dest, articleLanguage])
}

function visit(node, entry, main = false, article = false) {
  const tag = node.tagName
  const attrs = Object.fromEntries((node.attrs ?? []).map(({ name, value }) => [name, value]))
  const classes = attrs.class?.split(/\s+/) ?? []
  const page = entry.pathname
  main ||= tag === 'main'
  article ||= classes.includes('sl-markdown-content')
  if (attrs.id) {
    if (entry.anchors.has(attrs.id)) errors.add(page + ' duplicate ID ' + attrs.id)
    entry.anchors.add(attrs.id)
  }
  if (tag === 'html') entry.lang = attrs.lang
  if (tag === 'link' && attrs.rel?.split(' ').includes('icon')) entry.icon = attrs.href
  if (classes.includes('site-title')) {
    for (const img of node.childNodes.filter(child => child.tagName === 'img')) {
      const src = img.attrs.find(attr => attr.name === 'src')?.value
      if (!src?.startsWith(root.pathname)) continue
      if (!wordmarks.has(src)) {
        const bytes = readFileSync(disk(src))
        wordmarks.set(src, brand.find(file => file.original.equals(bytes))?.name)
      }
      entry.logos.push(wordmarks.get(src))
    }
  }
  if (tag === 'link' && attrs.rel === 'canonical') entry.canonical = attrs.href
  if (tag === 'link' && attrs.rel === 'alternate') entry.alternates[attrs.hreflang] = attrs.href
  if (tag === 'a' && classes.includes('translation')) entry.languages.push([attrs.hreflang, attrs.href, text(node).trim()])
  if (classes.includes('nav-bar') && text(node).trim()) errors.add(page + ' duplicates the sidebar in the header')
  if (classes.includes('mobile-nav-links')) {
    for (const link of node.childNodes.filter(child => child.tagName === 'a')) {
      entry.mobile.push([link.attrs.find(attr => attr.name === 'href')?.value, text(link).trim()])
    }
  }
  if (classes.includes('entry-link')) entry.sidebar.push([attrs.href, text(node).trim()])
  if (classes.includes('entry-title')) entry.sidebar.push(text(node).trim())
  if (main) {
    if (/^h[1-6]$/.test(tag)) {
      if (!attrs.id || !text(node).trim()) errors.add(page + ' missing heading text or ID')
      entry.headings.push([tag, attrs.id])
    }
    if (['tr', 'th', 'td', 'img', 'pre'].includes(tag)) entry.parts.push(tag)
    if (tag === 'img' && (!attrs.src || !attrs.alt?.trim())) errors.add(page + ' missing figure source or alt text')
    if (tag === 'timem-figure') entry.diagrams.push(tag)
    if (tag === 'svg' && attrs.role === 'img') {
      if (!attrs['aria-label']?.trim()) errors.add(page + ' missing diagram label')
      entry.diagrams.push(attrs.class)
    }
    if (tag === 'pre') entry.examples.push([attrs['data-language'], []])
    // Expressive Code renders a div per line, with a newline inside blank lines.
    if (classes.includes('ec-line')) entry.examples.at(-1)[1].push(text(node).replace(/\n$/, ''))
  }
  // Astro emits virtual /404/ alternates even though Pages serves one 404.html.
  if (page === root.pathname + '404.html' && tag === 'link' && ['canonical', 'alternate'].includes(attrs.rel)) return
  // Only article links inherit the locale. The UI and explicit translations
  // (hreflang) are free to point to the other language.
  const language = article && tag === 'a' ? attrs.hreflang || entry.lang : undefined
  if (attrs.href) collectLink(page, attrs.href, language)
  if (attrs.src) collectLink(page, attrs.src)
  if (attrs.poster) collectLink(page, attrs.poster)
  for (const child of node.childNodes ?? []) visit(child, entry, main, article)
}

function inspect(pathname) {
  const entry = {
    pathname, anchors: new Set(), headings: [], languages: [], alternates: {},
    logos: [], sidebar: [], mobile: [], parts: [], examples: [], diagrams: []
  }
  visit(parse(read(disk(pathname))), entry)
  check(pathname, 'TiMem icon', entry.icon, root.pathname + 'icon.png')
  check(pathname, 'light and dark TiMem wordmarks', entry.logos.sort(), ['logo-dark.png', 'logo.png'])
  paths.set(pathname, entry)
  return entry
}

for (const lang of languages) {
  const locale = lang ? 'zh-CN' : 'en'
  const label = item => lang ? item.translations[locale] : item.label
  const expectedSidebar = sidebar.flatMap(group => [label(group), ...group.items.map(item =>
    [url(lang + (item.slug === 'index' ? '' : item.slug)), label(item)])])

  for (const route of pages) {
    const path = url(lang + route)
    const entry = inspect(path)
    check(path, 'page language', entry.lang, locale)
    check(path, 'canonical URL', entry.canonical, new URL(path, root).href)
    check(path, 'translation link', entry.languages, [
      lang ? ['en', url(route), 'English'] : ['zh-CN', url('zh/' + route), '中文']
    ])
    check(path, 'mobile menu', entry.mobile, expectedSidebar.filter(Array.isArray))
    check(path, 'localized sidebar', entry.sidebar, expectedSidebar)
    for (const l of languages) {
      const target = new URL(url(l + route), root).href
      check(path, 'alternate language URL', entry.alternates[l ? 'zh-CN' : 'en'], target)
    }

    if (route === '') check(path, 'overview diagram', entry.diagrams, ['overview'])
    if (['concepts/streams', 'concepts/memory'].includes(route)) {
      check(path, 'interactive diagrams', entry.diagrams, ['timem-figure', 'lanes', 'hierarchy'])
    }
    const markdown = read(lang + source(route))
    const fences = /^(\x60{3}|~{3})([^\n]*)\n([\s\S]*?)^\1$/gm
    const examples = Array.from(markdown.matchAll(fences), ([, , syntax, code]) => [syntax, code.trimEnd().split('\n')])
    check(path, 'rendered code examples', entry.examples, examples)
    const body = markdown.replace(fences, '')
    const levels = Array.from(body.matchAll(/^(#{1,6}) /gm), match => 'h' + match[1].length)
    check(path, 'heading structure', entry.headings.map(([tag]) => tag), levels)
    check(path, 'Markdown images', entry.parts.filter(part => part === 'img').length,
      (body.match(/!\[[^\n]*?\]\(/g) ?? []).length)
  }
}

for (const route of pages) {
  const [en, zh] = languages.map(lang => paths.get(url(lang + route)))
  for (const key of ['headings', 'examples', 'parts', 'diagrams']) {
    check(source(route), 'translated ' + key, zh[key], en[key])
  }
}

// Catch orphaned build output and broken links on the error page as well.
const expected = new Set([...paths.keys(), ...redirects.keys()].map(disk))
for (const file of readdirSync('dist', { recursive: true })) {
  if (file === '404.html') inspect(root.pathname + file)
  else if (file.endsWith('.html') && !expected.has(join('dist', file))) errors.add('Unlisted HTML page ' + file)
}
for (const match of read('../README.md').matchAll(/https:\/\/2049lab\.github\.io\/timem\/[^"\s)]*/g)) {
  collectLink('README.md', match[0])
}
for (const [alias, target] of redirects) {
  if (!paths.has(target)) errors.add(alias + ' has no matching page ' + target)
  const section = legacySections.get(alias)
  if (section) collectLink(alias, alias + section[0])
}
for (const lang of languages) {
  const design = url(lang + 'concepts/design')
  for (const alias of [design, design + 'index.html', design.slice(0, -1) + '.html']) {
    for (const [from, to] of [['#partial-observations', '#why-timem'], ['#separate-an-episode-from-a-continuing-history', '#memory-model']]) {
      check(alias, 'design section ' + from, resolveRedirect(alias, from), { path: url(lang), hash: to })
      collectLink(alias, alias + from)
    }
  }
}
for (const [page, dest, language] of refs) {
  const { path, hash } = resolveRedirect(dest.pathname, dest.hash)
  const id = decodeURIComponent(hash.slice(1))
  if (language && paths.has(path) && paths.get(path).lang !== language) {
    errors.add(page + ' article expects ' + language + ' but links to ' + dest.pathname)
  }
  if (!statSync(disk(path), { throwIfNoEntry: false })?.isFile() || (id && !paths.get(path)?.anchors.has(id))) {
    errors.add(page + ' → ' + dest.pathname + dest.hash)
  }
}
if (errors.size) throw new Error([...errors].join('\n'))
writeRedirects(root)
console.log('Verified', pages.length, 'language pairs,', refs.length, 'internal references and', redirects.size, 'legacy URLs.')
