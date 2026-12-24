import { $, badge, dialog, elem, txt } from './common.js'
import { equipmentPanel, initEquipment } from './equipment.js'

const sceneSuffixes = ['', '_extra', '_combat', '_archery']
const demos = {
  demo_eldenring: [
    '右手弓与三条状态栏',
    '精确瞄准与两格弹药变化',
    '重击、格挡与盾反',
    '拉弓、松弦与受击',
  ],
  demo_sekiro: ['自身架势与生命', '强敌架势、生命与忍杀标记', '格挡、弹开、架势崩溃与忍杀'],
  demo_wukong: ['棍势升层与蓄力转重棍', '精准闪避、识破与退寸'],
  demo_titanfall2: ['铁驭连射与泰坦开火', '护盾受损、耗尽与濒毁'],
}
let demo = null
let pendingDemo = false
const states = {
  waiting: ['等待中', ''],
  active: ['接收中', 'good'],
  off: ['已关闭', ''],
  unavailable: ['不可用', 'warn'],
}
const saving = new Set()
let hudGame = null
let equipment = null
let reportID = null
let changesKey = ''

function reception(g, status, examples) {
  const enabled =
    !examples &&
    g?.signals &&
    (!g.signals.hud || g.signals.enabled || g.signals.combat_enabled || g.signals.observer_enabled)
  const data = enabled && status?.reception?.find((row) => row.id === g.id && row.frames > 0)
  const panel = $('reception')
  if (reportID !== data?.id) {
    panel.open = false
    $('reception-list').replaceChildren()
    changesKey = ''
  }
  reportID = data?.id
  panel.hidden = !data
  if (!data) return
  const rows = Object.entries(data.changes)
  const total = rows.reduce((sum, [, n]) => sum + n, 0)
  txt(
    'reception-total',
    data.frames.toLocaleString('zh-CN') + ' 帧 · ' + total.toLocaleString('zh-CN') + ' 次变化',
  )
  $('reception-states').hidden = !data.seen.length
  txt('reception-states', '已观察到' + data.seen.join('、'))
  txt(
    'reception-info',
    (g.signals.combat_enabled
      ? '统计实际接收的状态和动作标记'
      : g.signals.hud
        ? '仅统计界面变化'
        : '仅统计脚本信号') + '，不含模拟演示。退出程序后清空。',
  )
  $('reception-empty').hidden = !!rows.length
  $('reception-list').hidden = !rows.length
  const signature = JSON.stringify(rows)
  if (signature === changesKey) return
  changesKey = signature
  $('reception-list').replaceChildren(
    ...rows.map(([name, hits]) => {
      const row = elem('div')
      row.append(elem('dt', '', name), elem('dd', '', hits.toLocaleString('zh-CN')))
      return row
    }),
  )
}

export const hasSignals = (g) => !!g?.signals && Object.keys(g.signals).length > 0

const padTips = {
  adaptive: 'R2 越按越沉，松开卸力。L1 支撑、L2 分段。开启局部识别后可跟随已标注的右手装备。',
  blade: 'R1 清脆，R2 较早达到阻力上限，松手后迅速收尾。',
  heavy: 'R2 阻力缓慢加深，松手时右侧低频回落。按住 L1 时，震动增强会带来左侧冲击。',
  bow: '按住 R1 或 R2 逐渐绷紧右扳机，松手时有两段短促余振。L1 瞄准时左侧提供轻支撑。',
  crossbow: 'R2 中段有阻力点，扣过后短促回弹。R1 按下时同样有轻响般的震感。',
  staff: '双扳机柔和加压，R2 松开时右侧余振稍长。不会推断法术是否施放成功。',
  off: '沿用通用手感。画面识别和离线动作接收分别由下方开关控制。',
}
let padStatus = null
let tryingPad = false
function syncPad(pending) {
  const g = hudGame
  const info = g?.signals
  const show = g?.id === 1245620 && info.observer && Object.hasOwn(padTips, info.er_scheme)
  $('er-pad-panel').hidden = !show
  txt('signals-scope', show ? '可选来源' : '仅限单人离线')
  if (!show) return
  const s = padStatus
  const live = s?.routing?.game?.id === g.id ? s.er_pad : null
  const scheme = info.er_scheme
  const off = scheme === 'off'
  const direct = ['native', 'usb'].includes(s?.mode)
  const route = g.rule === 'auto' ? g.route : g.rule
  const reason = off
    ? '已关闭'
    : info.observer_enabled
      ? '离线接收已开启'
      : !['steam', 'generic'].includes(route)
        ? '请选择通用或 Steam 方案'
        : g.style && g.style !== 'auto'
          ? '请将通用手感改为动态联动'
          : !s?.routing?.enabled
            ? '请开启自动匹配'
            : !s.enabled
              ? '反馈已暂停'
              : !s.device?.connected
                ? '等待手柄'
                : ''
  $('er-pad-scheme').value = scheme
  $('er-pad-power').value = info.er_power
  $('er-pad-scheme').disabled = pending
  $('er-pad-power').disabled = pending || off
  $('er-pad-demo').disabled =
    pending || tryingPad || pendingDemo || off || direct || !s?.enabled || !s.device?.connected
  badge(
    'er-pad-state',
    pending ? '正在保存' : reason ? (off ? reason : '暂未启用') : live?.state || '等待游戏',
    !reason && live?.ready ? 'good' : reason && !off ? 'warn' : '',
  )
  txt('er-pad-hint', padTips[scheme])
  const hint =
    reason ||
    (live?.ready
      ? [live.label, live.rumble ? '近期收到游戏震动' : '按键与扳机', live.last]
          .filter(Boolean)
          .join(' · ')
      : '默认按键布局 · 切出游戏后卸力')
  $('er-pad-status').hidden = off
  txt('er-pad-status', hint)
}

