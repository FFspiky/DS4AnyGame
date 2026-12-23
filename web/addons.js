import { $, elem, button, badge, dialog, api, toast } from './common.js'

const titles = {
  wukong: '黑神话：悟空',
  titanfall2: '泰坦陨落 2 战役',
  re4: '生化危机 4 重制版',
  sts1: '杀戮尖塔',
  sts2: '杀戮尖塔 2',
  cs2: 'CS2 游戏状态',
  ror2: '雨中冒险 2',
  cyberpunk: '赛博朋克 2077',
  rdr2: '大镖客 2 故事模式',
  hollowknight: '空洞骑士',
}
const dependency = {
  wukong: 'UE4SS Lua 模组说明',
  titanfall2: 'Northstar 模组说明',
  re4: 'REFramework',
  sts1: 'BaseMod 与 ModTheSpire',
  sts2: 'Mega Crit 模组说明',
  cs2: 'Valve GSI 说明',
  ror2: 'BepInEx',
  cyberpunk: 'Cyber Engine Tweaks',
  rdr2: 'ScriptHookRDR2 与 ASI 加载器',
  hollowknight: 'Hollow Knight Modding API v78',
}
const intro = {
  wukong: '只在已有兼容 UE4SS 的单人环境放置 Lua 脚本和启用标记。安装后以接收到棍势数据为准。',
  titanfall2: '仅向已有 Northstar 默认配置添加战役脚本和清单。在模组菜单确认启用，仅限单人离线战役。',
  re4: '仅供离线单人。使用 REFramework 脚本，依据武器、弹药、瞄准、招架和受伤状态反馈。需要先运行一次兼容的 REFramework。',
  sts1: '需订阅 ModTheSpire 和 BaseMod。从 Steam 选择 With Mods，只勾选 BaseMod 和本插件。普通启动不加载卡牌反馈。',
  sts2: '使用内置模组加载器，仅匹配 v0.115.0 的指定构建与单人模式。留意游戏的模组存档提示，联机前请移除。',
  cs2: '读取本机玩家的武器、弹匣与生命值。安装仅添加一份 GSI 配置，使用控制台默认端口 26760。手柄按键请用 Steam 输入映射。',
  ror2: '仅供单人离线。根据本机玩家的攻击、技能和受击状态发送反馈，进入多人模式前请移除插件。',
  cyberpunk: '通过 CET 读取武器、弹匣、瞄准、受击与驾驶数据。游戏使用原生桥接时不叠加插件效果。',
  rdr2: '识别射击、拉弓、放箭、骑马和受击。仅用于离线故事模式，进入线上模式前必须移除模组、加载器和 ScriptHook。',
  hollowknight:
    '识别骨钉挥击、命中、蓄力、冲刺、法术、格挡、落地和受伤。适用于游戏 1.5.12620 和 Modding API v78。',
}
let busy = false
async function manage(g, action, includeRuntime, update) {
  if (busy) return
  const story = g.adapter === 'rdr2',
    install = action !== 'remove'
  const name = titles[g.adapter]
  let copy = install
    ? '请先退出游戏。将在游戏目录放入 DS4AnyGame 的适配文件，遇到不同版本的同名文件会停止安装。'
    : '请先退出游戏。程序会先备份，再移除与本版完全匹配的插件文件。'
  if (g.adapter === 'cs2')
    copy = install
      ? '请退出游戏。将在 game/csgo/cfg 添加一个 GSI 配置文件。游戏只向本机控制台推送玩家状态与武器信息。Steam ID 只用于排除旁观，不写入日志。'
      : '请先退出游戏。程序会备份并移除自己生成的 GSI 配置，保留其他配置。'
  const offline = ['re4', 'ror2', 'sts2', 'wukong', 'titanfall2'].includes(g.adapter)
  if (g.adapter === 'wukong' && install)
    copy +=
      '\n\n仅放置 DS4AnyGame_Wukong 内的 main.lua 和 enabled.txt。后者会启用此模组。不更改 mods.txt。'
  if (g.adapter === 'titanfall2' && install)
    copy +=
      '\n\n仅为已有的 Northstar 默认配置添加 DS4AnyGame.Campaign 清单和脚本。原版客户端不会加载它。'
  if (g.addon?.legacy)
    copy =
      '请完全退出游戏。仅处理与 0.4.0 发布包完全匹配的两个文件，先备份到 runtime/backups，再' +
      (install ? '更新离线脚本。' : '移除旧版脚本。') +
      '不改动其他模组、加载器和存档。'
  if (offline && install) copy += '\n\n仅限单人离线使用，进入多人游戏前请移除插件。'
  if (g.adapter === 'sts2' && install) copy += ' 游戏可能为模组创建单独的存档。请先确认存档安排。'
  if (g.adapter === 'sts1' && install)
    copy += '\n\n从 Steam 中选择 With Mods，只勾选 BaseMod 和本插件。'
  if (story) {
    if (install && includeRuntime)
      copy +=
        '\n\n将从本机已校验的 ScriptHookRDR2.zip 安装 ScriptHookRDR2.dll 和 dinput8.dll，不安装训练器。'
    if (!install)
      copy += includeRuntime
        ? '\n\n同时移除本程序安装的 ScriptHookRDR2.dll 和 dinput8.dll。检测到其他 ASI 文件会停止操作。'
        : '\n\n保留第三方 ScriptHook 和加载器。即使只留下加载器，也请勿进入线上模式。'
    if (install)
      copy +=
        '\n\n仅用于离线故事模式。安装后请勿进入 Red Dead Online。回到线上模式前必须移除插件、ScriptHook 与加载器。'
  }
  const verb = action === 'update' ? '更新' : install ? '安装' : '移除'
  if (
    !(await dialog(
      verb + name + (g.adapter === 'cs2' ? '配置' : '插件'),
      copy,
      install && story
        ? '仅用于离线故事模式，继续安装'
        : install && offline
          ? '仅用于单人离线，继续' + verb
          : '确认' + verb,
      true,
    ))
  )
    return
  busy = true
  try {
    const data = await api(
      'library/adapter',
      {
        key: g.id,
        action,
        include_runtime: includeRuntime,
        offline: (story || offline) && install,
      },
      24000,
    )
    update(data)
    toast(data.message, false, 5200)
  } catch (err) {
    toast(err.message, true)
  } finally {
    busy = false
  }
}
export function adapterPanel(g, update) {
  const panel = $('addon'),
    a = g.addon
  panel.hidden = !a
  if (!a) return
  const kind = g.adapter,
    dep = dependency[kind]
  const line = elem('div', 'split')
  const title = elem('h3', '', titles[kind] + (kind === 'cs2' ? '配置' : '插件'))
  const state = elem('span')
  badge(
    state,
    a.conflict
      ? '需核对版本'
      : a.legacy
        ? '旧版已安装'
        : g.adapter_ready
          ? '已安装'
          : a.installed
            ? '缺少前置组件'
            : '未安装',
    g.adapter_ready && !a.conflict ? 'good' : a.conflict ? 'warn' : '',
  )
  line.append(title, state)
  const desc = elem('p', 'small', intro[kind])
  const actions = elem('div', 'row')
  if (a.conflict) desc.append(' 已有不同版本的同名文件，请先备份并移走，程序不会覆盖。')
  else if (!a.available) desc.append(' 缺少发布包内的适配文件，请重新解压完整程序。')
  else {
    if (!a.ready && ['wukong', 'titanfall2'].includes(kind))
      desc.append(' 尚未识别到兼容的模组目录。可继续使用 Xbox 震动，程序不会安装加载器。')
    else if (!a.ready && kind === 'sts2') desc.append(' 当前游戏构建与适配器不匹配，已暂停安装。')
    else if (!a.ready && !a.story_cached)
      desc.append(
        kind === 'cs2'
          ? ' 未找到完整的 CS2 游戏目录，请检查安装。'
          : ' 需要先安装 ' + dep + '，完成后重新扫描游戏库。',
      )
    if (a.story_cached) desc.append(' 已检测到本机的 ScriptHookRDR2 安装档案。')
    if (!a.installed && (a.ready || a.story_cached))
      actions.append(
        button(
          kind === 'cs2' ? '启用游戏状态' : a.story_cached ? '安装离线插件及依赖' : '安装游戏插件',
          'PlugZap',
          () => manage(g, 'install', a.story_cached, update),
          'button primary',
        ),
      )
    if (a.installed) {
      if (a.legacy && a.ready)
        actions.append(
          button(
            '更新离线脚本',
            'RefreshCw',
            () => manage(g, 'update', false, update),
            'button primary',
          ),
        )
      if (a.story_owned)
        actions.append(
          button('移除插件及本程序安装的依赖', 'Trash2', () => manage(g, 'remove', true, update)),
        )
      actions.append(
        button(
          kind === 'cs2' ? '移除游戏状态配置' : a.story_owned ? '仅移除插件' : '移除本程序的插件',
          'Trash2',
          () => manage(g, 'remove', false, update),
          'text secondary',
        ),
      )
    }
  }
  const ref = elem('a', 'text', dep + ' ↗')
  ref.href = a.url
  ref.rel = 'noopener noreferrer'
  ref.target = '_blank'
  actions.append(ref)
  panel.replaceChildren(line, desc, actions)
}
