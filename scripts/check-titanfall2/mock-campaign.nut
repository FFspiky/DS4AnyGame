// Test doubles for stock Squirrel 3.2. Not a game mod. No game or device I/O.
// The test supplies "steps" and calls the campaign's own map callback.
::now <- 0
::playing <- true
::multi <- false
::level <- "sp_training"
::count <- 1
::valid <- true
::alive <- true
::cin <- 0
::context <- false
::disabled <- false
::hp <- 100
::hpMax <- 100
::titan <- false
::cloak <- false
::melee <- false
::wall <- false
::chassis <- 2
::shield <- 1500
::capacity <- 1500
::doomed <- false
::aim <- false
::reloading <- false
::gun <- 11
::owned <- true
::offhand <- false
::armed <- true
::soulValid <- true
::soulOwned <- true
::weapon <- "mp_weapon_rspn101"
::shots <- 0
::clip <- 35
::cost <- 1
::id <- 1
::denied <- false
::calls <- 0
::writes <- 0
function IsSingleplayer() { return ::playing }
function IsMultiplayer() { return ::multi }
function GetMapName() { return ::level }
function GetUnixTimestamp() { return 1751000000 + (::now / 1000).tointeger() }
function PlatformTime() { return 100.0 + ::now / 1000.0 }
function Time() { return 12.0 + ::now / 1000.0 }
function IsAlive(p) { return ::alive }
function IsValid(p) { return p != null && ::valid }

::soul <- {
    GetTitan = function() { return ::soulOwned ? ::pilot : null },
    GetShieldHealth = function() { return ::shield },
    GetShieldHealthMax = function() { return ::capacity },
    GetEncodedEHandle = function() { return ::chassis },
    IsDoomed = function() { return ::doomed }
}

::rifle <- {
    GetWeaponOwner = function() { return ::owned ? ::pilot : null },
    IsWeaponOffhand = function() { return ::offhand },
    GetWeaponClassName = function() { return ::weapon },
    GetEncodedEHandle = function() { return ::gun },
    IsWeaponInAds = function() { return ::aim },
    IsReloading = function() { return ::reloading },
    GetShotCount = function() { return ::shots },
    GetWeaponPrimaryClipCount = function() { return ::clip },
    GetAmmoPerShot = function() { return ::cost }
}

::pilot <- {
    IsPlayer = function() { return true },
    GetCinematicEventFlags = function() { return ::cin },
    ContextAction_IsActive = function() { return ::context },
    IsWeaponDisabled = function() { return ::disabled },
    GetHealth = function() { return ::hp },
    GetMaxHealth = function() { return ::hpMax },
    GetEncodedEHandle = function() { return ::id },
    IsTitan = function() { return ::titan },
    IsCloaked = function() { return ::cloak },
    PlayerMelee_IsAttackActive = function() { return ::melee },
    GetTitanSoul = function() { return ::soulValid ? ::soul : null },
    IsWallRunning = function() { return ::wall },
    GetActiveWeapon = function() { return ::armed ? ::rifle : null }
}
function GetPlayerArray() { return array(::count, ::pilot) }
function WaitFrame() {
    ++::calls
    if (::calls > ::steps.len()) {
        ::level = "ended"
        return
    }
    local frame = ::steps[::calls - 1]
    foreach (k, v in frame) {
        getroottable()[k] = v
    }
}
function NSSaveFile(path, data) {
    if (::denied) throw "unsupported"
    ++::writes
    print("OUT " + ::now + " " + path + " " + data + "\n")
}