function syncSwitch() {
  const input = $('game-hud')
  const pending = saving.has(hudGame?.id)
  syncPad(pending)
  const checked = hudGame?.signals.enabled === true
  if (input.checked !== checked) input.checked = checked
  input.disabled = !hudGame || pending
  $('hud-option').hidden = !hudGame
  const logAvailable = hudGame?.id === 814380 && hudGame.signals.combat === true
  $('combat-option').hidden = !logAvailable
  $('game-combat').disabled = !logAvailable || pending
  $('game-combat').checked = logAvailable && hudGame.signals.combat_enabled === true
  const canObserve = hudGame?.id === 1245620 && hudGame.signals.observer === true
  $('observer-option').hidden = !canObserve
  const build = canObserve && hudGame.signals.build_hint
  $('observer-version').hidden = !build
  txt('observer-version', build || '')
  $('game-observer').disabled = !canObserve || pending
  $('game-observer').checked = canObserve && hudGame.signals.observer_enabled === true
  equipmentPanel(equipment, pending)
}

export function initGameSignals(postChange, refresh) {
  initEquipment(postChange)
  for (const [id, field] of [
    ['er-pad-scheme', 'er_scheme'],
    ['er-pad-power', 'er_power'],
  ]) {
    $(id).onchange = async (event) => {
      const g = hudGame
      const value = event.target.value
      if (g?.id !== 1245620 || saving.has(g.id) || !$('offline').hidden || $(id).disabled) return
      saving.add(g.id)
      syncSwitch()
      try {
        if (await postChange('routing', { key: g.id, [field]: value }, '已保存法环手感')) {
          if (hudGame?.id === g.id) hudGame.signals[field] = value
          await refresh()
        }
      } finally {
        saving.delete(g.id)
        syncSwitch()
      }
    }
  }
  $('er-pad-demo').onclick = async () => {
    if (hudGame?.id !== 1245620 || $('er-pad-demo').disabled || !$('offline').hidden) return
    const info = hudGame.signals
    const kind = 'pad_er_' + info.er_scheme + '_' + info.er_power
    tryingPad = true
    syncSwitch()
    try {
      await postChange('test', { kind }, '模拟演示 · 不会发送游戏按键')
    } finally {
      tryingPad = false
      syncSwitch()
    }
  }
  $('reception-clear').onclick = async () => {
    const key = reportID
    if (!key || !$('offline').hidden) return
    if (
      !(await dialog(
        '清空本游戏的接收记录？',
        '只清空这款游戏的临时计数，当前反馈和装备记录会保留。',
        '清空计数',
        true,
      ))
    )
      return
    if (reportID !== key || !$('offline').hidden) return
    await postChange('reception/clear', { key }, '已清空本游戏的接收记录')
  }
  $('signals-demo').onclick = async () => {
    if (pendingDemo || !demo || $('signals-demo').disabled || !$('offline').hidden) return
    const index = $('signals-scene').selectedIndex
    if (!demos[demo]?.[index] || sceneSuffixes[index] === undefined) return
    const selected = demo + sceneSuffixes[index]
    pendingDemo = true
    $('signals-demo').disabled = true
    try {
      await postChange('test', { kind: selected }, '正在演示手感 · 1.5 秒后自动结束')
    } finally {
      pendingDemo = false
      await refresh()
    }
  }
  $('game-combat').onchange = async (event) => {
    const g = hudGame
    const combat = event.target.checked
    syncSwitch()
    if (
      g?.id !== 814380 ||
      !g.signals.combat ||
      saving.has(g.id) ||
      !$('offline').hidden ||
      combat === (g.signals.combat_enabled === true)
    )
      return
    if (combat) {
      const ok = await dialog(
        '读取《只狼》的离线战斗记录？',
        '仅限许可的单人离线环境。需要已有兼容工具持续写入本程序目录下的 runtime/sekiro-fights.csv。\n\n' +
          '只在游戏位于前台时读取新增记录，使用玩家动作、时间与生命等数据。不会安装或启动外部工具，不读取游戏内存，不上传日志。原文件可能含角色位置等数据，请在导出端管理和清理。\n\n' +
          '没有实时文件也能单独用状态栏识别。此开关不会开启画面读取。',
        '开启战斗记录',
        true,
      )
      if (
        !ok ||
        hudGame?.id !== g.id ||
        !hudGame.signals.combat ||
        hudGame.signals.combat_enabled ||
        saving.has(g.id) ||
        !$('offline').hidden
      )
        return
    }
    saving.add(g.id)
    syncSwitch()
    try {
      if (
        await postChange('routing', { key: g.id, combat }, combat ? '已开启战斗记录' : '已关闭战斗记录')
      ) {
        const saved = hudGame?.id === g.id ? hudGame : g
        saved.signals.combat_enabled = combat
        await refresh()
      }
    } finally {
      saving.delete(g.id)
      syncSwitch()
    }
  }
  $('game-observer').onchange = async (event) => {
    const g = hudGame
    const observer = event.target.checked
    syncSwitch()
    const allowed = () =>
      g?.id === 1245620 &&
      hudGame?.id === g.id &&
      hudGame.signals.observer === true &&
      !saving.has(g.id) &&
      $('offline').hidden &&
      observer !== (hudGame.signals.observer_enabled === true)
    if (!allowed()) return
    if (observer) {
      const ok = await dialog(
        '接收《艾尔登法环》的离线动作？',
        '仅限已获许可的离线单人环境。需要额外的实验插件，普通 Steam 启动不会提供这些数据。请勿用于联机或受保护会话。\n\n' +
          '只在游戏位于前台时读取本机插件发布的武器、动作、生命和锁定目标变化。不会安装或加载插件、修改存档或开启画面识别。\n\n' +
          '开启后暂停联机增强。关闭此项只停止控制台接收，移除插件需先完整退出游戏。',
        '仅接收离线动作',
        true,
      )
      if (!ok || !allowed()) return
    }
    saving.add(g.id)
    syncSwitch()
    try {
      if (
        await postChange(
          'routing',
          { key: g.id, observer },
          observer ? '已允许接收离线动作' : '已停止接收离线动作',
        )
      ) {
        const saved = hudGame?.id === g.id ? hudGame : g
        saved.signals.observer_enabled = observer
        await refresh()
      }
    } finally {
      saving.delete(g.id)
      syncSwitch()
    }
  }
  $('game-hud').onchange = async (event) => {
    const g = hudGame
    const hud = event.target.checked
    // Keep the switch on the saved value until consent and the write both succeed.
    syncSwitch()
    if (!g || saving.has(g.id) || !$('offline').hidden || hud === (g.signals.enabled === true)) return
    if (hud) {
      const icons = equipment?.game.id === g.id
      const confirmed = await dialog(
        '开启状态栏识别？',
        (icons
          ? '默认手柄增强无需读屏。此授权也适用于正常 Steam 启动，工具未经官方联机认证。仅适用于「'
          : '仅限单人离线使用。此授权只适用于「') +
          g.title +
          '」。\n\n' +
          (icons
            ? '仅在游戏位于前台时读取三条状态栏、中央准星的上下两小块和左下角两个弹药格。如已记住装备图标，还会读取已录入侧的图标区域。'
            : '只在本游戏窗口位于前台时读取四处状态栏区域，识别自己和强敌的生命条、架势条，以及强敌的忍杀标记。') +
          '切出窗口即停止，不保存或上传画面。\n\n' +
          (icons
            ? '状态条不能确认动作结果。记住装备图标需另行确认。'
            : '标记变化无法确认忍杀或弹反动作。') +
          '可随时在本游戏的“游戏状态”中关闭。',
        '仅为本游戏开启',
        true,
      )
      if (
        !confirmed ||
        !hudGame ||
        hudGame.id !== g.id ||
        hudGame.title !== g.title ||
        icons !== (equipment?.game.id === g.id) ||
        hudGame.signals.enabled === true ||
        !$('offline').hidden ||
        saving.has(g.id)
      )
        return
    }
    saving.add(g.id)
    syncSwitch()
    try {
      const ok = await postChange(
        'routing',
        { key: g.id, hud },
        '已' + (hud ? '开启' : '关闭') + '「' + g.title + '」的状态栏识别',
      )
      if (ok) {
        // A library refresh may have replaced the object while the dialog was open.
        const saved = hudGame?.id === g.id ? hudGame : g
        saved.signals.enabled = hud
        await refresh()
      }
    } finally {
      saving.delete(g.id)
      syncSwitch()
    }
  }
}

