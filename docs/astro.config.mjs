import { unified } from '@astrojs/markdown-remark'
import { defineConfig, fontProviders } from 'astro/config'
import starlight from '@astrojs/starlight'
import black from 'starlight-theme-black'
import { sidebar, base, repo } from './navigation.mjs'

// Use the same public section IDs in both languages.
function sectionIds() {
  return tree => {
    for (const heading of tree.children.filter(node => node.type === 'heading')) {
      const end = heading.children.at(-1)
      const id = end?.value?.match(/\s+\{#([^}]+)\}$/)
      if (!id) continue
      end.value = end.value.slice(0, -id[0].length)
      heading.data = { ...heading.data, hProperties: { id: id[1] } }
    }
  }
}

// Keep the theme's Geist fonts available when the CDN is offline.
const docsTheme = {
  name: 'timem-docs-theme',
  hooks: {
    'config:setup'({ config, updateConfig, addIntegration }) {
      updateConfig({
        components: { ...config.components, PageTitle: './src/PageTitle.astro', MarkdownContent: './src/Article.astro' }
      })
      addIntegration({
        name: 'timem-font-files',
        hooks: {
          'astro:config:setup'({ config }) {
            for (const font of config.fonts) {
              const pkg = { '--font-geist': 'geist', '--font-geist-mono': 'geist-mono' }[font.cssVariable]
              if (!pkg) continue
              const src = '@fontsource-variable/' + pkg + '/files/' + pkg + '-latin-wght-normal.woff2'
              font.provider = fontProviders.local()
              font.options = { variants: [{ src: [src], weight: '100 900', style: 'normal' }] }
            }
          }
        }
      })
    }
  }
}

export default defineConfig({
  site: 'https://2049lab.github.io',
  base,
  trailingSlash: 'always',
  devToolbar: { enabled: false },
  markdown: { processor: unified({ remarkPlugins: [sectionIds] }) },
  integrations: [
    starlight({
      title: 'TiMem',
      logo: { src: './src/mark.svg' },
      favicon: '/mark.svg',
      defaultLocale: 'root',
      locales: { root: { label: 'English', lang: 'en' }, zh: { label: '简体中文', lang: 'zh-CN' } },
      social: [{ icon: 'github', label: 'GitHub', href: repo }],
      credits: false,
      sidebar,
      plugins: [black({
        navLinks: [
          { slug: 'start/quickstart', translations: { en: 'Quickstart', zh: '快速开始', 'zh-CN': '快速开始' } },
          { slug: 'reference', label: 'API' },
          { slug: 'evaluation', translations: { en: 'Evaluation', zh: '评测', 'zh-CN': '评测' } }
        ],
        docs: { showMarkdownActions: { agents: { chatgpt: false, v0: false, claude: false, scira: false } } }
      }), docsTheme],
      customCss: ['./src/docs.css']
    })
  ]
})
