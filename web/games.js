import { $, elem, icon, all, txt, button, badge, api, toast, routes, dialog } from './common.js'

import { adapterPanel } from './addons.js'
import { gameSignals, hasSignals, initGameSignals } from './game-signals.js'
import { initShift, showShift } from './forza.js'
import { landscape } from './landscape.js'
import { nativeButton } from './native.js'

const channels = {
  re4: ['生化危机 4 脚本', '瞄准时按武器类型调整阻力，开火、换弹、招架与受伤分别反馈。'],
  sts1: ['杀戮尖塔战斗事件', '出牌、格挡、失去生命和胜利分别对应不同的握把触觉。'],
  sts2: ['杀戮尖塔 2 战斗事件', '用两侧握把区分出牌、回合切换、格挡与生命损失。'],
  cs2: ['CS2 游戏状态', '用游戏的 GSI 推送识别本机玩家持枪、射击、换弹和受击。只写入一个配置文件。'],
  ror2: ['雨中冒险 2 插件', '使用本机玩家的战斗与技能状态驱动反馈。仅供单人离线使用。'],
  hollowknight: ['空洞骑士插件', '从游戏动作和命中事件区分挥击、格挡、受击、法术与蓄力。'],
  native: ['DualSense 原生桥接', '原生扳机与触觉由游戏本身提供。蓝牙桥接会让游戏识别到一只虚拟 USB 手柄。'],
  forza: ['车辆遥测反馈', '利用真实的油门、刹车、转速和四轮悬挂数据，还原换挡冲击、路肩和打滑。'],
  generic: [
    'Xbox 通用反馈',
    '优先使用可用的游戏事件。没有事件数据时，根据游戏的双马达震动和扳机行程模拟反馈。',
  ],
  cyberpunk: ['赛博朋克 2077 插件', '读取弹匣、射击、瞄准、换弹和车辆状态。只有检测到对应动作才输出反馈。'],
  rdr2: ['故事模式插件', '通过本机插件识别武器、射击和弓弦状态。只用于离线故事模式。'],
  plugin: ['游戏事件反馈', '接收游戏插件的真实状态，可以区分射击、拉弓、放箭、受击和换弹。'],
  steam: ['Steam 协作', '保留 Steam 的输入映射，同时使用可用的游戏数据。'],
}
const styleHelp = {
  auto: '根据真实震动的变化保留短促冲击，减弱长时间的嗡鸣。只有在扣下扳机且震动突然增强时，扳机才会短暂回弹。',
  free: '保留左右握把的动态反馈，扳机不施加阻力。',
  classic: '按游戏两个震动马达的原始强度比例输出，不联动扳机。',
  pistol: 'L2 轻阻力，R2 有击发阻力。扣动 R2 时，游戏震动可触发短促回弹。',
  bow: '按 R2 行程和按住时长模拟拉弓。充分按压后松开会产生一次弦振，游戏实际装备不影响此预设。',
  melee: 'L2 按压时有格挡阻力，R2 逐段加重，遇到游戏震动时短暂卸力。',
  pedals: '模拟渐进刹车与轻油门。踩下时根据震动变化联动扳机，适合没有车辆遥测的游戏。',
}
let games = [],
  examples = false,
  selected = null,
  filter = 'all',
  status,
  bridge,
  requestNative,
  postChange,
  fetchStatus,
  gameKey = ''
const gameByID = (id) => games.find((g) => g.id === id)
const dataRoute = (g) => g.adapter || g.route === 'forza' || hasSignals(g)
const racing = (g) => ['forza', 'assetto', 'f1'].includes(g.adapter)
const pretty = (r) => routes[r] || '自动匹配'
const routeOf = (g) =>
  g.rule === 'auto' ? g.route : g.rule === 'plugin' && g.adapter && !racing(g) ? g.adapter : g.rule
const sourceTitle = (g) =>
  ({
    re4: '生化危机 4',
    sts1: '杀戮尖塔',
    sts2: '杀戮尖塔 2',
    cyberpunk: '赛博朋克 2077',
    rdr2: '大镖客 2',
    hollowknight: '空洞骑士',
    cs2: 'CS2',
    ror2: '雨中冒险 2',
  })[g.adapter] || '事件'
