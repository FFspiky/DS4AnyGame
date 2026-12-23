-- DS4AnyGame / Black Myth: Wukong. Optional offline UE4SS Lua producer.
-- Use only the current local pawn. No callbacks on game functions, no writes
-- to any UObject. The only output is our own small file beside this script.
local UE = require("UEHelpers")
if not debug or not debug.getinfo or not io or not io.open then return end
local source = debug.getinfo(1, "S").source:gsub("\\", "/")
local folder = source:match("^@(.+/)[^/]+$")
if not folder or not folder:lower():match("/ds4anygame_wukong/scripts/$") then return end
local output = folder .. "DS4AnyGame_Wukong.json"
local function millis() return math.floor(os.clock() * 1000) end
local session = tostring(os.time()) .. "-" .. tostring(millis())
local interval, gap = 50, 250
local last_tick, previous, stopped, quiet, world_time
local seq, segment = 0, 0

-- EBGUAttrFloat and EBGUSimpleState in the public Lua declarations.
local HP_MAX, HP = 1, 151
local LEVEL_MAX, LEVEL, FOCUS_MAX, FOCUS = 37, 187, 39, 191
local IGNORE_ALL_INPUT, PLAYER_IN_SEQUENCE = 6, 56
local GP, GP_COMBO, HEAVY_RECOVERY, LIGHT_RECOVERY = 288, 1007, 1990, 1993
local SMASH_WINDOW, RETREAT_WINDOW, RETREAT_GP, DODGE = 287, 293, 295, 1020
local function valid(obj) return obj and obj:IsValid() end
local function finite(n, max) return type(n) == "number" and n >= 0 and n <= max end
local function integer(n, max) return finite(n, max) and n % 1 == 0 end
local function optional(fn, ...)
    local ok, value = pcall(fn, ...)
    if ok then return value end
end

local function buff(lib, pawn, id)
    local value = lib:BGUHasBuffByID(pawn, id)
    if type(value) == "boolean" then return value end
end

local function casting(pawn)
    local skills = StaticFindObject("/Script/b1-Managed.Default__BGUFuncLibSkillCS")
    if valid(skills) then
        local n = skills:BGUGetCastingSkillID(pawn)
        if n == -1 then return 0 end
        if integer(n, 100000000) then return n end
    end
end

local function locked_enemy(lib, pawn)
    local target = lib:GetUnitLockTargetActor(pawn)
    if not valid(target) or lib:BGUIsEnemyTeam(pawn, target) ~= true then return nil end
    local hp, max = lib:GetAttrValue(target, HP), lib:GetAttrValue(target, HP_MAX)
    if not finite(max, 100000000) or max == 0 or not finite(hp, max) then return nil end
    local name = target:GetFullName()
    if type(name) ~= "string" or name == "" then return nil end
    return {name = name, hp = hp, max = max}
end

local function sample()
    local pc = UE.GetPlayerController()
    if not valid(pc) or pc:IsLocalPlayerController() ~= true then return nil, 1 end
    local pawn = pc.Pawn
    if not valid(pawn) or pawn:GetClass():GetFName():ToString() ~= "Unit_Player_Wukong_C" then
        return nil, 1
    end
    local system, game = UE.GetKismetSystemLibrary(), UE.GetGameplayStatics()
    if not valid(system) or not valid(game) then return nil, 5 end
    if system:IsStandAlone(pawn) ~= true or game:GetNumLocalPlayerControllers(pawn) ~= 1 then
        return nil, 2
    end
    if game:IsGamePaused(pawn) ~= false
        or pc.bShowMouseCursor == true or (pc:IsMoveInputIgnored() and pc:IsLookInputIgnored()) then
        return nil, 3
    end

    local lib = StaticFindObject("/Script/b1-Managed.Default__BGUFunctionLibraryCS")
    if not valid(lib) then return nil, 5 end
    if lib:BGUHasUnitSimpleState(pawn, IGNORE_ALL_INPUT) ~= false
        or lib:BGUHasUnitSimpleState(pawn, PLAYER_IN_SEQUENCE) ~= false then return nil, 3 end
    local hp, max = lib:GetAttrValue(pawn, HP), lib:GetAttrValue(pawn, HP_MAX)
    local level, cap = lib:GetAttrValue(pawn, LEVEL), lib:GetAttrValue(pawn, LEVEL_MAX)
    local focus, limit = lib:GetAttrValue(pawn, FOCUS), lib:GetAttrValue(pawn, FOCUS_MAX)
    if hp == 0 then return nil, 1 end
    if not finite(max, 10000000) or not finite(hp, max)
        or not integer(cap, 8) or cap == 0 or not integer(level, cap)
        or not finite(limit, 1000000) or limit <= 0 or not finite(focus, limit) then return nil, 4 end

    local world_time, actor = game:GetTimeSeconds(pawn), pawn:GetFullName()
    if not finite(world_time, 100000000) or type(actor) ~= "string" or actor == "" then return nil, 5 end
    local gp, combo = optional(buff, lib, pawn, GP), optional(buff, lib, pawn, GP_COMBO)
    local parry
    if gp ~= nil and combo ~= nil then parry = gp and combo end
    -- The shared success pair is required. Neither window is an action by itself.
    local branch = 0
    if parry and previous and previous.gp == false then
        local a = optional(buff, lib, pawn, SMASH_WINDOW)
        local b = optional(buff, lib, pawn, RETREAT_WINDOW)
        local c = optional(buff, lib, pawn, RETREAT_GP)
        if a == true and b == false and c == false then branch = 1 end
        if a == false and b == true and c == true then branch = 2 end
    end
    return {
        -- Only scalars are retained. Object names, HP and level names never leave Lua.
        actor = actor, world_time = world_time, hp = hp, max = max,
        level = level, cap = cap, focus = focus, limit = limit,
        skill = optional(casting, pawn), gp = parry, branch = branch,
        dodge = optional(buff, lib, pawn, DODGE), enemy = optional(locked_enemy, lib, pawn),
        heavy = optional(buff, lib, pawn, HEAVY_RECOVERY),
        light = optional(buff, lib, pawn, LIGHT_RECOVERY)
    }
