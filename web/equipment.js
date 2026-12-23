import { $, dialog, toast, txt } from './common.js'

const limit = 12
let current = null
let posting = false

function line(id, text) {
  txt(id, text)
  $(id).hidden = !text
}

function render() {
  if (!current) return
  const { game, status, hudPending } = current
  const eq = status?.equipment
  const count = Number.isInteger(eq?.count) && eq.count >= 0 ? eq.count : null
  const learning = eq?.learning === true
  const enabled = game.signals.enabled === true && !hudPending
  const managed =
    status?.routing?.game?.id === game.id &&
    status.enabled !== false &&
    status.routing.enabled !== false &&
    (status.game_signals == null || status.game_signals.id === game.id)

  txt('equipment-count', (count ?? '—') + ' / ' + limit)
  $('hud-icons').hidden = !(count > 0)
  const seconds = Number.isInteger(eq?.remaining) ? ' · ' + Math.max(0, eq.remaining) + ' 秒' : ''
  line('equipment-timer', learning ? '学习中' + seconds : '')

  let hint = ''
  if (learning) hint = '左下角图标和左上角三条状态栏需同时可见并稳定约 1 秒。'
  else if (count >= limit) hint = '已记满 12 个图标。清空后可重新录入。'
  else if (hudPending) hint = '正在保存状态栏设置…'
  else if (!enabled) hint = '先开启状态栏识别，再为左右手分别记住图标。'
  else if (!managed) hint = '等待反馈引擎接管本游戏后再学习。'
  else if (count == null || eq.can_learn !== true)
    hint = eq?.message ? '' : '请确认手柄已连接且游戏已由反馈引擎接管。'
  else if (!$('equipment-category').value) hint = '选择手别和类别，每次记住一个图标。'
  line('equipment-hint', hint)
  line('equipment-message', eq?.message)
  const matches = []
  if (enabled && managed && count > 0) {
    if (eq.right) matches.push('右手 · ' + eq.right)
    if (eq.left) matches.push('左手 · ' + eq.left)
  }
  line('equipment-matches', matches.length ? '装备格匹配　' + matches.join('　') : '')

  $('equipment-learn').hidden = learning
  $('equipment-learn').disabled =
    posting ||
    learning ||
    !enabled ||
    !managed ||
    count == null ||
    count >= limit ||
    eq.can_learn !== true ||
    !$('equipment-category').value
  $('equipment-cancel').hidden = !learning
  $('equipment-cancel').disabled = posting || !learning
  $('equipment-clear').hidden = !(count > 0)
  $('equipment-clear').disabled = posting || !(count > 0)
}

export function equipmentPanel(target, hudPending) {
  const panel = $('equipment')
  if (!target) {
    if (current) {
      panel.hidden = true
      $('hud-icons').hidden = true
    }
    current = null
    return
  }
  // Keep this identity across status ticks, but invalidate open dialogs on game changes.
  if (current?.game.id !== target.game.id) current = {}
  Object.assign(current, target, { hudPending })
  panel.hidden = false
  render()
}

function allowed(target, action) {
  if (!target || current !== target || posting || location.hash !== '#games' || !$('offline').hidden)
    return false
  const button = $('equipment-' + action)
  return $('equipment').open && !button.hidden && !button.disabled
}

export function initEquipment(postChange) {
  const side = $('equipment-side')
  const category = $('equipment-category')
  category.onchange = render
  async function request(action) {
    const target = current
    if (!allowed(target, action)) return
    const { id, title } = target.game
    const body = { key: id, action }
    if (action === 'learn') {
      body.side = side.value
      body.category = category.value
      const hand = side.selectedOptions[0].text
      const label = hand + ' · ' + category.selectedOptions[0].text
      const confirmed = await dialog(
        '记住' + label + '图标？',
        '仅限「' +
          title +
          '」单人离线。确认后请在 20 秒内切回游戏，让左下角的' +
          hand +
          '武器图标和左上角三条状态栏同时可见，保持稳定约 1 秒。\n\n' +
          '每条记录仅在本机保存所选手别、手动标注的类别和图标特征码。之后仅在开启状态栏识别且游戏位于前台时读取已录入侧的图标区域。不保存或上传画面。\n\n' +
          '装备格匹配后提示阻力，无法确认双持、射箭或格挡等动作。可取消学习或清空记录。',
        '确认学习',
        true,
      )
      if (!confirmed || side.value !== body.side || category.value !== body.category) return
    } else if (action === 'clear') {
      const count = target.status.equipment.count
      const confirmed = await dialog(
        '清空装备图标？',
        '将删除「' +
          title +
          '」全部 ' +
          count +
          ' 条本地记录，包括图标特征码、手别和类别。正在进行的学习也会取消。此操作无法撤销。',
        '确认清空',
        true,
      )
      if (!confirmed) return
      if (count !== current?.status?.equipment?.count) {
        toast('装备记录已变化，请重新确认。')
        return
      }
    }
    if (!allowed(target, action) || current.game.id !== id || current.game.title !== title) {
      toast('游戏或装备状态已变化，请重新确认。')
      return
    }
    posting = true
    render()
    try {
      await postChange('equipment', body)
    } finally {
      posting = false
      render()
    }
  }
  for (const action of ['learn', 'cancel', 'clear']) $('equipment-' + action).onclick = () => request(action)
}
