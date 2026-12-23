-- Stable CET entry point. Only the fixed local telemetry module is reloaded.
local current, revision, elapsed = nil, nil, 0
local function reload()
  local f=io.open('revision.txt','r')
  local version=f and f:read('*a') or '1'
  if f then f:close() end
  if version==revision and current then return end
  local ok,module=pcall(dofile,'telemetry.lua')
  if ok and type(module)=='table' and module.update then
    if current and current.shutdown then current.shutdown() end
    current=module; revision=version
    if current.init then current.init() end
    print('DS4AnyGame adapter revision '..version)
  else print('DS4AnyGame reload failed: '..tostring(module)) end
end
registerForEvent('onInit',reload)
registerForEvent('onUpdate',function(dt)
  elapsed=elapsed+dt
  if elapsed>.5 then elapsed=0; reload() end
  if current then current.update(dt) end
end)
registerForEvent('onShutdown',function() if current and current.shutdown then current.shutdown() end end)
