// Run only against scripts/preview.py --examples. Mock the game and the connected pad,
// never request desktop access or write to the real controller service.
async (page) => {
  const base = 'http://127.0.0.1:26763/'
  await page.goto(base + '#games')
  const verify = (ok, message) => {
    if (!ok) throw new Error(message)
  }
  verify(
    await page.evaluate(async () => (await (await fetch('/api/library')).json()).examples === true),
    'Examples required',
  )
  const errors = []
  const onError = (e) => errors.push(e.message)
  page.on('pageerror', onError)
  let selected = 1245620,
    enabled = false,
    count = 0,
    learning = false,
    rev = 1000,
    layouts = 0
  const commands = []
  const mock = async (route) => {
    const req = route.request()
    const endpoint = req.url().slice((base + 'api/').length)
    if (!['library', 'status', 'equipment', 'routing'].includes(endpoint)) return route.continue()
    if (endpoint === 'library') {
      const body = await (await route.fetch()).json()
      delete body.examples
      for (const g of body.games) if (g.id === 1245620) g.signals.enabled = enabled
      body.revision = rev
      return route.fulfill({ json: body })
    }
    if (req.method() === 'POST') {
      const b = req.postDataJSON()
      verify(b.key === 1245620, 'cross-game request')
      commands.push(b.action || String(b.hud))
      if (endpoint === 'routing') {
        enabled = b.hud
        rev++
      }
      if (b.action === 'learn') {
        verify(b.side === 'right' && b.category === 'bow', 'wrong equipment')
        learning = true
      }
      if (b.action === 'cancel') learning = false
      if (b.action === 'clear') count = 0
    }
    const s = await (await page.request.get(base + 'api/status')).json()
    s.routing.revision = rev
    s.routing.game = { id: selected, title: '界面测试' }
    s.routing.route = 'generic'
    s.routing.enabled = true
    s.game_signals = {
      id: selected,
      source: '模拟样本',
      state: 'active',
      message: '接收状态栏变化',
      last: '精力条减少',
    }
    s.equipment = {
      count,
      learning,
      remaining: learning ? 17 : 0,
      can_learn: enabled && !learning,
      left: '',
      right: count ? '弓' : '',
      message: '',
    }
    return route.fulfill({ json: s })
  }
  const choose = async (id) => {
    const btn = page.locator('.game[data-id="' + id + '"]')
    await btn.waitFor({ state: 'attached', timeout: 5000 })
    await btn.click({ timeout: 5000 })
  }
  const click = async (q) => page.locator(q).click({ timeout: 3500 })
  const confirm = async (label) =>
    page.getByRole('button', { name: label, exact: true }).click({ timeout: 3000 })
  const wait = async (condition) => page.waitForFunction(condition, null, { timeout: 5000 })
  await page.route(base + 'api/**', mock)
  try {
    await page.setViewportSize({ width: 1440, height: 1000 })
    await page.reload()
    await choose(1245620)
    verify(await page.locator('#game-hud').isVisible(), 'per-title consent absent')
    await click('#game-hud')
    await page.keyboard.press('Escape')
    verify(!(await page.locator('#game-hud').isChecked()) && !commands.length, 'cancel leaked a setting')
    await click('#game-hud')
    await confirm('仅为本游戏开启')
    await wait(
      () => document.querySelector('#game-hud').checked && !document.querySelector('#game-hud').disabled,
    )
    await click('#equipment summary')
    await page.locator('#equipment-category').selectOption('bow')
    await click('#equipment-learn')
    await confirm('确认学习')
    await wait(() => !document.querySelector('#equipment-cancel').hidden)
    await click('#equipment-cancel')
    await wait(() => document.querySelector('#equipment-cancel').hidden)
    count = 2
    await wait(() => !document.querySelector('#equipment-clear').hidden)
    for (const [width, height] of [
      [320, 740],
      [390, 844],
      [768, 1024],
      [1024, 768],
      [1280, 800],
      [1440, 1000],
      [1920, 1080],
    ]) {
      await page.setViewportSize({ width, height })
      await page.locator('#equipment').scrollIntoViewIfNeeded()
      const result = await page.evaluate(() => {
        let e = document.querySelector('#equipment')
        return [document.documentElement.scrollWidth - innerWidth, e.scrollWidth - e.clientWidth]
      })
      verify(
        result.every((n) => n <= 1),
        'overflow ' + width + ' ' + result,
      )
      layouts++
    }
    await click('#equipment-clear')
    await confirm('确认清空')
    await wait(() => document.querySelector('#equipment-clear').hidden)
    await click('#game-hud')
    await wait(() => !document.querySelector('#game-hud').checked)
    for (const id of [814380, 2358720, 1237970, 646570]) {
      await choose(id)
      verify(!(await page.locator('#equipment').isVisible()), 'another game exposed equipment')
      verify(!(await page.locator('#signals-live').isVisible()), 'other title showed stale stream')
      verify((await page.locator('#game-hud').isVisible()) === (id === 814380), 'wrong title switch')
      verify((await page.locator('#game-signals').isVisible()) === (id !== 646570), 'signals visibility')
    }
    verify(commands.join(',') === 'true,learn,cancel,clear,false', 'unexpected actions ' + commands)
    verify(errors.length === 0, errors.join(' | '))
    return { layouts, commands, errors }
  } finally {
    page.off('pageerror', onError)
    await page.unroute(base + 'api/**', mock)
    await page.reload()
  }
}
