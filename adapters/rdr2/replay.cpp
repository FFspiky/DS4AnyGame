// Offline test driver. Each input row is one sampled Frame in declaration order.
// Output is the frame index, a space, then exactly the JSON sent by the plugin.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#define _CRT_SECURE_NO_WARNINGS
#include "udp.hpp"
#include <stdlib.h>

int main(int argc, char** argv) {
    const int test_port = argc == 2 ? atoi(argv[1]) : 0;
    if (argc > 2 || (argc == 2 && (test_port < 49152 || test_port > 65535))) return 2;

    rdr2::Telemetry logic;
    unsigned index = 0;
    for (;;) {
        rdr2::Frame f{};
        int weapon, aim, attack, cancel, shooting, recent, reloading;
        const int n = scanf("%llu %u %d %u %d %u %d %d %d %d %d %d %d %d %d",
            &f.now, &f.game_ms, &f.ped, &f.weapon_id, &weapon, &f.ammo_type, &f.ammo,
            &f.health, &f.max_health, &aim, &attack, &cancel, &shooting, &recent, &reloading);
        if (n == EOF) return 0;
        if (n != 15 || weapon < 0 || weapon > int(rdr2::Weapon::gun)) return 2;
        f.weapon = static_cast<rdr2::Weapon>(weapon);
        f.aim = aim;
        f.attack = attack;
        f.cancel = cancel;
        f.shooting = shooting;
        f.recent = recent;
        f.reloading = reloading;

        rdr2::Loopback udp;
        logic.step(f, [&](const rdr2::Event& e) {
            const rdr2::Packet packet(e);
            if (packet.size) printf("%u %.*s\n", index, packet.size, packet.data);
            if (test_port) udp.send(e, static_cast<unsigned short>(test_port));
        });
        ++index;
    }
}
