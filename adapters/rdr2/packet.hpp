#pragma once

#include <stdio.h>
#include "telemetry.hpp"

namespace rdr2 {

inline const char* weapon_name(Weapon weapon) {
    switch (weapon) {
        case Weapon::bow: return "bow";
        case Weapon::pistol: return "pistol";
        case Weapon::revolver: return "revolver";
        case Weapon::repeater: return "repeater";
        case Weapon::rifle: return "rifle";
        case Weapon::sniper: return "sniper";
        case Weapon::shotgun: return "shotgun";
        case Weapon::gun: return "gun";
        default: return "";
    }
}

struct Packet {
    char data[224];
    int size;

    explicit Packet(const Event& e) {
        // kind and weapon are from closed sets of ASCII literals.
        size = snprintf(data, sizeof(data),
            "{\"game\":\"rdr2\",\"event\":\"%s\",\"weapon\":\"%s\",\"aim\":%d,"
            "\"draw\":%u.%03u,\"intensity\":%u.%03u,\"duration_ms\":%u,\"firing\":%s}",
            e.kind, weapon_name(e.weapon), int(e.aim), e.draw / 1000, e.draw % 1000,
            e.intensity / 1000, e.intensity % 1000, e.duration, e.firing ? "true" : "false");
        if (size < 0 || size >= int(sizeof(data))) size = 0;
    }
};

} // namespace rdr2
