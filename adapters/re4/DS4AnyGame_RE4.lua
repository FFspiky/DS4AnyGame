-- Optional offline RE4 remake telemetry. Only read the local player's managed
-- properties. No game objects survive a sample. The output path is relative to
-- REFramework's data directory, not the autorun directory.
if reframework:get_game_name() ~= "re4" then return end

local OUTPUT = "DS4AnyGame_RE4.json"
local PERIOD, GAP = 40, 250  -- milliseconds
local function clock_ms() return math.floor(os.clock() * 1000) end
local session = tostring(os.time()) .. "-" .. tostring(clock_ms())
local seq, segment, last_tick = 0, 0, nil
local previous, inactive_written

local function read(obj, name, ...)
    if obj == nil then return nil end
    local ok, value = pcall(obj.call, obj, name, ...)
    if ok then return value end
end

local function number(n, max)
    return type(n) == "number" and n >= 0 and n <= max
end

local function equipment_for(player)
    local t = sdk.typeof("chainsaw.PlayerEquipment")
    if not t then return nil end
    return read(read(player, "get_HeadGameObject"), "getComponent(System.Type)", t)
        or read(read(player, "get_BodyGameObject"), "getComponent(System.Type)", t)
end

-- Only use the inventory belonging to this character. Select the overload by
-- its declared signature. get_CurrentAmmo() is an item ID, not a round count.
local function loaded_rounds(player, equipment)
    local inventory = read(equipment, "get_InventoryController")
        or read(read(player, "get_HeadUpdater"), "get_InventoryController")
    if not inventory then return nil end
    local t = inventory:get_type_definition()
    local main = t:get_method("getEquippedWeapon(chainsaw.EquipType)")
    local item
    if main then
        local field = sdk.find_type_definition("chainsaw.EquipType"):get_field("Main")
        local slot = field and field:get_data(nil)
        if type(slot) ~= "number" then return nil end
        item = main:call(inventory, slot)
    else
        item = read(inventory, "getEquippedWeapon()")
    end
    local n = read(item, "get_CurrentAmmoCount")
    if number(n, 9999) and n % 1 == 0 then return math.floor(n) end
end

local function sample()
    local gui = sdk.get_managed_singleton("chainsaw.GuiManager")
    if read(gui, "get_IsPlayingEvent") ~= false then return nil end
    -- The missing L in Inputevel is part of the game's actual API.
    local windows = read(gui, "get_GuiOpenCloseData")
    local level = read(windows, "get_CurrActiveInputevel")
    if type(level) ~= "number" or not (level <= 0) then return nil end
    local pause = sdk.get_managed_singleton("share.PauseManager")
    if pause and read(pause, "isPaused()") ~= false then return nil end

    local manager = sdk.get_managed_singleton("chainsaw.CharacterManager")
    local player = read(manager, "getPlayerContextRef")
    if not player or read(player, "get_IsEventLocked") == true
        or read(player, "get_IsRestrictionAll") == true
        or read(player, "get_IsTalkActing") == true then return nil end
    local hp = read(player, "get_HitPoint")
    local life, max_life = read(hp, "get_CurrentHitPoint"), read(hp, "get_DefaultHitPoint")
    if not number(max_life, 10000000) or not number(life, max_life) or life == 0 then return nil end

    local equipment = equipment_for(player)
    local id = read(equipment, "get_EquipWeaponID()")
    local gun = read(equipment, "get_IsEquipGun")
    if not number(id, 99999) or id % 1 ~= 0 or gun == false
        or read(player, "get_IsWeaponChanging") == true then id = 0 end
    local ammo
    if id > 0 then
        local ok, value = pcall(loaded_rounds, player, equipment)
        if ok then ammo = value end
    end
    local stage = read(player, "get_CurrentStageID")
    local character = read(read(player, "get_HeadGameObject"), "get_Name")
    return {
        -- Local baseline only. Do not serialize game objects, stage or HP.
        stage = type(stage) == "number" and stage or nil,
        character = type(character) == "string" and character or nil,
        life = life, max_life = max_life,
        weapon = math.floor(id), ammo = ammo,
        aim = id > 0 and (read(player, "get_IsHolding") == true
            or read(player, "get_IsAiming") == true),
        block = read(player, "get_IsBigParry") == true and 2
            or (read(player, "get_IsParry") == true and 1 or 0),
        shooting = read(player, "get_IsShooting"),
        dry = read(player, "get_IsShootDryFire"),
        reloading = read(player, "get_IsReloading")
    }
end

-- Keep the latest edge of each kind across file replacements. A reader that
-- missed a frame can still deliver a recent event once, without a backlog.
local function advance(s, tick)
    local p = previous
    s.fire, s.reload, s.hit, s.loss = 0, 0, 0, 0
    if not p or tick - p.tick > GAP or s.character ~= p.character or s.stage ~= p.stage then
        segment = segment + 1
    else
        s.hit, s.loss = p.hit, p.loss
        if s.max_life == p.max_life and s.life < p.life then
            s.hit, s.loss = tick, (p.life - s.life) / p.max_life
        end
        if s.weapon > 0 and s.weapon == p.weapon then
            s.fire, s.reload = p.fire, p.reload
            if s.reloading == true and p.reloading == false then
                s.reload = tick
            elseif s.reloading ~= true and s.dry ~= true then
                if s.ammo ~= nil and p.ammo ~= nil then
                    local used = p.ammo - s.ammo
                    if used > 0 and used <= 6 then s.fire = tick end
                elseif s.ammo == nil and p.ammo == nil and s.dry == false
                    and s.shooting == true and p.shooting == false then
                    s.fire = tick
                end
            end
        end
    end
    s.tick = tick
    previous = s
end

local function publish(stopping)
    local tick = clock_ms()
    if last_tick and tick - last_tick < PERIOD then return end
    last_tick = tick
    local s
    if not stopping then
        local ok, observation = pcall(sample)
        if ok then s = observation end
    end
    if not s then
        previous = nil
        if inactive_written then return end
    else
        inactive_written = false
        advance(s, tick)
    end
    seq = seq + 1
    local frame = {
        schema = 1, game = "re4", session = session, seq = seq, segment = segment,
        tick = tick, sent = os.time(), active = s ~= nil
    }
    if s then
        frame.weapon_id, frame.ammo, frame.aim = s.weapon, s.ammo, s.aim
        frame.block, frame.loss = s.block, s.loss
        frame.fire, frame.reload, frame.hit = s.fire, s.reload, s.hit
    end
    local ok, saved = pcall(json.dump_file, OUTPUT, frame, -1)
    if not s then inactive_written = ok and saved == true end
end

re.on_frame(function() publish(false) end)
re.on_script_reset(function() publish(true) end)
