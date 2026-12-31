<script setup>
import { computed } from 'vue'
import { useData } from 'vitepress'
const { lang } = useData()
const zh = computed(() => lang.value === 'zh-CN')
// Pair F1 in the first table of docs/experiments.md, same SDK and journal.
const pairs = [['Episode pairs', '同一阶段', 69.52, 93.13], ['Cross-day pairs', '跨日关联', 61.62, 95.21]]
</script>
<template>
  <figure class="tm-frame">
    <figcaption>{{ zh ? '配对 F1' : 'Pair F1' }} · {{ zh ? '五个快照' : 'Five snapshots' }}</figcaption>
    <div v-for="[en,cn,rules,model] of pairs" :key="en">
      <strong>{{ zh ? cn : en }}</strong>
      <div class="measure" v-for="(value, i) of [rules,model]" :key="value">
        {{ i ? (zh ? '模型辅助' : 'Model-assisted') : (zh ? '仅用规则' : 'Rules only') }}
        <div class="track"><span :style="{ width: value + '%' }"></span></div>
        <b>{{value}}%</b>
      </div>
    </div>
  </figure>
</template>
<style scoped>
figure {padding:20px 24px; font-size:14px;}
figcaption {color:var(--vp-c-text-2); font-size:13px;}
strong {display:block; margin:12px 0 4px;}
.measure {display:grid; grid-template-columns:8em 1fr 4em; gap:12px; align-items:center; line-height:28px;}
b {font-variant-numeric:tabular-nums;text-align:right;font-weight:550;}
.track {background:var(--vp-c-default-soft);border-radius:2px;}
.track span {display:block;height:12px;background:var(--vp-c-text-3);border-radius:2px;}
.measure:last-child span {background:var(--vp-c-brand-1);}
@media(max-width:540px){figure {padding:12px;font-size:12px;}.measure{gap:6px;}}
</style>
