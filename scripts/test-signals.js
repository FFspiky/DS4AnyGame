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
    combat = false,
    observer = false,
    scheme = 'adaptive',
    power = 'normal',
    count = 0,
    learning = false,
    received = true,
    rev = 1000,
    layouts = 0
  const commands = []
  const scenes = []
  const mock = async (route) => {
    const req = route.request()
    const endpoint = req.url().slice((base + 'api/').length)
    if (!['library', 'status', 'equipment', 'routing', 'reception/clear', 'test'].includes(endpoint))
      return route.continue()
    if (endpoint === 'library') {
      const body = await (await route.fetch()).json()
      delete body.examples
      for (const g of body.games)
        if (g.id === 1245620) {
          g.signals.enabled = enabled
          g.signals.observer_enabled = observer
          g.signals.er_scheme = scheme
          g.signals.er_power = power
          g.signals.build_hint = '本体 2.7.2.0 · 符合插件版本要求'
        }
      for (const g of body.games) if (g.id === 814380) g.signals.combat_enabled = combat
      body.revision = rev
      return route.fulfill({ json: body })
    }
    if (endpoint === 'test') {
      scenes.push(req.postDataJSON().kind)
    } else if (req.method() === 'POST') {
      const b = req.postDataJSON()
      if (b.key === 814380) {
        verify(
          endpoint === 'routing' && typeof b.combat === 'boolean' && !('hud' in b),
          'unexpected consent',
        )
        combat = b.combat
        commands.push('combat-' + combat)
        rev++
        return route.fulfill({
          json: await (await page.request.get(base + 'api/status')).json(),
        })
      }
      verify(b.key === 1245620, 'cross-game request')
      if ('er_scheme' in b || 'er_power' in b) {
        verify(endpoint === 'routing' && Object.keys(b).length === 2, 'mixed settings')
        scheme = b.er_scheme || scheme
        power = b.er_power || power
        rev++
        const state = await (await page.request.get(base + 'api/status')).json()
        state.device.connected = true
        state.routing.revision = rev
        state.routing.enabled = true
        return route.fulfill({json:state})
      }
      if ('observer' in b) {
        verify(
          endpoint === 'routing' && typeof b.observer === 'boolean' && Object.keys(b).length === 2,
          'mixed observer consent',
        )
        observer = b.observer
        commands.push('observer-' + observer)
        rev++
        return route.fulfill({
          json: await (await page.request.get(base + 'api/status')).json(),
        })
      }
      if (endpoint === 'reception/clear') received = false
      commands.push(endpoint === 'reception/clear' ? 'forget' : b.action || String(b.hud))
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
    s.device.connected = true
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
    s.reception = received
      ? [
          {
            id: 1245620,
            frames: 1134567,
            seen: ['精确瞄准界面'],
            changes: {
              '第一格弹药减 1': 164,
              '第二格弹药减 1': 22,
              专注条减少: 11253,
              精力条减少: 1570,
              生命条减少: 788,
            },
          },
        ]
      : []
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
  const demo = async (tag) => {
    const selector = page.locator('#signals-scene')
    const suffixes =
      tag === 'eldenring'
        ? ['', '_extra', '_combat', '_archery']
        : tag === 'sekiro'
          ? ['', '_extra', '_combat']
          : ['', '_extra']
    verify((await selector.locator('option').count()) === suffixes.length, 'missing demo scenes')
    for (const index of suffixes.keys()) {
      await selector.selectOption({ index })
      await click('#signals-demo')
      await page.waitForFunction(() => !document.querySelector('#signals-demo').disabled, null, {
        timeout: 3200,
      })
      verify(scenes.at(-1) === 'demo_' + tag + suffixes[index], 'wrong demo ' + scenes.at(-1))
    }
  }
  const confirm = async (label) =>
    page.getByRole('button', { name: label, exact: true }).click({ timeout: 3000 })
  const wait = async (condition) => page.waitForFunction(condition, null, { timeout: 5000 })
  await page.route(base + 'api/**', mock)
  try {
    await page.setViewportSize({ width: 1440, height: 1000 })
    await page.reload()
    await choose(1245620)
    await demo('eldenring')
    verify(await page.locator('#er-pad-panel').isVisible(), 'missing pad panel')
    for (const [id, value] of [['scheme','off'],['scheme','heavy'],['power','strong']]) {
      await page.selectOption('#er-pad-' + id, value)
      await page.waitForFunction(([key,v]) => {
        const node = document.querySelector('#er-pad-' + key)
        return !node.disabled && node.value === v
      }, [id, value], {timeout:5000})
      verify(await page.locator('#er-pad-demo').isDisabled() === (value === 'off'), 'wrong pad demo state ' + value)
    }
    await click('#er-pad-demo')
    await wait(() => !document.querySelector('#er-pad-demo').disabled)
    verify(scenes.at(-1) === 'pad_er_heavy_strong', 'wrong online preview')
    verify(!enabled && !observer && !commands.length,'preview enabled other sources')
    verify((await page.locator('#observer-version').innerText()).includes('2.7.2.0'), 'missing build hint')
    verify(await page.locator('#game-hud').isVisible(), 'per-title consent absent')
    verify(!(await page.locator('#reception').isVisible()), 'receipt visible before consent')
    await click('#game-hud')
    await page.keyboard.press('Escape')
    verify(!(await page.locator('#game-hud').isChecked()) && !commands.length, 'cancel leaked a setting')
    await click('#game-observer')
    await page.keyboard.press('Escape')
    verify(
      !(await page.locator('#game-observer').isChecked()) && !commands.length,
      'observer cancel changed a setting',
    )
    await click('#game-observer')
    await confirm('仅接收离线动作')
    await wait(
      () =>
        document.querySelector('#game-observer').checked &&
        !document.querySelector('#game-observer').disabled,
    )
    verify(!(await page.locator('#game-hud').isChecked()), 'observer silently enabled HUD')
    verify((await page.locator('#er-pad-status').innerText()).includes('离线'), 'conflicting modes')
    verify(await page.locator('#reception').isVisible(), 'missing observer receipt')
    await click('#game-observer')
    await wait(
      () =>
        !document.querySelector('#game-observer').checked &&
        !document.querySelector('#game-observer').disabled,
    )
    await click('#game-hud')
    await confirm('仅为本游戏开启')
    await wait(
      () => document.querySelector('#game-hud').checked && !document.querySelector('#game-hud').disabled,
    )
    await click('#reception summary')
    verify((await page.locator('#reception-list dt').count()) === 5, 'missing event counters')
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
        const r = document.querySelector('#reception')
        return [
          document.documentElement.scrollWidth - innerWidth,
          e.scrollWidth - e.clientWidth,
          document.querySelector('#er-pad-panel').scrollWidth - document.querySelector('#er-pad-panel').clientWidth,
          r.scrollWidth - r.clientWidth,
          document.querySelector('#observer-option').scrollWidth -
            document.querySelector('#observer-option').clientWidth,
        ]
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
    await click('#reception-clear')
    await page.keyboard.press('Escape')
    verify(received, 'cancelled counter clear was submitted')
    await click('#reception-clear')
    await page.locator('dialog[open] button').filter({ hasText: '清空计数' }).click({ timeout: 3000 })
    await wait(() => document.querySelector('#reception').hidden)
    verify(!received && (await page.locator('#game-hud').isChecked()), 'clear affected HUD or failed')
    await click('#game-hud')
    await wait(() => !document.querySelector('#game-hud').checked)
    for (const id of [814380, 2358720, 1237970, 646570]) {
      await choose(id)
      verify((await page.locator('#game-combat').isVisible()) === (id === 814380), 'wrong log switch')
      if (id === 814380) {
        await click('#game-combat')
        await page.keyboard.press('Escape')
        verify(!combat && !(await page.locator('#game-combat').isChecked()), 'cancelled log consent')
        await click('#game-combat')
        await confirm('开启战斗记录')
        await wait(
          () =>
            document.querySelector('#game-combat').checked &&
            !document.querySelector('#game-combat').disabled,
        )
        verify(!(await page.locator('#game-hud').isChecked()), 'CSV silently enabled HUD')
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
          await page.locator('#combat-option').scrollIntoViewIfNeeded()
          verify(
            await page.evaluate(() => {
              const box = document.querySelector('#combat-option')
              return (
                box.scrollWidth - box.clientWidth <= 1 &&
                document.documentElement.scrollWidth - innerWidth <= 1
              )
            }),
            'CSV overflow ' + width,
          )
          layouts++
        }
        await click('#game-combat')
        await wait(() => !document.querySelector('#game-combat').checked)
      }
      if (id !== 646570) await demo({ 814380: 'sekiro', 2358720: 'wukong', 1237970: 'titanfall2' }[id])
      verify(!(await page.locator('#er-pad-panel').isVisible()), 'another game exposed pad')
      verify(!(await page.locator('#game-observer').isVisible()), 'another game exposed observer')
      verify(!(await page.locator('#equipment').isVisible()), 'another game exposed equipment')
      verify(!(await page.locator('#signals-live').isVisible()), 'other title showed stale stream')
      verify((await page.locator('#game-hud').isVisible()) === (id === 814380), 'wrong title switch')
      verify((await page.locator('#game-signals').isVisible()) === (id !== 646570), 'signals visibility')
    }
    verify(
      commands.join(',') ===
        'observer-true,observer-false,true,learn,cancel,clear,forget,false,combat-true,combat-false',
      'unexpected actions ' + commands,
    )
    verify(errors.length === 0, errors.join(' | '))
    return { layouts, commands, scenes, errors }
  } finally {
    page.off('pageerror', onError)
    await page.unroute(base + 'api/**', mock)
    await page.reload()
  }
}
