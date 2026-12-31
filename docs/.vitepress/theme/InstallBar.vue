<script setup>
import { computed, ref, onUnmounted } from 'vue'
import { useData, withBase } from 'vitepress'

const { lang } = useData()
const zh = computed(() => lang.value === 'zh-CN')
const state = ref('ready')
const command = 'pip install timem-core'
const source = ref()
let reset
async function copy() {
  try {
    await navigator.clipboard.writeText(command)
    state.value = 'copied'
  } catch {
    const selection = window.getSelection()
    selection.selectAllChildren(source.value)
    state.value = 'manual'
  }
  clearTimeout(reset)
  reset = setTimeout(() => state.value = 'ready', 2300)
}
onUnmounted(() => clearTimeout(reset))
</script>

<template>
  <div class="tm-install">
    <a class="tm-primary" :href="withBase((zh ? '/zh' : '') + '/start/quickstart.html')">
      {{ zh ? '快速开始' : 'Quickstart' }}
      <svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M2 10h15m-6-6 6 6-6 6"/></svg>
    </a>
    <button class="tm-copy" type="button" @click="copy" :aria-label="zh ? '复制安装命令' : 'Copy install command'">
      <span ref="source">{{ command }}</span>
      <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-linecap="round" stroke-width="1.7" aria-hidden="true">
        <path v-if="state === 'copied'" d="m4 13 5 5L21 5"/>
        <g v-else><rect x="3" y="7" width="14" height="14" rx="2"/><path d="M7 7V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-2"/></g>
      </svg>
      <span role="status" class="tm-result">
        {{ state === 'ready' ? '' : state === 'copied' ? (zh ? '已复制' : 'Copied') : (zh ? '按 ⌘C 或 Ctrl+C 复制' : 'Press ⌘C or Ctrl+C') }}
      </span>
    </button>
  </div>
</template>
