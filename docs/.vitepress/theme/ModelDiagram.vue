<script setup>
import { useData } from 'vitepress'
import { computed } from 'vue'
defineProps({ mode: { type: String, required: true } })
const { lang } = useData()
const zh = computed(() => lang.value === 'zh-CN')
const reads = [
  ['search()', 'list[Segment]', 'Matching segments', '匹配的片段'],
  ['recall()', 'Story', 'Evidence for one query', '一次提问的证据'],
  ['memories()', 'list[Story]', 'Stored histories', '已归组的记忆']
]
const times = [
  ['09:00', 'Check ran', '运行检查', '—'],
  ['10:00', 'No report', '未收到报告', '[]'],
  ['11:00', 'First report', '收到初报', 'v1 · passed'],
  ['12:00', 'Correction', '收到修订', 'v2 · failed'],
  ['13:00', 'Deletion', '逻辑删除', '[]']
]
</script>
<template>
  <figure class="tm-frame">
    <template v-if="mode === 'memory'">
      <figcaption>{{ zh ? '一段记忆，两个阶段' : 'One memory, two episodes' }} · RX17</figcaption>
      <div class="tm-tree">
        <div v-for="i in [1,2]" :key="i">
          <b>{{ zh ? '阶段' : 'Episode' }} {{ i }}</b>
          <span>{{ i === 1 ? 'audio / run-17' : 'notes / run-18' }} · v1</span>
          <samp v-if="i === 1">00–10 s · started<br>10–20 s · passed</samp>
          <samp v-else>failed</samp>
        </div>
      </div>
    </template>
    <template v-else-if="mode === 'time'">
      <figcaption>RX17 · {{ zh ? '各时刻的检索结果' : 'Search results over time' }} · UTC</figcaption>
      <div class="tm-clocks">
        <div v-for="[hour,en,cn,value] in times" :key="hour">
          <time>{{ hour }}</time><span>{{ zh ? cn : en }}</span><samp>{{ value }}</samp>
        </div>
      </div>
    </template>
    <template v-else>
      <div class="tm-reads">
        <div v-for="[call,type,en,cn] in reads" :key="call">
          <samp>{{ call }}</samp><samp>{{ type }}</samp><span>{{ zh ? cn : en }}</span>
        </div>
      </div>
      <figcaption class="tm-cite">Passage → Link(ref, part) → get(ref) → Event</figcaption>
    </template>
  </figure>
</template>
<style scoped>
figure { font-size: 14px; }
figcaption { padding: 12px 18px; background: var(--vp-c-bg-soft); font-weight: 600; text-align: center; }
samp, .tm-cite { font: 13px/1.7 var(--vp-font-family-mono); }
.tm-tree, .tm-clocks {display:grid; grid-template-columns:1fr 1fr; margin:22px 12px; text-align:center;}
.tm-tree > div { position:relative; display:grid; gap:6px; grid-template-rows:auto auto 1fr; padding:20px 6px 0; }
.tm-tree > div:before { content:""; position:absolute; height:15px; width:50%; border-top:1px solid var(--vp-c-brand-1); }
.tm-tree > div:first-child:before { left:50%; border-left:1px solid var(--vp-c-brand-1); border-radius:8px 0 0; }
.tm-tree > div:last-child:before { border-right:1px solid var(--vp-c-brand-1); border-radius:0 8px 0 0; }
.tm-tree:before {content:"";position:absolute;top:48px;left:50%;height:23px;border-left:1px solid var(--vp-c-brand-1);}
.tm-tree b, .tm-reads samp:first-child, time { color:var(--vp-c-brand-1); font-weight:600; }
.tm-clocks {grid-template-columns:repeat(5,1fr); margin:18px 6px;}
.tm-clocks > div {display:grid; gap:6px; align-items:center; position:relative;}
.tm-clocks time {padding-bottom:12px; border-bottom:1px solid var(--tm-line);}
.tm-clocks time:after {content:""; position:absolute; border-radius:50%; width:8px; height:8px; top:36px; left:calc(50% - 4px); background:var(--vp-c-brand-1);}
.tm-clocks span {padding-top:5px; }
.tm-reads > div {display:grid; gap:4px; grid-template-columns:28% 31% 1fr; align-items:center; margin:0 20px; padding:14px 0;}
.tm-reads > div + div {border-top:1px solid var(--vp-c-divider);}
@media(max-width:660px) {
  .tm-clocks { display:block; margin:12px 18px; }
  .tm-clocks > div { grid-template-columns:50px 1fr auto; text-align:left; padding:5px 0; }
  .tm-clocks time,.tm-clocks span {padding:0;border:none}
  .tm-clocks time:after,.tm-tree:before {display:none;}
  .tm-reads > div {grid-template-columns:1fr auto; margin:0 14px;}
  .tm-reads span {grid-column:1/-1;}
  .tm-tree {margin:14px 3px;}
  .tm-tree span,.tm-tree samp {font-size:12px;}
}
</style>
