//! Read only public SDK values, from the game's own frame-end callback.
//! No game pointer, network ID, character name or raw handle crosses the channel.
use crate::channel::{Frame, WORDS};
use eldenring::cs::*;
use fromsoftware_shared::FromStatic;

pub fn inactive(reason: u32) -> Frame {
    let mut f = [0; WORDS];
    f[3] = reason;
    f
}

fn ms(value: f32) -> u32 {
    if value.is_finite() && (0.0..=3600.).contains(&value) {
        (value * 1000.0).round() as u32
    } else {
        0
    }
}

fn offline(
    start_offline: bool,
    online: bool,
    lobby: LobbyState,
    protocol: ProtocolState,
    remote: bool,
) -> bool {
    start_offline
        && !online
        && lobby == LobbyState::None
        && protocol == ProtocolState::None
        && !remote
}

fn next(value: u32) -> u32 {
    value.wrapping_add(1).max(1)
}

#[derive(Default)]
struct Identity {
    id: Option<FieldInsHandle>,
    generation: u32,
}

impl Identity {
    fn update(&mut self, value: Option<FieldInsHandle>) -> u32 {
        let value = value.filter(|v| !v.is_empty());
        if value != self.id {
            self.id = value;
            self.generation = next(self.generation);
        }
        if value.is_some() { self.generation } else { 0 }
    }
}

// A missed frame or an already flying arrow must not count as a new shot.
// Track consecutive snapshots, not a growing set. Skip overcrowded frames.
#[derive(Default)]
struct Projectiles {
    previous: Vec<FieldInsHandle>,
    current: Vec<FieldInsHandle>,
    ready: bool,
    serial: u32,
}
impl Projectiles {
    fn reset(&mut self) {
        self.ready = false;
        self.previous.clear();
    }

    fn sample(
        &mut self,
        me: FieldInsHandle,
        repo: &SoloParamRepository,
        manager: &CSBulletManager,
    ) {
        self.current.clear();
        let mut launched = false;
        for (i, b) in manager.bullets().take(257).enumerate() {
            if i >= 256 {
                self.reset();
                return;
            }
            let handle = b.field_ins_handle;
            if handle.is_empty() || b.targeting_owner.owner_chr_handle != me {
                continue;
            }
            self.current.push(handle);
            if !self.ready
                || launched
                || self.previous.contains(&handle)
                || !(0.0..=0.100).contains(&b.time_alive)
            {
                continue;
            }
            let Ok(id) = u32::try_from(b.fly_state.base.param.param_id) else {
                continue;
            };
            let Some(row) = repo.get::<Bullet>(id) else {
                continue;
            };
            let Ok(attack) = u32::try_from(row.atk_id_bullet()) else {
                continue;
            };
            launched = repo
                .get::<AtkParam_Pc>(attack)
                .is_some_and(|r| r.is_arrow_atk());
        }
        if launched {
            self.serial = next(self.serial);
        }
        std::mem::swap(&mut self.previous, &mut self.current);
        self.ready = true;
    }
}

fn weapon_type(repo: Option<&SoloParamRepository>, id: u32) -> u32 {
    if id == 0 {
        return 0;
    }
    // Reinforcement is encoded in the low two decimal digits of a weapon ID.
    repo.and_then(|r| r.get::<EquipParamWeapon>(id / 100 * 100))
        .map_or(0, |weapon| u32::from(weapon.wep_type()))
}

#[derive(Default)]
pub struct Observer {
    player: Identity,
    source: Identity,
    target: Identity,
    projectiles: Projectiles,
}

impl Observer {
    fn reset_combat(&mut self) {
        self.source.update(None);
        self.target.update(None);
        self.projectiles.reset();
    }

    fn stop(&mut self, reason: u32) -> Frame {
        self.player.update(None);
        self.reset_combat();
        inactive(reason)
    }

