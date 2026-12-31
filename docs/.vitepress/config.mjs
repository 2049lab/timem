import { defineConfig } from 'vitepress'
import { navigation, counterpart } from './navigation.mjs'

const repo = 'https://github.com/2049lab/timem'
const base = '/timem/'
const version = '0.9.0'
const description = 'Local temporal memory for Python. Ingest multimodal records, replay revisions and trace a passage to its source.'

export default defineConfig({
  // Give the legacy single-page guides URLs distinct from /zh/ and /evaluation/.
  rewrites: { 'zh.md': 'zh/handbook.md', 'evaluation.md': 'grouping-study.md' },
  title: 'TiMem',
  description,
  base,
  sitemap: { hostname: 'https://2049lab.github.io' + base },
  head: [
    ['link', { rel: 'icon', type: 'image/svg+xml', href: base + 'mark.svg' }],
    ['meta', { name: 'theme-color', content: '#224bef' }],
    ['meta', { property: 'og:site_name', content: 'TiMem' }]
  ],
  // A direct language link takes readers of single-language studies to the
  // appropriate translated subject index instead of a missing translation.
  locales: {
    root: { label: '', lang: 'en', themeConfig: navigation(false, repo, version) },
    zh: { label: '', lang: 'zh-CN', description: 'TiMem 是一个本地 Python 时序记忆库。按时间回放修订，追溯每一条证据。', themeConfig: navigation(true, repo, version) }
  },
  transformPageData(page) {
    page.frontmatter.alternate = counterpart(page.relativePath)
      .replace(/index\.md$/, '').replace(/\.md$/, '.html')
  },
  markdown: {
    config(md) {
      // Keep repository-native relative links working on the web as well.
      const render = md.renderer.rules.link_open
      md.renderer.rules.link_open = (tokens, i, options, env, self) => {
        const token = tokens[i]
        const url = token.attrGet('href')
        if (url && /^(zh\/handbook|zh)\.md$/.test(env.relativePath) && /^[a-z-]+\.md/.test(url)) {
          token.attrSet('href', '../' + url)
        }
        if (url && /^(\.\.\/)+(examples\/|src\/|benchmarks\/|tests\/|README\.md)/.test(url)) {
          token.attrSet('href', repo + '/blob/main/' + url.replace(/^(\.\.\/)+/, ''))
        }
        if (url && /^(\.\.\/|\.\/)*evaluation\.md(#|$)/.test(url)) {
          token.attrSet('href', token.attrGet('href').replace('evaluation.md', 'grouping-study.md'))
        }
        return render(tokens, i, options, env, self)
      }
    }
  },
  themeConfig: {
    logo: { src: '/mark.svg', alt: '' },
    socialLinks: [{ icon: 'github', link: repo }],
    search: {
      provider: 'local',
      options: {
        miniSearch: {
          options: {
            tokenize: (text) => text.match(/[\u3400-\u9fff]|[\p{L}\p{N}_]+/gu) || []
          },
          searchOptions: { prefix: true, combineWith: 'AND', fuzzy: false }
        },
        locales: {
          zh: {
            translations: {
              button: { buttonText: '搜索', buttonAriaLabel: '搜索文档' },
              modal: {
                displayDetails: '显示详情', resetButtonTitle: '清空', backButtonTitle: '返回', noResultsText: '没有匹配的结果',
                footer: { selectText: '选择', navigateText: '切换', closeText: '关闭' }
              }
            }
          }
        }
      }
    }
  }
})
