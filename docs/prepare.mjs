// Keep the GitHub Markdown authoritative. Stage only listed Starlight pages.
import { existsSync, lstatSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs'
import { dirname, join, relative } from 'node:path'
import { languages, pages, repo, source, url } from './navigation.mjs'

const output = 'src/content/docs'
const inputs = new Map(languages.flatMap(lang =>
  pages.map(page => [lang + source(page), lang + page])))
if (inputs.size !== languages.length * pages.length) throw new Error('Duplicate source page in navigation')
const excluded = new Set(['dist', 'node_modules', 'src', 'public', 'media'])

function checkSources(dir = '.') {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (entry.name.startsWith('.') || (dir === '.' && excluded.has(entry.name))) continue
    const file = join(dir, entry.name)
    if (entry.isDirectory()) checkSources(file)
    else if (/\.mdx?$/.test(file) && file !== 'zh.md' && !inputs.has(file)) {
      throw new Error('Unlisted documentation page ' + file)
    }
  }
}

function rewriteLinks(file, dest, body) {
  // Leave examples untouched, even if a code sample contains Markdown links.
  return body.replace(/^(\x60{3}|~{3})[^\n]*\n[\s\S]*?^\1$|(!?\[[^\n]*?\]\()([\w./-]+)([?#][^)]*)?\)/gm,
    (original, fence, opener, path, suffix = '') => {
      if (fence || path.startsWith('/')) return original
      const target = join(dirname(file), path)
      if (target.startsWith('../') || target.startsWith('media/')) {
        if (target.startsWith('../../') || !existsSync(target)) throw new Error(file + ' links to missing ' + target)
        const href = target.startsWith('../')
          ? repo + '/blob/main/' + target.slice(3)
          : relative(dirname(dest), target)
        return opener + href + suffix + ')'
      }
      if (!inputs.has(target)) throw new Error(file + ' links to unknown page ' + target)
      return opener + url(inputs.get(target)) + suffix + ')'
    })
}

checkSources()
const generated = new Map()
for (const [file, slug] of inputs) {
  if (!/^(?:[a-z0-9-]+\/)*[a-z0-9-]*$/.test(slug)) throw new Error('Invalid route ' + slug)
  const raw = readFileSync(file, 'utf8').replaceAll('\r\n', '\n')
  const title = raw.match(/^# (.+?)(?: \{#[^}]+\})?$/m)
  if (!title) throw new Error('Missing title in ' + file)
  const desc = raw.match(/^description: (.+)$/m)?.[1]
  const data = ['---', 'title: ' + JSON.stringify(title[1])]
  if (desc) data.push('description: ' + JSON.stringify(desc))
  data.push('editUrl: ' + repo + '/edit/main/docs/' + file, '---', '')
  const body = raw.slice(title.index + title[0].length).trimStart()
  const dest = join(output, slug + (slug.endsWith('/') || !slug ? 'index' : '') + '.md')
  if (generated.has(dest)) throw new Error('Duplicate generated page ' + dest)
  generated.set(dest, { file, content: data.join('\n') + rewriteLinks(file, dest, body) })
}

// Preflight the whole tree before writing. A removed or renamed page needs
// review, so leave the old file in place and report its path.
for (const dir of ['src', 'src/content', output]) {
  if (lstatSync(dir, { throwIfNoEntry: false })?.isSymbolicLink()) throw new Error('Symlink at ' + dir)
}
if (existsSync(output)) {
  for (const entry of readdirSync(output, { recursive: true, withFileTypes: true })) {
    const file = join(entry.parentPath, entry.name)
    if (entry.isSymbolicLink()) throw new Error('Symlink in generated content ' + file)
    if (!/\.mdx?$/.test(file)) continue
    const page = generated.get(file)
    if (!page) throw new Error('Orphan generated page ' + file)
    const previous = readFileSync(file, 'utf8')
    if (!previous.includes('\neditUrl: ' + repo + '/edit/main/docs/' + page.file + '\n---\n')) {
      throw new Error('Refusing to overwrite unrecognized page ' + file)
    }
    page.unchanged = previous === page.content
  }
}
for (const [dest, { content, unchanged }] of generated) {
  if (unchanged) continue
  mkdirSync(dirname(dest), { recursive: true })
  writeFileSync(dest, content)
}
