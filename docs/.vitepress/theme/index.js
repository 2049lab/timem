import DefaultTheme from 'vitepress/theme'
import { h } from 'vue'
import { useData, withBase, inBrowser, onContentUpdated } from 'vitepress'
import InstallBar from './InstallBar.vue'
import Replay from './Replay.vue'
import ModelDiagram from './ModelDiagram.vue'
import EvalFigure from './EvalFigure.vue'
import './theme.css'

function LanguageLink() {
  const { frontmatter, lang } = useData()
  const english = lang.value.startsWith('zh')
  return h('a', {
    class: 'tm-language',
    lang: english ? 'en' : 'zh-CN',
    href: withBase(frontmatter.value.alternate || '/')
  }, [h('span', { class: 'vpi-languages', 'aria-hidden': true }), english ? 'English' : '中文'])
}

export default {
  extends: DefaultTheme,
  setup() {
    if (!inBrowser) return
    onContentUpdated(() => {
      const rail = document.querySelector('.VPSidebar')
      const active = rail?.querySelector('.is-active > .item')
      if (!active) return
      const { top, bottom } = active.getBoundingClientRect()
      if (top < 72 || bottom > window.innerHeight - 20) {
        rail.scrollTop += top - window.innerHeight / 3
      }
    })
  },
  enhanceApp({ app }) {
    for (const [name, component] of Object.entries({ LanguageLink, InstallBar, Replay, ModelDiagram, EvalFigure })) {
      app.component(name, component)
    }
  }
}
