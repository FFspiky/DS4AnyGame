#pragma once

#include <stdint.h>

namespace rdr2 {

enum class Weapon { none, bow, pistol, revolver, repeater, rifle, sniper, shotgun, gun };

// One observation, never a game object. The ped number is only compared across ticks.
struct Frame {
    uint64_t now;            // monotonic milliseconds, including pauses
    uint32_t game_ms;        // game clock for the estimated draw
    int ped;                 // zero means no controllable story player
    uint32_t weapon_id;
    Weapon weapon;
    uint32_t ammo_type;
    int ammo;                // -1 when unavailable
    int health, max_health;
    bool aim, attack, cancel;
    bool shooting, recent, reloading;
};

// All fractions are thousandths. No locale-sensitive floating point on the wire.
struct Event {
    const char* kind;
    Weapon weapon = Weapon::none;
    bool aim = false;
    unsigned draw = 0;
    unsigned intensity = 0;
    unsigned duration = 100;
    bool firing = false;
};

class Telemetry {
    enum class Bow { idle, drawing, pending, blocked };
    static constexpr unsigned full_draw_ms = 850;
    static constexpr unsigned confirm_ms = 160;

    Frame prev{};
    Bow bow = Bow::idle;
    uint32_t started = 0;
    uint64_t released = 0, sent = 0, next_shot = 0;
    unsigned draw = 0;
    bool firing = false;

    static unsigned recoil(Weapon weapon) {
        switch (weapon) {
            case Weapon::shotgun: return 950;
            case Weapon::sniper: return 900;
            case Weapon::rifle: return 790;
            case Weapon::repeater: return 650;
            case Weapon::revolver: return 590;
            default: return 500;
        }
    }

    bool has_draw() const { return bow == Bow::drawing || bow == Bow::pending; }

    unsigned tension(uint32_t clock) const {
        const uint32_t elapsed = clock - started;
        return elapsed >= full_draw_ms ? 1000 : elapsed * 1000 / full_draw_ms;
    }

    template<class Emit>
    void cancel_draw(Emit& emit) {
        if (has_draw()) {
#if RDR2_HAS_BOW_CANCEL
            emit(Event{"bow_cancel"});
#else
            emit(Event{"reset"});
#endif
        }
        bow = Bow::idle;
        draw = 0;
    }

    template<class Emit>
    void update_bow(const Frame& f, bool same, bool spent, bool fresh, Emit& emit) {
        const Bow before = bow;
        const bool changed_ammo = same && f.ammo_type != prev.ammo_type;
        const bool interrupted = f.cancel || changed_ammo;
        const bool expired = bow == Bow::pending && f.now - released > confirm_ms;
        if (bow == Bow::drawing) draw = tension(f.game_ms);
        // A falling input alone is never a shot. Discard late evidence after
        // cancellation, a new pull, ammo changes, or a different weapon.
        if (interrupted || expired || (bow == Bow::pending && f.attack)) {
            cancel_draw(emit);
            if (interrupted && f.attack) bow = Bow::blocked;
        }
        if (!f.attack && bow == Bow::blocked) bow = Bow::idle;

        // Nocking the next arrow may already count as reloading on the shot tick.
        const bool arrow = has_draw() && (fresh || (spent && f.aim && !f.attack && !f.reloading));
        if (arrow) {
            emit(Event{"bow_release", Weapon::bow, f.aim, draw, 300 + draw * 7 / 10, 115});
            bow = f.attack ? Bow::blocked : Bow::idle;
            draw = 0;
        } else if (!f.aim || interrupted || f.reloading || f.ammo == 0) {
            cancel_draw(emit);
            if (f.attack && (interrupted || before != Bow::idle || f.ammo == 0 || f.reloading))
                bow = Bow::blocked;
        } else if (f.attack && bow != Bow::blocked) {
            if (bow != Bow::drawing) {
                started = f.game_ms;
                draw = 0;
            }
            bow = Bow::drawing;
        } else if (!f.attack && bow == Bow::drawing) {
            // Relieve the trigger now; allow the game to report a shot a few ticks later.
            bow = Bow::pending;
            released = f.now;
        }

        const bool pulling = bow == Bow::drawing;
        if (!same || before != bow || f.aim != prev.aim || f.now - sent >= (pulling ? 25 : 250)) {
            if (pulling) emit(Event{"bow_draw", Weapon::bow, true, draw});
            else emit(Event{"state", Weapon::none, f.aim});
            sent = f.now;
        }
    }

public:
    template<class Emit>
    void step(const Frame& f, Emit emit) {
        if (prev.ped && (f.ped != prev.ped || f.now - prev.now >= 500 ||
                         f.game_ms - prev.game_ms >= 1000)) {
            emit(Event{"reset"});
            *this = Telemetry{};
        }
        if (!f.ped) return;

        const bool same = prev.ped && f.weapon_id == prev.weapon_id && f.weapon == prev.weapon;
        if (!same) {
            // A state packet alone does not clear a previous recoil/reload pulse.
            if (prev.weapon != Weapon::none && !has_draw())
                emit(Event{"reset"});
            cancel_draw(emit);
            if (f.weapon == Weapon::bow && f.attack && prev.attack) bow = Bow::blocked;
            firing = false;
            next_shot = 0;
        }
        const bool spent = same && f.ammo_type && f.ammo_type == prev.ammo_type &&
                           f.ammo >= 0 && prev.ammo > 0 && prev.ammo - f.ammo == 1;
        const bool fresh = same && ((f.shooting && !prev.shooting) || (f.recent && !prev.recent));

        // Send damage before the action so older receivers retain recoil priority.
        if (prev.ped && f.health > 0 && f.health < prev.health &&
            f.max_health > 0 && f.max_health == prev.max_health) {
            const uint64_t loss = uint64_t(prev.health - f.health) * 4000 / f.max_health;
            const unsigned intensity = loss > 1000 ? 1000 : (loss < 150 ? 150 : unsigned(loss));
            emit(Event{"damage", f.weapon, f.aim, 0, intensity, 130});
        }

        if (f.weapon == Weapon::bow) {
            update_bow(f, same, spent, fresh, emit);
        } else {
            const bool gun = f.weapon != Weapon::none;
            const bool shot = gun && f.now >= next_shot &&
                (fresh || (spent && !f.reloading && (f.attack || prev.attack || f.shooting)));
            const bool was_firing = firing;
            firing = gun && f.shooting && !f.reloading && (firing || fresh || spent);
            if (!same || f.aim != prev.aim || firing != was_firing || f.now - sent >= 250) {
                emit(Event{"state", f.weapon, f.aim, 0, 0, 100, firing});
                sent = f.now;
            }
            if (gun && same && f.reloading && !prev.reloading)
                emit(Event{"reload", f.weapon, f.aim, 0, 350, 150});
            if (shot) {
                emit(Event{"fire", f.weapon, f.aim, 0, recoil(f.weapon), 85});
                next_shot = f.now + 65; // coalesce shooting and ammo changes on adjacent ticks
            }
        }
        prev = f;
    }
};

} // namespace rdr2