    /// Called only during FrameEnd. Do not cache any borrowed SDK object between frames.
    pub fn frame(&mut self) -> Frame {
        // SAFETY: the host version was checked before registration. Access to these
        // singletons is restricted to the game's frame-end callback. Missing session
        // information fails closed, before even attempting a player lookup.
        let (Ok(game), Ok(data), Ok(session)) = (unsafe {
            (
                GameMan::instance(),
                GameDataMan::instance(),
                CSSessionManager::instance(),
            )
        }) else {
            return self.stop(2);
        };
        if !offline(
            data.game_settings.start_offline,
            game.is_in_online_mode,
            session.lobby_state,
            session.protocol_state,
            session.players.iter().any(|p| !p.is_local_player),
        ) {
            return self.stop(2);
        }

        // PopupMenu is explicit. ShowAll can also mean an always-on HUD, so
        // never treat that display preference as a confirmed menu transition.
        let frontend = unsafe { CSFeManImp::instance() }.ok();
        if frontend.is_some_and(|fe| fe.hud_state == CSFeManHudState::PopupMenu) {
            return self.stop(5);
        }
        let Ok(world) = (unsafe { WorldChrMan::instance() }) else {
            return self.stop(3);
        };
        let Some(player) = world.main_player.as_ref() else {
            return self.stop(3);
        };
        let chr = &player.chr_ins;
        let me = chr.field_ins_handle;
        let modules = &chr.modules;
        let d = &modules.data;
        let time = &modules.time_act;
        let asm = &player.chr_asm;
        let equip = &asm.equipment;
        if me.is_empty()
            || d.max_hp <= 0
            || time.read_idx >= 10
            || time.write_idx >= 10
            || equip.selected_slots.left_weapon_slot > 2
            || equip.selected_slots.right_weapon_slot > 2
        {
            return self.stop(3);
        }
        if self.player.id != Some(me) {
            self.reset_combat();
        }
        let mut f = inactive(1);
        f[4] = self.player.update(Some(me));
        for (dst, value) in
            f[5..11]
                .iter_mut()
                .zip([d.hp, d.max_hp, d.fp, d.max_fp, d.stamina, d.max_stamina])
        {
            *dst = value.max(0) as u32;
        }
        let repo = unsafe { SoloParamRepository::instance() }.ok();
        f[11] = asm.equipment_param_ids[equip.active_left_weapon_slot() as usize].max(0) as u32;
        f[12] = asm.equipment_param_ids[equip.active_right_weapon_slot() as usize].max(0) as u32;
        f[13] = weapon_type(repo, f[11]);
        f[14] = weapon_type(repo, f[12]);
        f[15] = equip.arm_style as u32;
        let action = &modules.action_flag;
        f[16] = u32::from(action.action_modifiers_flags.guard_type_set())
            | ((player.guard_reference_hand as u32) << 1);
        f[17] = action.received_damage_type;
        f[18] = self.source.update(Some(chr.last_hit_by));
        f[58] = player.attack_reference_hand as u32;
        f[59] = u32::from(action.damage_level);
        f[61] = action.guard_level;
        let lock = player.locked_on_enemy;
        let target = if !chr.is_locked_on || lock.is_empty() || lock == me {
            None
        } else {
            world
                .chr_ins_by_handle(&lock)
                .filter(|c| c.field_ins_handle == lock && c.modules.data.max_hp > 0)
        };
        f[19] = self.target.update(target.map(|c| c.field_ins_handle));
        if let Some(t) = target {
            f[20] = t.modules.data.hp.max(0) as u32;
            f[21] = t.modules.data.max_hp as u32;
            f[22] = if t.last_hit_by.is_empty() {
                0
            } else if t.last_hit_by == me {
                1
            } else {
                2
            };
            f[23] = t.modules.action_flag.received_damage_type;
            let ta = &t.modules.time_act;
            if let Some(anim) = ta.anim_queue.get(ta.read_idx as usize) {
                f[24] = anim.anim_id.max(0) as u32;
            }
            f[60] = u32::from(t.modules.action_flag.damage_level);
            // Corroboration only. Neither a damage number nor its timing
            // identifies the attacker. Repeated hits may reuse one attack ID.
            if let Some(fe) = frontend {
                f[62] = fe
                    .enemy_chr_tag_displays
                    .iter()
                    .find(|tag| {
                        tag.field_ins_handle == lock
                            && (0.0..=0.12).contains(&tag.last_damage_time_delta)
                    })
                    .map(|tag| tag.damage_taken)
                    .or_else(|| {
                        fe.boss_health_displays
                            .iter()
                            .find(|tag| tag.field_ins_handle == lock)
                            .map(|tag| tag.damage_taken)
                    })
                    .unwrap_or(0)
                    .max(0) as u32;
            }
        }

        if let (Some(params), Ok(manager)) = (repo, unsafe { CSBulletManager::instance() }) {
            self.projectiles.sample(me, params, manager);
        } else {
            self.projectiles.reset();
        }
        f[25] = self.projectiles.serial;
        f[26] = time.read_idx;
        f[27] = time.write_idx;
        for (slot, anim) in f[28..58].chunks_exact_mut(3).zip(time.anim_queue.iter()) {
            slot.copy_from_slice(&[
                anim.anim_id.max(0) as u32,
                ms(anim.play_time),
                ms(anim.anim_length),
            ]);
        }
        f
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn never_publish_online_or_ambiguous_state() {
        let no = LobbyState::None;
        let idle = ProtocolState::None;
        assert!(offline(true, false, no, idle, false));
        assert!(!offline(false, false, no, idle, false));
        assert!(!offline(true, true, no, idle, false));
        assert!(!offline(
            true,
            false,
            LobbyState::TryToJoinSession,
            idle,
            false
        ));
        assert!(!offline(true, false, no, ProtocolState::Ingame, false));
        assert!(!offline(true, false, no, idle, true));
        for reason in [2, 3, 4, 5] {
            let f = Observer::default().stop(reason);
            assert_eq!(f[3], reason);
            assert_eq!(f[4..], [0; WORDS - 4]);
        }
    }
    #[test]
    fn finite_seconds_only() {
        assert_eq!(ms(0.123), 123);
        for t in [-1.0, f32::INFINITY, f32::NAN, 3601.0] {
            assert_eq!(ms(t), 0);
        }
        assert_eq!(next(u32::MAX), 1);
    }
}
