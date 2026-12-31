// Both locales share every group, URL and position.
const start = ['Get started', '开始使用', [
  ['', 'Overview', '概览'],
  ['start/quickstart', 'Quickstart', '快速开始'],
  ['start/install', 'Installation', '安装与版本'],
  ['features', 'Features', '核心能力'],
  ['start/choose', 'When to use TiMem', '适用场景']
]]
const concepts = ['Concepts', '核心概念', [
  ['concepts/streams', 'Streams and dependencies', '数据流与依赖'],
  ['concepts/memory', 'Memory model', '记忆模型'],
  ['concepts/design', 'Design philosophy', '设计哲学'],
  ['concepts/retrieval', 'Retrieval', '检索与溯源'],
  ['concepts/time', 'Time and revisions', '时间与修订']
]]
const guides = ['Guides', '开发指南', [
  ['guides/', 'All guides', '按任务查找'],
  ['guides/cross-stream', 'Connect records across streams', '关联不同来源的记录'],
  ['guides/production', 'Sync a data feed', '同步数据流'],
  ['integrations', 'Application integration', '应用接入'],
  ['media', 'Media and recognizers', '媒体与识别器'],
  ['retrieval-pipeline', 'Retrieval pipelines', '检索策略'],
  ['guides/troubleshooting', 'Troubleshooting', '故障排查']
]]
const extension = ['Build and extend', '扩展与原理', [
  ['architecture', 'Architecture', '内部架构'],
  ['processors', 'Stream processors', '数据流处理器'],
  ['sequences', 'Timecoded evidence', '带时间码的证据'],
  ['reader', 'Follow a citation', '追溯引用'],
  ['knowledge', 'Knowledge pages', '知识页面'],
  ['models', 'Local models', '本地模型'],
  ['speech', 'Speech recognition', '语音识别'],
  ['bge', 'Local BGE scoring', '本地 BGE 打分']
]]
const experiments = ['Experimental readers', '实验性读取器', [
  ['discovery', 'Evidence discovery', '发现关联证据'],
  ['directions', 'Possible goals', '潜在目标'],
  ['pursuits', 'Track a pursuit', '追踪持续的追问'],
  ['reflection', 'Compare periods', '对比不同时间段']
]]
const api = ['Python API', 'Python API', [
  ['reference/', 'API overview', '接口概览'],
  ['reference/journal', 'Journal writes', '写入与修订'],
  ['reference/reading', 'Reading memory', '查询与回放'],
  ['reference/types', 'Types and citations', '类型与引用']
]]
const evaluation = ['Evaluation', '评测', [
  ['evaluation/', 'What we measure', '指标与复现'],
  ['benchmarks', 'Benchmark suite', '评测集'],
  ['public', 'LongMemEval & LoCoMo', 'LongMemEval 与 LoCoMo'],
  ['egolife', 'EgoLifeQA', 'EgoLifeQA'],
  ['experiments', 'Model comparisons', '模型对照'],
  ['grouping-study', 'Grouping across days', '跨日归组'],
  ['model-evaluation', 'Local model tests', '本地模型评测']
]]
const studies = ['Reproducible studies', '专项实验', [
  ['snapshots', 'Historical snapshots', '历史快照'],
  ['retention', 'Retention over 100 days', '一百天的记忆'],
  ['revisit', 'Late photo notes', '次日补录照片说明'],
  ['dialogue', 'Overlapping conversations', '交错对话'],
  ['events', 'Event lookup', '事件检索'],
  ['visual', 'Photo retrieval', '照片检索'],
  ['realworld', 'Late audio tracks', '迟到的音轨'],
  ['hapt', 'Sensor replay', '传感器回放']
]]
const project = ['Project', '项目', [
  ['contributing', 'Contributing', '参与贡献'],
  ['releasing', 'Releases and upgrades', '发布与升级']
]]

const groups = [start, concepts, guides, extension, experiments, api, evaluation, studies, project]
export const sidebar = groups.map(([label, zh, items]) => ({
  label,
  translations: { 'zh-CN': zh },
  items: items.map(([path, title, cn]) => {
    if (!title || !cn) throw new Error('Missing translation for ' + path)
    return { slug: path.replace(/\/$/, '') || 'index', label: title, translations: { 'zh-CN': cn } }
  })
}))

export const pages = groups.flatMap(([, , items]) => items.map(([path]) => path))
export const languages = ['', 'zh/']
export const base = '/timem'
export const repo = 'https://github.com/2049lab/timem'
export const source = path => (path.endsWith('/') || !path ? path + 'index' : path)
  .replace(/(^|\/)grouping-study$/, '$1evaluation') + '.md'
export const url = path => base + '/' + path.replace(/\/?$/, path ? '/' : '')