end

-- Only the charge group referenced by the staff focus talents. Nothing is
-- inferred from input, elapsed attack duration, animation names or PE gain.
local function charge(id)
    return id and ((id >= 10835 and id <= 10839) or (id >= 10870 and id <= 10879))
end

local spells = {
    [10095] = true, [10505] = true, [10507] = true, [10509] = true, [10516] = true,
    [10518] = true, [10519] = true, [10520] = true, [10521] = true
}

local function advance(s, tick)
    local p = previous
    if not p or p.actor ~= s.actor or s.world_time < p.world_time or tick - p.tick > gap
        or p.cap ~= s.cap or p.limit ~= s.limit then
        segment = segment + 1
        s.edges = {damage = 0, impact = 0, parry = 0, branch = 0, dodge = 0, spell = 0, spell_id = 0,
                   heavy = 0, light = 0, released = false, pre_level = 0}
    else
        local e = p.edges
        s.edges = e
        if p.max == s.max and s.hp < p.hp then e.damage = tick end
        local a, b = p.enemy, s.enemy
        if a and b and a.name == b.name and a.max == b.max and b.hp < a.hp then
            e.impact = tick
        end
        if p.gp == false and s.gp == true then e.parry, e.branch = tick, s.branch end
        if p.dodge == false and s.dodge == true then e.dodge = tick end
        if p.skill ~= nil and s.skill ~= p.skill and spells[s.skill] then
            e.spell, e.spell_id = tick, s.skill
        end
        if p.light == false and s.light == true then e.light = tick end
        if p.heavy == false and s.heavy == true then
            e.heavy, e.pre_level = tick, p.level
            e.released = charge(p.skill) == true
        end
    end
    s.tick = tick
    previous = s
end

-- Compact JSON with only fixed keys, decimal integers and booleans.
local function encode(s, tick, reason)
    local parts = {
        '{"schema":2,"game":"wukong","session":"' .. session .. '"',
        '"sent":' .. os.time(), '"tick":' .. tick, '"seq":' .. seq, '"segment":' .. segment,
        '"active":' .. tostring(s ~= nil)
    }
    if s then
        parts[#parts + 1] = string.format(
            '"level":%d,"cap":%d,"focus_milli":%d,"limit_milli":%d,"charge_id":%d',
            s.level, s.cap, math.floor(s.focus * 1000 + 0.5), math.floor(s.limit * 1000 + 0.5),
            charge(s.skill) and s.heavy ~= true and s.skill or 0)
        for key, value in pairs(s.edges) do
            local v = type(value) == "boolean" and tostring(value) or string.format("%d", value)
            parts[#parts + 1] = '"' .. key .. '":' .. v
        end
    else
        parts[#parts + 1] = '"reason":' .. tostring(reason)
    end
    return table.concat(parts, ",") .. "}\n"
end

local function write(s, tick, reason)
    seq = seq + 1
    local data = encode(s, tick, reason)
    local file = io.open(output, "wb")
    if not file then return false end
    local written = file:write(data)
    local closed = file:close()
    return written ~= nil and closed == true
end

local function poll()
    if stopped then return end
    local tick = millis()
    if last_tick and tick - last_tick < interval then return end
    last_tick = tick
    local ok, s, reason = pcall(sample)
    if not ok then s, reason = nil, 5 end
    -- A timer can keep running when world simulation is suspended. A frozen
    -- world cannot refresh the file, even if the game has not set its pause flag.
    if s and s.world_time == world_time then return end
    world_time = s and s.world_time or nil
    if s then
        quiet = false
        advance(s, tick)
        optional(write, s, tick)
    else
        previous = nil
        if quiet ~= reason and optional(write, nil, tick, reason) then quiet = reason end
    end
end

if type(LoopInGameThreadWithDelay) == "function" then
    LoopInGameThreadWithDelay(interval, poll)
elseif type(LoopAsync) == "function" and type(ExecuteInGameThread) == "function" then
    -- Older UE4SS: never read UObjects from the timer thread. Allow only one
    -- outstanding request if the game thread is suspended in a menu.
    local queued = false
    LoopAsync(interval, function()
        if stopped then return true end
        if not queued then
            queued = true
            local ok = pcall(ExecuteInGameThread, function()
                queued = false
                poll()
            end)
            if not ok then queued = false end
        end
        return false
    end)
else
    return
end

-- OnUnload is optional on older builds. The reader also expires a stopped producer.
if ModRef then
    pcall(function()
        ModRef:OnUnload(function()
            stopped = true
            previous = nil
            optional(write, nil, millis(), 6)
        end)
    end)
end
