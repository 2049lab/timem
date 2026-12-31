<script setup>
import { computed, ref } from 'vue'
import { useData } from 'vitepress'

const { lang } = useData()
const zh = computed(() => lang.value === 'zh-CN')
// Same UTC cutoffs and revisions as the tested Quickstart, May 7, 2026.
const states = [
  { step: 'Measured', cn: '完成测量', at: '12:00', cutoff: '12:04:59Z' },
  { step: 'First report', cn: '收到初报', at: '12:05', cutoff: '13:59:59Z', revision: 'v1', value: 920 },
  { step: 'Correction', cn: '收到更正', at: '14:00', cutoff: '14:00:00Z', revision: 'v2', value: 92 }
]
const selected = ref(1)
const current = computed(() => states[selected.value])
</script>

<template>
  <div class="tm-replay tm-frame">
    <div role="group" :aria-label="zh ? '选择查询时点' : 'Choose a snapshot'" class="tm-axis">
      <button v-for="(s,i) in states" :key="s.at" :aria-pressed="selected === i"
        :class="{past: i <= selected}" type="button" @click="selected = i">
        <span>{{ zh ? s.cn : s.step }}</span>
        <i aria-hidden="true"></i>
        <time>{{ s.at }}</time>
      </button>
    </div>
    <output aria-live="polite" aria-atomic="true">
      <span>as_of = {{ current.cutoff }}</span>
      <strong v-if="current.value">{{ current.revision }} &nbsp;{{ current.value }} ms</strong>
      <strong v-else>{{ zh ? '暂无记录' : 'No report' }}</strong>
    </output>
  </div>
</template>

<style scoped>
.tm-replay { margin-top: 21px; }
.tm-axis {
  display: grid;
  grid-template-columns: repeat(3,1fr);
  padding: 22px 0 15px;
  background-image: radial-gradient(var(--tm-dot) .85px, transparent 1px);
  background-size: 17px 17px;
  mask-image: linear-gradient(180deg,#000b,black 14%,black 90%,#000c);
}
.tm-axis button { color: inherit; font-weight: 560; padding: 16px 0 20px; position: relative; line-height: 24px; }
.tm-axis button::before, .tm-axis button::after {
  content: ""; height: 2px; position: absolute; top: calc(50% - 3px);
  width: 50%; background: var(--vp-c-brand-1); left: 0;
}
.tm-axis button::after { left: 50%; }
.tm-axis button:first-child::before, .tm-axis button:last-child::after { display: none; }
.tm-axis i {
  display: block; margin: 20px auto; position: relative; z-index: 1; width: 15px; height: 15px;
  border-radius: 50%; background: var(--vp-c-text-3); transition: box-shadow .18s, background .18s;
}
.tm-axis button.past i { background: var(--vp-c-brand-1); }
.tm-axis button:hover i { box-shadow: 0 0 0 7px var(--tm-selection); }
.tm-axis button[aria-pressed=true] i {
  box-shadow: 0 0 0 7px var(--tm-halo), 0 0 0 15px var(--tm-selection), 0 0 0 16px var(--tm-halo);
}
.tm-axis time { display: block; font-variant-numeric: tabular-nums; font-size: .94em; font-weight: 500; }
output {
  display: flex; align-items: center; justify-content: space-between; gap: 6px; flex-wrap: wrap;
  margin: 0 18px; padding: 13px 8px; font: 15px/1.5 var(--vp-font-family-mono);
  border-top: 1px solid var(--tm-line); font-variant-numeric: tabular-nums;
}
output strong { font-size: 18px; }
@media(max-width:600px) {
  .tm-axis {font-size: 13px; padding: 8px 0 2px;}
  .tm-axis i {width: 12px; height: 12px;}
  output {font-size: 12px; padding: 10px 0; margin:0 10px;}
  output strong {font-size:13px;}
}
</style>
