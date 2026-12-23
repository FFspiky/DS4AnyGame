-- DS4AnyGame rev5. Read-only CET 1.39.2 telemetry. No hooks or game mutations.
local M = {}
local SAMPLE, HEARTBEAT, GAP = .020, .150, .300  -- CET passes seconds
local session = tostring(os.time()) .. '-' .. tostring(math.floor(os.clock() * 1000))
local seq, shots, segment = 0, 0, 0
local elapsed, sinceWrite, clock = 0, 0, 0
local previous, published, failures
local weaponSlot, statsCast, writeFailed

-- A missing value is unknown. In particular, never report a failed ammo / HP read as zero.
local function probe(name, fn, ...)
  local ok, value = pcall(fn, ...)
  if ok then return value end
  failures[#failures + 1] = name
end

local function number(value)
  local n = tonumber(value)
  if n and n == n and math.abs(n) <= 1e8 then return n end
end

local function flag(value)
  if type(value) == 'boolean' then return value end
end

local function entityId(obj)
  local hash = obj:GetEntityID().hash
  if hash then return tostring(hash) end  -- keep the full 64-bit ID
end

local function getInt(bb, group, key) return number(bb:GetInt(group[key])) end
local function getUint(bb, group, key) return number(bb:GetUint(group[key])) end
local function getFloat(bb, group, key) return number(bb:GetFloat(group[key])) end
local function getBool(bb, group, key) return flag(bb:GetBool(group[key])) end

local function rangedState(psm, def)
  -- 2.51 has separate weapon keys. Older games use PlayerStateMachine.Weapon.
  -- Test the key first: calling GetInt(nil) can look like a valid Default (0).
  local ok, key = pcall(function() return def.RightWeapon end)
  if ok and key then return number(psm:GetInt(key)) end
  return getInt(psm, def, 'Weapon')
end

local function health(p)
  -- Resolve the full REDscript cast once. Legacy CET bindings accept the EntityID directly.
  if statsCast == nil then
    local ok, cast = pcall(function() return Game['Cast;EntityID;StatsObjectID'] end)
    statsCast = ok and cast or false
  end
  local id = p:GetEntityID()
  if statsCast then
    local ok, converted = pcall(statsCast, id)
    if ok and converted then id = converted end
  end
  return number(Game.GetStatPoolsSystem():GetStatPoolValue(id, gamedataStatPoolType.Health, false))
end

local function readPlayer(s, p, psm, def)
  s.health = probe('health', health, p)
  if not psm then return end
  s.upper_body = probe('upper_body', getInt, psm, def, 'UpperBody')
  s.weapon_state = probe('weapon_state', rangedState, psm, def)
  s.melee_state = probe('melee_state', getInt, psm, def, 'MeleeWeapon')
  s.vehicle_state = probe('vehicle_state', getInt, psm, def, 'Vehicle')
  local crosshair
  if not s.upper_body or s.upper_body == 7 or not s.weapon_state then
    crosshair = probe('crosshair', getInt, psm, def, 'Crosshair')
  end
  if s.upper_body or crosshair then s.aiming = s.upper_body == 6 or crosshair == 4 end
  if s.weapon_state or s.upper_body or crosshair then
    s.reloading = s.weapon_state == 2 or s.upper_body == 3 or crosshair == 5
  end
end

local function charge(w, wb, def, state)
  if state and state ~= 1 then return 0 end
  local raw
  if not state then
    if not wb then return end
    raw = probe('charge_bb', getFloat, wb, def, 'Charge')
    if not raw or raw <= 0 then return raw end
  end
  -- The active limit varies with the weapon and perks. The game helper returns 0..1.
  local value = number(probe('charge', function() return WeaponObject.GetWeaponChargeNormalized(w) end))
  if not value and wb then
    raw = raw or probe('charge_bb', getFloat, wb, def, 'Charge')
    local limit = number(probe('charge_limit', function() return w:GetMaxChargeTreshold() end))
    if raw and limit and limit > 0 then value = raw / limit end
  end
  if value then return math.max(0, math.min(1, value)) end
end

local function readWeapon(s, p, defs)
  weaponSlot = weaponSlot or TweakDBID.new('AttachmentSlots.WeaponRight')
  local w = Game.GetTransactionSystem():GetItemInSlot(p, weaponSlot)
  if not w then return end
  s.weapon_id = probe('weapon_id', entityId, w)
  if s.weapon_id and previous and previous.weapon_id == s.weapon_id and previous.weapon ~= '' then
    s.weapon = previous.weapon
  else
    s.weapon = probe('weapon_type', function()
      local record = TweakDBInterface.GetItemRecord(ItemID.GetTDBID(w:GetItemID()))
      return tostring(record:ItemType():Type())
    end) or ''
  end
  local wb = probe('weapon_bb', function() return w:GetSharedData() end)
  local def = defs.Weapon
  if wb then
    s.ammo = probe('ammo', getUint, wb, def, 'MagazineAmmoCount')
    s.capacity = probe('capacity', getUint, wb, def, 'MagazineAmmoCapacity')
  end
  s.charge = charge(w, wb, def, s.weapon_state)
end

local function readVehicle(s, p, psm, defs)
  local car = p:GetMountedVehicle()
  if not car then return end
  local v = {driver=false}
  s.vehicle = v
  v.id = probe('vehicle_id', entityId, car)
  local driver = flag(probe('driver', function() return car:IsPlayerDriver() end))
  if driver == nil and psm then
    driver = probe('driver_seat', getBool, psm, defs.PlayerStateMachine, 'MountedToVehicleInDriverSeat')
  end
  v.driver = driver == true
  v.engine_on = flag(probe('engine_on', function() return car:IsEngineTurnedOn() end))
  v.in_air = flag(probe('in_air', function() return car:IsInAir() end))
  v.skidding = flag(probe('skidding', function() return car:IsSkidding(.25) end))
  probe('velocity', function()
    local velocity = car:GetLinearVelocity()
    if velocity then v.vx, v.vy, v.vz = number(velocity.x), number(velocity.y), number(velocity.z) end
  end)
  v.right_z = number(probe('right_z', function() return car:GetWorldRight().z end))
  local bb = probe('vehicle_bb', function() return car:GetBlackboard() end)
  if not bb then return end
  local def = defs.Vehicle
  v.speed = probe('speed', getFloat, bb, def, 'SpeedValue')
  v.rpm = probe('rpm', getFloat, bb, def, 'RPMValue')
  v.max_rpm = probe('max_rpm', getFloat, bb, def, 'RPMMax')
  v.gear = probe('gear', getInt, bb, def, 'GearValue')
  v.slip = probe('slip', getFloat, bb, def, 'MeanSlipRatio')
  v.collision = probe('collision', getBool, bb, def, 'Collision')
  v.handbrake = probe('handbrake', getInt, bb, def, 'IsHandbraking')
  v.suspension = probe('suspension', getFloat, bb, def, 'SuspensionTransversalForce')
  -- Ignore sub-0.1 m/s jitter on a stationary vehicle, including the old idle recording.
  if v.speed and math.abs(v.speed) < .1 then
    v.speed = 0
    for _, k in ipairs({'vx', 'vy', 'vz', 'slip', 'suspension'}) do
      if v[k] and math.abs(v[k]) < .1 then v[k] = 0 end
    end
    if v.rpm then v.rpm = math.floor(v.rpm + .5) end
    if v.right_z then v.right_z = math.floor(v.right_z * 1000 + .5) / 1000 end
  end
end

local function snapshot()
  local p = Game.GetPlayer()
  if not p or probe('attached', function() return p:IsAttached() end) == false then
    return {active=false, status='loading'}
  end
  local defs = probe('definitions', function() return Game.GetAllBlackboardDefs() end) or {}
  local boards = probe('boards', function() return Game.GetBlackboardSystem() end)
  local menu = probe('menu', function()
    return boards:Get(defs.UI_System):GetBool(defs.UI_System.IsInMenu)
  end)
  if menu then return {active=false, status='menu'} end
  local paused = probe('pause', function() return Game.GetTimeSystem():IsPausedState() end)
  if paused then return {active=false, status='paused'} end
  if menu == nil and paused == nil then return {active=false, error='menu state unavailable'} end
  if probe('photo', function() return Game.GetPhotoModeSystem():IsPhotoModeActive() end) then
    return {active=false, status='photo'}
  end
  local def = defs.PlayerStateMachine
  local psm = probe('psm', function() return boards:GetLocalInstanced(p:GetEntityID(), def) end)
  if not psm then psm = probe('player_psm', function() return p:GetPlayerStateMachineBlackboard() end) end
  if psm and probe('death_menu', getBool, psm, def, 'DisplayDeathMenu') then
    return {active=false, status='menu'}
  end
  local s = {active=true, weapon='', player_id=probe('player_id', entityId, p)}
  probe('player', readPlayer, s, p, psm, def)
  probe('vehicle', readVehicle, s, p, psm, defs)
  probe('weapon', readWeapon, s, p, defs)
  return s
end

local function shotCount(s, old)
  local state = s.weapon_state
  if not s.weapon_id or s.weapon_id ~= old.weapon_id or s.weapon ~= old.weapon
    or s.reloading or old.reloading or state == 3 or state == 6 or state == 7 then return 0 end
  if s.ammo and old.ammo then
    return math.max(0, math.min(20, old.ammo - s.ammo))
  end
  -- An edge only when the magazine channel is unavailable. Shoot can stay set for many frames.
  if not s.ammo and not old.ammo and state == 8
    and (old.weapon_state == 5 or old.weapon_state == 1 or old.weapon_state == 0) then return 1 end
  return 0
end

local function same(a, b)
  if a == b then return true end
  if type(a) ~= 'table' or type(b) ~= 'table' then return false end
  for k, v in pairs(a) do if not same(v, b[k]) then return false end end
  for k in pairs(b) do if a[k] == nil then return false end end
  return true
end

local function writeFrame(s)
  local frame = {schema=1, revision=5, session=session, seq=seq+1, sample_ms=math.floor(clock*1000+.5)}
  for k, value in pairs(s) do frame[k] = value end
  -- CET refuses os.rename over an existing file. Encode before truncating, close every write
  -- so Windows readers see fresh mtimes and never hold the stream open during a reload.
  local bytes = json.encode(frame)
  local f = io.open('telemetry.json', 'wb')
  if not f then return false end
  local ok, written = pcall(function() return f:write(bytes) end)
  local closed = f:close()
  return ok and written and closed
end

local function emit(s)
  s.shots, s.segment = shots, segment
  if sinceWrite < HEARTBEAT and same(s, published) then return end
  local ok, success = pcall(writeFrame, s)
  if ok and success then
    seq, sinceWrite, published, writeFailed = seq+1, 0, s, false
  else
    -- Retry next sample even if the state returns to its last published value.
    if not writeFailed then print('DS4AnyGame snapshot write failed') end
    published, previous, writeFailed = nil, nil, true
  end
end

function M.init()
  emit({active=false, status='initialized'})
  if not writeFailed then print('DS4AnyGame telemetry ready') end
end

function M.update(dt)
  dt = number(dt)
  if not dt or dt <= 0 then return end
  elapsed, sinceWrite, clock = elapsed + dt, sinceWrite + dt, clock + dt
  if elapsed + 1e-8 < SAMPLE then return end  -- float32 20 ms arrives just below .020
  if elapsed >= GAP then previous = nil end
  elapsed, failures = 0, {}
  local ok, s = pcall(snapshot)
  if not ok then s = {active=false, error=tostring(s):sub(1,240)} end
  if #failures > 0 then s.degraded = table.concat(failures, ',') end
  if s.active then
    local v, old = s.vehicle, previous and previous.vehicle
    if not previous or not previous.active or previous.player_id ~= s.player_id
      or (v and v.id) ~= (old and old.id) or (v and v.driver) ~= (old and old.driver) then
      segment = segment + 1  -- the reader may miss an intervening inactive frame
    elseif not (v and v.driver) then
      shots = shots + shotCount(s, previous)
    end
  end
  previous = s
  emit(s)
end

function M.shutdown()
  emit({active=false, status='shutdown'})
end

return M
