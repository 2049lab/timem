// The first three groups and the reference are available in both languages.
// Specialist reports keep their original titles, dates and score definitions.
const start = ['Get started', '开始使用', [
  ['', 'Overview', '概览'],
  ['start/quickstart', 'Quickstart', '快速开始'],
  ['start/install', 'Installation', '安装与版本'],
  ['start/choose', 'When to use TiMem', '适用场景']
]]
const concepts = ['Concepts', '核心概念', [
  ['concepts/memory', 'Memory model', '记忆模型'],
  ['concepts/time', 'Time and revisions', '时间与修订'],
  ['concepts/retrieval', 'Retrieval', '检索与溯源']
]]
const guides = ['Guides', '开发指南', [
  ['guides/', 'All guides', '按任务查找'],
  ['guides/production', 'Sync a data feed', '同步数据流'],
  ['integrations', 'Application integration'],
  ['media', 'Media and recognizers'],
  ['retrieval-pipeline', 'Retrieval pipelines'],
  ['guides/troubleshooting', 'Troubleshooting', '故障排查']
]]
const extension = ['Build and extend', '扩展与原理', [
  ['architecture', 'Architecture'],
  ['processors', 'Stream processors'],
  ['sequences', 'Timecoded evidence'],
  ['reader', 'Follow a citation'],
  ['knowledge', 'Knowledge pages'],
  ['models', 'Local models'],
  ['speech', 'Speech recognition'],
  ['bge', 'Local BGE scoring']
]]
const experiments = ['Experimental readers', '实验性读取器', [
  ['discovery', 'Evidence discovery'],
  ['directions', 'Possible goals'],
  ['pursuits', 'Track a pursuit'],
  ['reflection', 'Compare periods']
]]
const api = ['Python API', 'Python API', [
  ['reference/', 'API overview', '接口概览'],
  ['reference/journal', 'Journal writes', '写入与修订'],
  ['reference/reading', 'Reading memory', '查询与回放'],
  ['reference/types', 'Types and citations', '类型与引用']
]]
const evaluation = ['Evaluation', '评测', [
  ['evaluation/', 'What we measure', '指标与复现'],
  ['benchmarks', 'Benchmark suite'],
  ['public', 'LongMemEval & LoCoMo'],
  ['egolife', 'EgoLifeQA'],
  ['experiments', 'Model comparisons'],
  ['grouping-study', 'Grouping across days'],
  ['model-evaluation', 'Local model tests']
]]
const studies = ['Reproducible studies', '专项实验', [
  ['snapshots', 'Historical snapshots'],
  ['retention', 'Retention over 100 days'],
  ['revisit', 'Late photo notes'],
  ['dialogue', 'Overlapping conversations'],
  ['events', 'Event lookup'],
  ['visual', 'Photo retrieval'],
  ['realworld', 'Late audio tracks'],
  ['hapt', 'Sensor replay']
]]
const project = ['Project', '项目', [
  ['contributing', 'Contributing', '参与贡献'],
  ['releasing', 'Releases and upgrades']
]]

const groups = [start, concepts, guides, extension, experiments, api, evaluation, studies, project]
const evaluations = [...evaluation[2], ...studies[2]].map(([path]) => path.replace(/\/$/, ''))
const evalPattern = '(' + evaluations.join('|') + ')(/|$)'

export function navigation(zh, repo, version) {
  const root = zh ? '/zh/' : '/'
  const lang = (en, cn) => zh ? cn : en
  const sidebar = groups.map(([en, cn, rows], index) => {
    const items = rows
      .filter(([, , translated]) => !zh || translated)
      .map(([path, label, localized]) => ({ text: lang(label, localized), link: root + path }))
    if (zh && en === 'Guides') items.splice(2, 0, { text: '中文实战手册', link: '/zh/handbook' })
    if (zh && en === 'Project') items.push({ text: '英文专题目录', link: '/guides/' })
    return { text: lang(en, cn), items, ...(index > 2 && !zh && {collapsed: true}) }
  }).filter(group => group.items.length)
  return {
    sidebar,
    nav: [
      { text: lang('Guide', '指南'), link: root, activeMatch: '^' + root + '(?!reference/|' + evalPattern + ')' },
      { text: 'API', link: root + 'reference/', activeMatch: '^' + root + 'reference/' },
      { text: lang('Evaluation', '评测'), link: root + 'evaluation/', activeMatch: '^' + root + evalPattern },
      { text: version, items: [
        { text: lang('PyPI release', 'PyPI 发行包'), link: 'https://pypi.org/project/timem-core/' + version + '/' },
        { text: lang('Development branch', '开发分支'), link: repo + '/tree/main' },
        { text: lang('Release notes', '发布记录'), link: repo + '/releases' }
      ] },
      { component: 'LanguageLink' }
    ],
    editLink: { pattern: repo + '/edit/main/docs/:path', text: lang('Edit this page on GitHub', '在 GitHub 上编辑此页') },
    outline: { label: lang('On this page', '本页目录'), level: 2 },
    docFooter: { prev: lang('Previous', '上一篇'), next: lang('Next', '下一篇') },
    sidebarMenuLabel: lang('Menu', '目录'),
    returnToTopLabel: lang('Back to top', '回到顶部'),
    darkModeSwitchLabel: lang('Appearance', '外观')
  }
}

export function counterpart(file) {
  if (file === 'zh/handbook.md' || file === 'zh.md') return '/guides/'
  if (file.startsWith('zh/')) return '/' + file.slice(3)
  if (file.includes('/') || file === 'index.md' || file === 'contributing.md') return '/zh/' + file
  return new RegExp('^' + evalPattern).test(file.slice(0, -3)) ? '/zh/evaluation/' : '/zh/guides/'
}
