// Resolve generated links under the actual GitHub Pages project prefix.
import { existsSync, readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import { parse } from 'parse5'

const dist = '.vitepress/dist'
const root = new URL('https://2049lab.github.io/timem/')
const pages = new Map()
const links = []
const errors = new Set()
function check(page, href) {
  const url = new URL(href, new URL(page, root))
  if (url.origin !== root.origin) return
  if (!url.pathname.startsWith(root.pathname)) {
    errors.add(page + ' links outside project: ' + href)
    return
  }
  const file = decodeURIComponent(url.pathname.slice(root.pathname.length)) +
    (url.pathname.endsWith('/') ? 'index.html' : '')
  links.push([page, href, file, decodeURIComponent(url.hash.slice(1))])
}

function visit(node, page, ids) {
  for (const {name, value} of node.attrs || []) {
    if (name === 'id') ids.add(value)
    if (name === 'href' || name === 'src') check(page, value)
  }
  for (const child of node.childNodes || []) visit(child, page, ids)
}

for (const file of readdirSync(dist, {recursive: true})) {
  if (!file.endsWith('.html') || file === '404.html') continue
  const ids = new Set()
  pages.set(file, ids)
  visit(parse(readFileSync(join(dist, file), 'utf8')), file, ids)
}
for (const match of readFileSync('../README.md', 'utf8').matchAll(/https:\/\/2049lab\.github\.io\/timem\/[^"\s)]*/g)) {
  check('README.md', match[0])
}
for (const [page, href, file, anchor] of links) {
  if (!existsSync(join(dist, file)) || (anchor && !pages.get(file)?.has(anchor))) {
    errors.add(page + ' → ' + href)
  }
}
if (!pages.has('index.html') || !pages.has('zh/index.html')) errors.add('Missing documentation entry point')
if (errors.size) throw new Error([...errors].join('\n'))
console.log('Verified', pages.size, 'pages and', links.length, 'internal references.')