// Update live text independently of the route cache. The switch keeps its DOM identity.
export function gameSignals(g, status, examples) {
  const live = status?.game_signals
  const info = hasSignals(g) ? g.signals : null
  const panel = $('game-signals')
  reception(g, status, examples)
  if (!info && panel.hidden) return
  panel.hidden = !info
  padStatus = status
  hudGame = info?.hud === true && !examples ? g : null
  // Top-level equipment has no game ID of its own and belongs only to Elden Ring.
  equipment = !examples && g?.id === 1245620 && info?.equipment === true ? { game: g, status } : null
  syncSwitch()
  if (!info) return

  const next = Object.hasOwn(demos, info.demo) ? info.demo : null
  if (demo !== next) {
    $('signals-scene').replaceChildren(...(demos[next] || []).map((label) => elem('option', '', label)))
    demo = next
  }
  const direct = ['native', 'usb'].includes(status?.mode)
  const ready = !examples && !direct && !!status?.enabled && !!status?.device?.connected
  const demoButton = $('signals-demo')
  demoButton.disabled = !ready || !demo || pendingDemo
  const notice = examples
    ? '预览模式'
    : direct
      ? '原生模式由游戏控制'
      : !status?.enabled
        ? '请先恢复反馈'
        : !status?.device?.connected
          ? '等待手柄'
          : ''
  txt('signals-demo-label', '试手感 · 1.5 秒')
  txt('signals-demo-caption', notice ? '模拟演示 · ' + notice : '模拟演示，不计入接收记录')
  const guide = $('signals-guide')
  const link =
    demo && info.demo === 'demo_' + info.guide
      ? 'https://github.com/FFspiky/DS4AnyGame/blob/main/docs/' + info.guide + '.zh-CN.md'
      : ''
  guide.hidden = !link
  if (link && guide.href !== link) guide.href = link
  txt('signals-title', info.title)
  txt('signals-description', info.description)
  txt('signals-notes', info.notes)
  $('signals-notes').hidden = !info.notes
  if (info.hud)
    txt(
      'hud-scope',
      info.equipment
        ? '前台仅读取状态栏、准星区域和两个弹药格。'
        : '前台仅读取自身和强敌状态栏、忍杀标记。',
    )

  const match = !examples && live && live.id === g.id && Object.hasOwn(states, live.state) ? live : null
  const idle = examples
    ? '示例'
    : info.hud && !info.enabled && !info.combat_enabled && !info.observer_enabled
      ? '已关闭'
      : '等待游戏'
  const [label, tone] = match ? states[match.state] : [idle, '']
  badge('signals-state', label, tone)
  const last = match?.state === 'active' || match?.state === 'waiting' ? match.last : ''
  txt('signals-source', match?.source)
  txt('signals-message', match?.message)
  txt('signals-last', last)
  $('signals-current').hidden = !match?.source && !match?.message
  $('signals-event').hidden = !last
  $('signals-live').hidden = $('signals-current').hidden && !last
}
