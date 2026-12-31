import { unified } from '@astrojs/markdown-remark'
import { defineConfig, fontProviders } from 'astro/config'
import starlight from '@astrojs/starlight'
import black from 'starlight-theme-black'
import { sidebar, base, repo } from './navigation.mjs'

const brand = '../src/timem/brand'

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
        components: {
          ...config.components,
          PageTitle: './src/PageTitle.astro',
          MarkdownContent: './src/Article.astro',
          LanguageSelect: './src/LanguageSelect.astro'
        }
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
  publicDir: brand,
  // Starlight imports logos through Vite even when the same PNGs are public.
  vite: { server: { fs: { allow: ['.', brand] } } },
  trailingSlash: 'always',
  devToolbar: { enabled: false },
  markdown: { processor: unified({ remarkPlugins: [sectionIds] }) },
  integrations: [
    starlight({
      title: 'TiMem',
      logo: {
        light: brand + '/logo.png',
        dark: brand + '/logo-dark.png',
        replacesTitle: true
      },
      favicon: '/icon.png',
      head: [{
        tag: 'meta',
        attrs: { property: 'og:image', content: 'https://raw.githubusercontent.com/2049lab/timem/main/docs/media/header.png' }
      }],
      defaultLocale: 'root',
      locales: { root: { label: 'English', lang: 'en' }, zh: { label: '简体中文', lang: 'zh-CN' } },
      social: [{ icon: 'github', label: 'GitHub', href: repo }],
      credits: false,
      sidebar,
      plugins: [black({
        sidebar: { useDropdowns: false },
        docs: { showMarkdownActions: { agents: { chatgpt: false, v0: false, claude: false, scira: false } } }
      }), docsTheme],
      customCss: ['./src/docs.css']
    })
  ]
})