const effective = (g) =>
  g.rule === 'auto' &&
  ['cyberpunk', 'rdr2', 'hollowknight', 'cs2', 'ror2', 're4', 'sts1', 'sts2'].includes(g.route) &&
  !g.adapter_ready
    ? 'generic'
    : routeOf(g)
export function setGames(data) {
  games = data.games
  examples = !!data.examples
  if (!selected || !gameByID(selected))
    selected = games.find((g) => g.id === status?.routing.game?.id)?.id || games[0]?.id
  txt(
    'game-count',
    examples
      ? '示例游戏库 · 仅预览匹配方案，不读取本机游戏或连接手柄。'
      : '本机识别到 ' + games.length + ' 款游戏，可为单款游戏指定方案。',
  )
  txt('library-count', (examples ? '示例库 · ' : '已识别 ') + games.length + ' 款游戏')
  paintList()
}
function paintList() {
  const query = $('search').value.trim().toLowerCase()
  const list = games.filter((g) => {
    if (filter === 'data' && !dataRoute(g)) return false
    if (filter === 'native' && !g.native_supported) return false
    if (filter === 'xinput' && effective(g) !== 'generic') return false
    return (g.title + ' ' + g.original + ' ' + g.id).toLowerCase().includes(query)
  })
  if (!list.some((g) => g.id === selected)) selected = list[0]?.id
  const nodes = list.map((g) => {
    const b = elem('button', 'game')
    b.dataset.id = g.id
    b.setAttribute('aria-pressed', String(g.id === selected))
    b.onclick = () => select(g.id, true)
    const image = elem('img', 'cover')
    image.alt = ''
    image.loading = 'lazy'
    image.src = g.cover || landscape(g)
    if (g.cover)
      image.onerror = () => {
        image.onerror = null
        image.src = landscape(g)
      }
    b.append(image)
    const meta = elem('span', 'game-meta')
    const pending = g.rule === 'auto' && g.adapter && !racing(g) && !g.adapter_ready && !g.native_supported
    const tuned = effective(g) === 'generic' && g.tuning && g.style === 'auto'
    const caption =
      (g.rule !== 'auto' ? '已指定 · ' : '') + (tuned ? '震动 · ' + g.tuning.name : pretty(effective(g)))
    const extra = hasSignals(g) && effective(g) === 'generic'
      ? g.signals.hud ? ' · 状态栏' : ' · 离线脚本' : ''
    meta.append(
      elem('strong', '', g.title),
      elem('small', '', caption + (pending ? (g.adapter === 'cs2' ? ' · 可启用 GSI' : ' · 可装插件') : extra)),
    )
    b.append(meta, icon('ChevronRight'))
    return b
  })
  $('games-list').replaceChildren(
    ...(nodes.length
      ? nodes
      : [elem('div', 'empty', games.length ? '没有符合条件的游戏' : '未找到已安装的游戏')]),
  )
  select(selected)
}
function select(key, scroll = false) {
  selected = key
  all('.game').forEach((b) => b.setAttribute('aria-pressed', String(Number(b.dataset.id) === selected)))
  $('game-detail').hidden = !gameByID(selected)
  gameKey = ''
  if (status) detail()
  if (scroll && matchMedia('(max-width:820px)').matches) $('game-detail').scrollIntoView({ block: 'nearest' })
}
function guide(g, route, s) {
  const port = s.forza_port
  const addr = '127.0.0.1'
  const common = '开启“自动匹配游戏”，然后正常启动游戏。'
  if (route === 'native' && bridge.usb)
    return [
      '保持 USB 连接，游戏会直接接管反馈，无需 vDS 或管理员权限。',
      '如使用 Steam，建议在这款游戏的“属性 → 控制器”中禁用 Steam 输入。',
      '进入游戏，在手柄选项中开启原生扳机和触觉反馈。',
    ]
  if (route === 'native')
    return [
      bridge.guide,
      '如使用 Steam，请在游戏属性的“控制器”中禁用 Steam 输入。',
      '进入游戏，开启自适应扳机或触觉反馈。中途切换可能需要重启游戏。',
    ]
  if (route === 'forza' && g.adapter === 'assetto')
    return [
      '正常启动游戏并进入驾驶，程序会只读连接游戏公开的共享内存。',
      '推荐保留 Steam 输入或游戏内原有控制器映射，不需要填写 IP 或端口。',
      '驶出维修区后检查车速与挡位。离开驾驶或收到暂停状态时会释放扳机。',
    ]
  if (route === 'forza' && g.adapter === 'f1')
    return [
      '在游戏设置的“遥测设置”里开启 UDP 遥测，关闭 UDP 广播。',
      '目标 IP 填 ' + addr + '，端口填 ' + s.f1_port + '，格式选对应年份。建议每秒 60 次。',
      '进入赛道后检查车速和挡位。也可以将下方方案改为“原生桥接”。',
    ]
  if (route === 'forza')
    return [
      '在游戏的“设置 → HUD 和游戏性”中打开“数据输出”。' + (g.steam_id === 2440510 ? '格式选择 Dash。' : ''),
      '目标 IP 填 ' + addr + '，端口填 ' + port + '。请关闭占用同一端口的其他遥测工具。',
      '开车驶离菜单后检查下方车速和挡位。游戏暂停或停止发包后会自动释放。',
    ]
  if (route === 're4')
    return [
      '先运行兼容的 REFramework，退出游戏后重新扫描。',
      '安装下方的离线脚本，从 Steam 正常启动游戏。',
      '进入单人存档，用不同武器瞄准并开火。游戏暂停或断流后自动释放。',
    ]
  if (route === 'sts1')
    return [
      '订阅并下载 ModTheSpire 和 BaseMod，在下方安装插件。',
      '从 Steam 选择 With Mods，只开启 BaseMod 和 DS4AnyGame。',
      '开始单人战斗。格挡偏左，攻击偏右，失去生命时两侧同时震动。',
    ]
  if (route === 'sts2')
    return [
      '检查本地版本，确认模组存档安排，再安装随附的单人插件。',
      '从游戏内置模组管理器启用 DS4AnyGame STS2。',
      '进入单人战斗。出牌、加格挡或受到伤害后，在此核对游戏信号。',
    ]
  if (route === 'cyberpunk')
    return [
      g.adapter_ready
        ? '已检测到 DS4AnyGame 的 CET 插件。'
        : '安装兼容的 Cyber Engine Tweaks 和随附的 DS4AnyGame 插件。',
      '在“本游戏的方案”选“游戏插件”，保留 Steam 输入。',
      '载入存档，尝试瞄准、换弹或驾驶。游戏暂停时会释放反馈。',
    ]
  if (route === 'cs2')
    return [
      '退出游戏，点下方“启用游戏状态”，只添加 GSI 配置，无需模组加载器。',
      '保留默认控制台端口 26760。若需要手柄操作，请在 Steam 输入中配置按键。',
      '进练习模式射击或换弹。进入菜单或旁观时，扳机会自动释放。',
    ]
  if (route === 'ror2')
    return [
      '仅限单人离线使用。先安装兼容的 BepInEx，再重新扫描游戏库。',
      '安装 DS4AnyGame 插件，重新启动游戏并进入单人关卡。',
      '试用角色技能和攻击，在诊断页查看收到的事件。',
    ]
  if (route === 'hollowknight')
    return [
      '安装适用于游戏 1.5.12620 的 Modding API v78，安装后重新扫描游戏库。',
      g.adapter_ready
        ? '已检测到本程序的插件，请在游戏的模组菜单中确认已开启。'
        : '在下方安装本程序插件，然后重新启动游戏。',
      '进入存档尝试骨钉蓄力、冲刺或施法，诊断页会显示收到的事件。',
    ]
  if (route === 'rdr2')
    return [
      '确认使用故事模式，并已安装兼容的 ScriptHookRDR2 和 ASI 加载器。',
      g.adapter_ready
        ? '已检测到 DS4AnyGame 插件。'
        : '将随附的 DS4AnyGame.RDR2.asi 安装到 RDR2.exe 所在目录。',
      '从故事模式进入游戏，使用弓或枪。进入线上模式前请移除插件和加载器。',
    ]
  if (route === 'plugin')
    return [
      '使用支持 DSX 旧版 UDP 或 DS4AnyGame 事件的游戏插件。',
      '插件目标地址填 ' + addr + '，DSX 使用 6969 端口，游戏事件使用 26761。',
      '进入游戏，并在诊断页确认已接收数据。',
    ]
  if (route === 'steam')
    return [
      '在 Steam 中为本游戏开启 Steam 输入。',
      common,
      '若需要接收 Xbox 震动，可将本游戏的方案改为“Xbox 通用”。',
    ]
  return [
    common,
    '开启游戏内的手柄震动。出现双重输入时，为此游戏关闭 Steam 输入。',
    '可按游戏保存手感预设。普通震动无法准确识别武器和动作。',
  ]
}
function detail() {
  const s = status,
    g = gameByID(selected)
  gameSignals(g, s, examples)
  showShift(s, !!g && (g.steam_id || g.id) === 2483190 && effective(g) === 'forza')
  if (!s || !g) return
  let route = effective(g)
  const active = s.routing.game?.id === g.id
  let indicator = '等待游戏',
    style = ''
  const details = []
  const cp = s.cyberpunk
  const isCP = g.adapter === 'cyberpunk' && cp.active
  const receivedAction =
    ['rdr2', 'hollowknight', 'ror2', 're4', 'sts1', 'sts2'].includes(g.adapter) &&
    s.events?.game?.toLowerCase() === g.adapter
  if (active) {
    indicator = !s.enabled ? '已暂停' : s.routing.error ? '已降级' : s.routing.label
    style = s.routing.error ? 'warn' : s.enabled ? 'good' : ''
    details.push('当前方案 · ' + s.routing.label + '　' + (s.routing.error || s.routing.reason))
  }
  if (active && hasSignals(g) && s.game_signals?.id === g.id && s.game_signals.state === 'active') {
    indicator = g.signals.observer_enabled ? '离线动作' : g.signals.hud ? '状态栏可见' : '已收到脚本数据'
    style = 'good'
    details[0] = s.game_signals.source + '　' + s.game_signals.message
  }
  if (isCP) {
    indicator = cp.in_game ? '已收到游戏状态' : '菜单 / 暂停'
    style = 'good'
    const v = cp.vehicle
    if (v?.driver)
      details.push(
        '驾驶　' +
          Math.round(Math.abs(v.speed) * 3.6) +
          ' km/h　' +
          Math.round(v.rpm) +
          ' rpm　' +
          v.gear +
          ' 挡',
      )
    else if (cp.in_game)
      details.push(
        '弹匣　' + (cp.ammo ?? '—') + ' / ' + (cp.capacity ?? '—') + '　射击计数　' + (cp.shots ?? '—'),
      )
  }
  const provider = racing(g) ? g.adapter : 'forza'
  if (route === 'forza' && s.telemetry && active && provider === s.vehicle_source) {
    const t = s.telemetry
    indicator = t.active ? '已收到车辆数据' : '比赛暂停'
    style = 'good'
    details.push(
      Math.round(t.speed) +
        ' km/h　' +
        Math.round(t.rpm) +
        ' rpm　' +
        (t.f1_gear ?? t.gear) +
        ' 挡　油门 ' +
        Math.round(t.throttle * 100) +
        '%　刹车 ' +
        Math.round(t.brake * 100) +
        '%',
    )
  }
  if (active && g.adapter === 'cs2' && s.cs2?.active) {
    const game = s.cs2
    indicator = game.playing ? '已收到游戏状态' : '菜单 / 旁观'
    style = 'good'
    if (game.playing)
      details.push((game.loading ? '换弹中' : '弹匣　' + (game.clip ?? '—')) + '　射击计数　' + game.shots)
  }
  if (receivedAction) {
    indicator = '已收到游戏事件'
    style = 'good'
    details.push(s.effect.label)
  }
  if (!examples && route === 'forza' && s.sources[provider]?.bound === false) {
    indicator = '端口不可用'
    style = 'warn'
    details.push(s.sources[provider].error || '请在诊断页检查监听端口。')
  } else if (route === 'forza' && active && s.enabled && !s.telemetry && s.routing.route === 'forza') {
    indicator = '等待车辆数据'
    style = 'warn'
    details.push(
      provider === 'assetto'
        ? s.assetto?.error || '等待进入驾驶。'
        : s.sources[provider]?.error || '请确认数据输出已开启，并核对游戏内设置的端口。',
    )
  }
  if (route === 'native' && !active) {
    indicator = bridge.label
    style = bridge.tone
  }
  if (!s.routing.enabled) details.push('自动匹配已关闭，保存的方案将在开启后生效。')
  badge('route-state', indicator, style)
  txt('live-game', details.join('\n'))
  $('live-game').hidden = !details.length
  const key = [
    selected,
    g.rule,
    g.style,
    s.routing.route,
    s.routing.enabled,
    s.forza_port,
    s.f1_port,
    active,
    route === 'native' ? JSON.stringify([bridge.guide, bridge.usb, bridge.setup]) : '',
    g.adapter_ready,
    g.route,
  ].join('|')
  if (key === gameKey) return
  gameKey = key
  const art = g.hero || g.cover
  $('game-art').style.backgroundImage = 'url("' + (art || landscape(g)) + '")'
  $('game-art').classList.toggle('landscape', !art)
  txt('game-title', g.title)
  txt(
    'game-badge',
    (g.store === 'steam' ? 'Steam' : g.store === 'local' ? '本地' : g.store.toUpperCase()) +
      '　·　' +
      (g.rule === 'auto' ? '自动匹配' : '已指定方案'),
  )
  const channel = channels[route] || channels.generic
  const tune = route === 'generic' && g.style === 'auto' ? g.tuning : null
  const fallback = hasSignals(g) && tune ? '无数据时 · ' : ''
  txt('route-name', tune ? fallback + 'Xbox 震动 · ' + tune.name : channel[0])
  const description = route === 'native' ? g.note || channel[1] : channel[1]
  const available = route === 'generic' && g.adapter && !racing(g) && !g.adapter_ready
  txt(
    'route-info',
    description +
      (available
        ? g.adapter === 'cs2'
          ? ' 下方可以启用 GSI 游戏状态。'
          : ' 下方可查看专用插件的安装要求。'
        : ''),
  )
  if (route === 'native' && g.sources?.[0]?.startsWith('https://')) {
    const a = elem('a', '', '支持依据 ↗')
    a.href = g.sources[0]
    a.target = '_blank'
    a.rel = 'noopener noreferrer'
    $('route-info').append(a)
  }
  $('rule').value = g.rule
  $('style-control').hidden =
    effective(g) !== 'generic' &&
    !(active && s.routing.route === 'generic') &&
    !(g.signals?.er_scheme && g.style !== 'auto' && effective(g) === 'steam')
  $('game-style').value = g.style || 'auto'
  txt('style-description', tune?.description || styleHelp[g.style || 'auto'])
  $('route-steps').replaceChildren(
    ...guide(g, route, s).map((t, i) => {
      const li = elem('li')
      li.append(elem('span', 'step-number', i + 1), elem('span', '', t))
      return li
    }),
  )
  const actions = []
  if (route === 'native' && bridge.setup) actions.push(nativeButton(bridge.setup, requestNative))
  if (!s.routing.enabled)
    actions.push(
      button(
        '开启自动匹配',
        'Check',
        () => postChange('routing', { enabled: true }, '自动匹配已开启'),
        route === 'native' && bridge.setup && !bridge.setup.reason ? 'button' : 'button primary',
      ),
    )
  if (g.adapter && !racing(g) && route !== g.adapter && g.adapter_ready) {
    actions.push(
      button(g.adapter === 'cs2' ? '改用 CS2 游戏状态' : '改用' + sourceTitle(g) + ' 插件', 'PlugZap', () =>
        updateRule('plugin'),
      ),
    )
  }
  if (route === 'forza' && provider !== 'assetto')
    actions.push(
      button('配置端口', 'Settings2', () => {
        location.hash = 'system'
        requestAnimationFrame(() => $(provider === 'f1' ? 'f1-port' : 'port').focus())
      }),
    )
  actions.push(
    button(
      '查看诊断',
      'Activity',
      () => (location.hash = route === 'native' ? 'bridge-panel' : 'system'),
      'text',
    ),
  )
  if (g.custom)
    actions.push(
      button(
        '从列表移除',
        'Trash2',
        async () => {
          if (
            !(await dialog(
              '移除本地游戏',
              '仅从本机匹配列表移除「' + g.title + '」。游戏文件和存档会保留。',
              '移除',
              true,
            ))
          )
            return
          try {
            setGames(await api('library/remove', { key: g.id }))
            await fetchStatus()
            toast('已从游戏库移除')
          } catch (err) {
            toast(err.message, true)
          }
        },
        'text secondary',
      ),
    )
  $('route-actions').replaceChildren(...actions)
  adapterPanel(g.addon_kind && !g.adapter ? { ...g, adapter: g.addon_kind } : g, setGames)
}
async function updateRule(route) {
  const game = gameByID(selected)
  if (!game) return
  if (
    route === 'native' &&
    !game.native_supported &&
    !(await dialog(
      '尝试原生桥接',
      '暂未确认这款游戏是否支持原生 DualSense。保存后，服务将在游戏启动时尝试桥接。',
      '保存方案',
      true,
    ))
  ) {
    $('rule').value = game.rule
    return
  }
  const ok = await postChange('routing', { key: game.id, route }, '已保存本游戏的方案')
  if (ok) game.rule = route
  paintList()
}
export function initGames(change, refresh, request) {
  postChange = change
  fetchStatus = refresh
  requestNative = request
  initGameSignals(postChange, fetchStatus)
  initShift(postChange, detail)
  $('add-game').onclick = () => {
    $('add-form').reset()
    $('local-error').hidden = true
    $('add-dialog').showModal()
  }
  $('cancel-add').onclick = $('close-add').onclick = () => $('add-dialog').close()
  $('add-form').onsubmit = async (e) => {
    e.preventDefault()
    if ($('confirm-add').disabled) return
    $('confirm-add').disabled = true
    try {
      const data = await api('library/add', {
        path: $('exe-path').value.trim(),
        title: $('local-name').value.trim(),
      })
      $('search').value = ''
      all('[data-filter]')[0].click()
      selected = data.selected
      setGames(data)
      $('add-dialog').close()
      await fetchStatus()
      $('games-list').querySelector('[aria-pressed=true]')?.scrollIntoView({ block: 'nearest' })
      toast('已加入本地游戏库')
    } catch (err) {
      txt('local-error', err.message)
      $('local-error').hidden = false
    } finally {
      $('confirm-add').disabled = false
    }
  }
  $('rescan').onclick = async () => {
    $('rescan').disabled = true
    try {
      setGames(await api('library/refresh', {}))
      await fetchStatus()
      toast('游戏库已更新')
    } catch (err) {
      toast(err.message, true)
    } finally {
      $('rescan').disabled = false
    }
  }
  $('game-style').onchange = async (e) => {
    const g = gameByID(selected),
      style = e.target.value
    if (!g) return
    $('game-style').disabled = true
    try {
      if (await postChange('routing', { key: g.id, style }, '已保存通用手感')) g.style = style
      gameKey = ''
      detail()
    } finally {
      $('game-style').disabled = false
    }
  }
  $('search').oninput = paintList
  $('rule').onchange = (e) => updateRule(e.target.value)
  $('session-game').onclick = () => {
    $('search').value = ''
    all('[data-filter]')[0].click()
    select(status?.routing.game?.id)
    location.hash = 'games'
    requestAnimationFrame(() =>
      document.querySelector('.game[aria-pressed=true]')?.scrollIntoView({ block: 'nearest' }),
    )
  }
  for (const b of all('[data-filter]'))
    b.onclick = () => {
      filter = b.dataset.filter
      for (const q of all('[data-filter]')) q.setAttribute('aria-pressed', String(b === q))
      paintList()
    }
}
export function gamesStatus(s, native) {
  status = s
  bridge = native
  const r = s.routing,
    g = r.game
  $('session').hidden = !g
  if (g) {
    const styleName =
      s.game_style && s.game_style !== 'auto'
        ? $('game-style').querySelector('[value="' + s.game_style + '"]')?.textContent
        : ''
    txt('session-title', g.title + '　·　' + r.label + (styleName ? ' / ' + styleName : ''))
    txt('session-hint', r.error ? r.error + '，' + r.reason : r.reason)
    $('session-hint').classList.toggle('warn', !!r.error)
    $('session-cover').hidden = !g.cover
    if (g.cover && $('session-cover').getAttribute('src') !== g.cover) $('session-cover').src = g.cover
  }
  detail()
}
