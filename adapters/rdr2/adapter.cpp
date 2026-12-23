#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include "udp.hpp"
#include <natives.h>

namespace {
using rdr2::Frame;
using rdr2::Weapon;

// The 1207 SDK names these getters by hash. See docs/rdr2.zh-CN.md.
Weapon classify(Hash id) {
    if (WEAPON::_0xC4DEC3CA8C365A5D(id)) return Weapon::bow;
    if (WEAPON::_0xC75386174ECE95D5(id)) return Weapon::shotgun;
    if (WEAPON::_0x6AD66548840472E5(id)) return Weapon::sniper;
    if (WEAPON::_0xDDB2578E95EF7138(id)) return Weapon::repeater;
    if (WEAPON::_0x0A82317B7EBFC420(id)) return Weapon::rifle;
    if (WEAPON::_0xC212F1D05A8232BB(id)) return Weapon::revolver;
    if (WEAPON::_0xDDC64F5E31EEDAB6(id)) return Weapon::pistol;
    return WEAPON::_0x705BE297EEBDB95D(id) ? Weapon::gun : Weapon::none;
}

Frame sample(const Frame& last) {
    if (NETWORK::NETWORK_IS_GAME_IN_PROGRESS() || NETWORK::NETWORK_IS_IN_SESSION() ||
        NETWORK::NETWORK_IS_SESSION_STARTED() || NETWORK::NETWORK_IS_SESSION_ACTIVE())
        return {};
    if (DLC2::GET_IS_LOADING_SCREEN_ACTIVE() || UI::IS_PAUSE_MENU_ACTIVE() ||
        CAM::IS_SCREEN_FADED_OUT() || CAM::_0x20389408F0E93B9A()) // anim scene camera
        return {};
    const Player player = PLAYER::PLAYER_ID();
    if (player != 0 || !PLAYER::IS_PLAYER_PLAYING(player) || !PLAYER::IS_PLAYER_CONTROL_ON(player))
        return {};
    const Ped ped = PLAYER::PLAYER_PED_ID();
    if (!ped || !ENTITY::DOES_ENTITY_EXIST(ped) || PED::IS_PED_DEAD_OR_DYING(ped, TRUE))
        return {};
    const Hash model = ENTITY::GET_ENTITY_MODEL(ped);
    if (model != 0x0D7114C9 && model != 0x00B69710) return {}; // player_zero, player_three

    Frame f{};
    f.now = GetTickCount64();
    f.game_ms = GAMEPLAY::GET_GAME_TIMER();
    f.ped = ped;
    f.health = ENTITY::GET_ENTITY_HEALTH(ped);
    if (f.health <= 0) return {};
    f.max_health = PED::GET_PED_MAX_HEALTH(ped);
    f.ammo = -1;
    Hash id = 0;
    if (!WEAPON::GET_CURRENT_PED_WEAPON(ped, &id, TRUE, 0, FALSE) || !id ||
        WEAPON::_0x2387D6E9C6B478AA(ped) || WEAPON::_0xBDD9C235D8D1052E(ped) ||
        PED::IS_PED_RAGDOLL(ped) || PED::IS_PED_IN_MELEE_COMBAT(ped))
        return f;

    f.weapon_id = id;
    f.weapon = last.weapon_id == id ? last.weapon : classify(id);
    if (f.weapon == Weapon::none) return f;
    f.aim = PLAYER::IS_PLAYER_FREE_AIMING(player) || PLAYER::IS_PLAYER_TARGETTING_ANYTHING(player) ||
            PED::IS_PED_AIMING_FROM_COVER(ped) || CAM::IS_FIRST_PERSON_AIM_CAM_ACTIVE();
    f.attack = CONTROLS::IS_CONTROL_PRESSED(0, 0x07CE1E61); // INPUT_ATTACK
    f.cancel = f.weapon == Weapon::bow &&
               CONTROLS::IS_CONTROL_PRESSED(0, int(0xE30CD707u)); // INPUT_RELOAD
    f.shooting = PED::IS_PED_SHOOTING(ped);
    f.recent = PED::_0xB7DBB2986B87E230(ped, 0.10f); // _HAS_PED_SHOT_RECENTLY
    f.reloading = PED::IS_PED_RELOADING(ped);
    f.ammo_type = WEAPON::GET_PED_AMMO_TYPE_FROM_WEAPON(ped, id);
    if (f.ammo_type) f.ammo = WEAPON::GET_PED_AMMO_BY_TYPE(ped, f.ammo_type);
    return f;
}

void run() {
    rdr2::Telemetry telemetry;
    Frame previous{};
    for (;;) {
        previous = sample(previous);
        {
            rdr2::Loopback udp;
            telemetry.step(previous, [&](const rdr2::Event& event) { udp.send(event); });
        }
        WAIT(previous.ped ? 0 : 100);
    }
}
} // namespace

extern "C" BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) scriptRegister(module, run);
    if (reason == DLL_PROCESS_DETACH) scriptUnregister(module);
    return TRUE;
}
