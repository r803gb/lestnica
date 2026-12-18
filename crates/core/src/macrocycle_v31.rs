//! Макроцикл v3.1: то же, что v3 (Сварожий круг, 16 Чертогов),
//! плюс NPC-классы: народ / элита / жрец / маг.
//!
//! Класс определяется детерминированно от индекса агента:
//!   idx % 10 → 0=элита, 1=жрец, 2=маг, иначе=народ (10/10/10/70).
//!
//! Модификаторы классов (все целые проценты, 100 = без изменений):
//!   элита: activity × elite_activity_mult/100
//!   жрец : light_gain × priest_light_mult/100
//!          +50% к memory при omen (priest_memory_bonus_pct)
//!          видит знамения (extra_mask)
//!   маг  : dark_gain × mage_dark_mult/100
//!          shadow_decay × mage_shadow_decay_mult/100
//!          +50% к omen_bump (mage_omen_bump_pct)
//!          видит знамения (extra_mask)
//!
//! Дайджест v3.1 = дайджест v3 + class (u8) в хвосте каждого агента.
//! Сцены M1–M4 — аналог L1–L4, но с классами.

use crate::rng::Rng;
use crate::tick::SCALE;
use crate::config::{V2Config, V3MacroConfig, NpcClassesConfig};
use crate::macrocycle::{MacroEvent, MacroSceneDef};

// --- константы (совпадают с v3) ---
const FORGET: i64 = 20;
const GROWTH: i64 = 30;
const DRAIN: i64 = 2;
const ACTIVITY_BASE: i64 = 5;
const CRISIS_INJECT: i64 = 150_000;
const N_AGENTS: usize = 100;

const KM_MT: u8 = 0;
const KM_R: u8 = 1;
const KM_MG: u8 = 2;
const KM_U: u8 = 3;

const CLASS_POP: u8 = 0;
const CLASS_ELITE: u8 = 1;
const CLASS_PRIEST: u8 = 2;
const CLASS_MAGE: u8 = 3;

fn class_of(idx: usize) -> u8 {
    match idx % 10 {
        0 => CLASS_ELITE,
        1 => CLASS_PRIEST,
        2 => CLASS_MAGE,
        _ => CLASS_POP,
    }
}

fn km_mask(km: u8, cfg: &V2Config) -> (u16, u16) {
    let i = km as usize;
    (cfg.km_light_mask[i], cfg.km_sound_mask[i])
}
fn assembly_init(km: u8, cfg: &V2Config) -> (i64, i64) {
    let i = km as usize;
    (cfg.assembly_init_light[i], cfg.assembly_init_dark[i])
}
fn dark_mult(km: u8, cfg: &V2Config) -> i64 { cfg.km_dark_mult[km as usize] }
fn light_mult(km: u8, cfg: &V2Config) -> i64 { cfg.km_light_mult[km as usize] }

pub struct MacroSceneDefV31 {
    pub no_hearts: bool,
    pub events: Vec<(u64, MacroEvent)>,
}

pub fn scenes_macro_v31() -> Vec<(&'static str, MacroSceneDefV31)> {
    let omen_ticks: Vec<(u64, MacroEvent)> = (5001..=9501).step_by(500)
        .map(|t| (t, MacroEvent::Omen)).collect();
    let mut full = omen_ticks.clone();
    full.push((5000, MacroEvent::Crisis));
    full.push((10000, MacroEvent::Epoch));
    vec![
        ("M1", MacroSceneDefV31 { no_hearts: false, events: full.clone() }),
        ("M2", MacroSceneDefV31 { no_hearts: false, events: vec![] }),
        ("M3", MacroSceneDefV31 { no_hearts: false, events: vec![(5000, MacroEvent::Crisis)] }),
        ("M4", MacroSceneDefV31 { no_hearts: false, events: omen_ticks.clone() }),
    ]
}

struct AgentV31 {
    potential: i64, activity: i64, shadow: i64,
    km_type: u8, class: u8,
    light_mask: u16, sound_mask: u16,
    assembly_light: i64, assembly_dark: i64,
    soul_tier: u8, path: u8, contract_debt: i64,
}

fn digest_u64(v: u64, h: u64) -> u64 {
    let mut hh = h;
    for &b in v.to_le_bytes().iter() {
        hh ^= b as u64;
        hh = hh.wrapping_mul(0x100000001b3);
    }
    hh
}
fn digest_i64(v: i64, h: u64) -> u64 { digest_u64(v as u64, h) }

fn digest_v31(
    tick: u64, pool: i64, debt: i64, memory: i64,
    epoch: i64, omen_residue: i64, tt_v3: i64,
    ch_global: i64, night: i64, agents: &[AgentV31],
) -> String {
    let mut h: u64 = 0xcbf29ce484222325;
    h = digest_u64(tick, h);
    h = digest_i64(pool, h);
    h = digest_i64(debt, h);
    h = digest_i64(memory, h);
    h = digest_i64(epoch, h);
    h = digest_i64(omen_residue, h);
    h = digest_i64(tt_v3, h);
    h = digest_i64(ch_global, h);
    h = digest_i64(night, h);
    for a in agents {
        h = digest_i64(a.potential, h);
        h = digest_i64(a.activity, h);
        h = digest_i64(a.shadow, h);
        h = digest_i64(a.km_type as i64, h);
        h = digest_i64(a.class as i64, h); // v3.1: добавлено
        h = digest_i64(a.light_mask as i64, h);
        h = digest_i64(a.sound_mask as i64, h);
        h = digest_i64(a.assembly_light, h);
        h = digest_i64(a.assembly_dark, h);
        h = digest_i64(a.soul_tier as i64, h);
        h = digest_i64(a.path as i64, h);
        h = digest_i64(a.contract_debt, h);
    }
    format!("{:016x}", h)
}

fn heart_of(tick: u64, cfg: &V3MacroConfig) -> (usize, bool) {
    let day = cfg.day_ticks;
    if tick <= day {
        let inner = tick.saturating_sub(1) % day;
        let ch = (inner / cfg.heart_ticks) as usize;
        (ch.min(15), false)
    } else {
        let inner = tick.saturating_sub(1 + day) % day;
        let ch = 8 + (inner / cfg.heart_ticks) as usize;
        (ch.min(15), true)
    }
}

pub fn run_scene_macro_v31(
    seed: u64, scene: &MacroSceneDefV31,
    cfg2: &V2Config, cfg3: &V3MacroConfig, cl: &NpcClassesConfig,
) -> Vec<String> {
    let mut rng = Rng::new(seed);
    let mut agents: Vec<AgentV31> = Vec::with_capacity(N_AGENTS);
    for idx in 0..N_AGENTS {
        let s = rng.next_u64();
        let potential = 800_000 + (s % 200_000) as i64;
        let km = (s % 4) as u8;
        let class = class_of(idx);
        let (mut lm, mut sm) = km_mask(km, cfg2);
        // Жрец и маг получают доп. бит тонкого плана — видят знамения
        // даже при КМ=МТ (у МТ базовая маска 0b0001, знамение бит 1 = 2).
        if class == CLASS_PRIEST || class == CLASS_MAGE {
            lm |= cl.priest_mage_extra_light_mask;
            sm |= cl.priest_mage_extra_sound_mask;
        }
        let (al, ad) = assembly_init(km, cfg2);
        agents.push(AgentV31 {
            potential, activity: 0, shadow: 0,
            km_type: km, class,
            light_mask: lm, sound_mask: sm,
            assembly_light: al, assembly_dark: ad,
            soul_tier: 0, path: 0, contract_debt: 0,
        });
    }

    let mut pool: i64 = 900_000;
    let debt: i64 = 1_000_000;
    let mut memory: i64 = 900_000;
    let mut epoch: i64 = 0;
    let mut omen_residue: i64 = 0;
    let mut digests: Vec<String> = Vec::with_capacity(cfg3.ticks_per_macrocycle as usize);

    for tick in 1..=cfg3.ticks_per_macrocycle {
        let (ch_idx, night) = heart_of(tick, cfg3);
        let (hl, hd, hs, hp, ha, hpr, hm, _ho) = if scene.no_hearts {
            (100i64, 100i64, 100i64, 100i64, 100i64, 10i64, 100i64, 100i64)
        } else {
            (cfg3.hearts_light[ch_idx], cfg3.hearts_dark[ch_idx], cfg3.hearts_shadow[ch_idx],
             cfg3.hearts_potential[ch_idx], cfg3.hearts_activity[ch_idx],
             cfg3.hearts_pool_regen[ch_idx], cfg3.hearts_memory[ch_idx],
             cfg3.hearts_omen[ch_idx])
        };

        // ---- Фаза 1: агенты ----
        for a in agents.iter_mut() {
            // activity_mult: элита × elite_activity_mult/100
            let act_mult = if a.class == CLASS_ELITE { cl.elite_activity_mult } else { 100 };
            a.potential = a.potential - a.potential * FORGET / SCALE + (ACTIVITY_BASE * hp) / 100;
            a.activity = (a.activity + (ACTIVITY_BASE * ha) / 100 * act_mult / 100).min(cfg2.activity_cap);

            // shadow: decay_mult у мага
            let sh_dec_mult = if a.class == CLASS_MAGE { cl.mage_shadow_decay_mult } else { 100 };
            let sh_inc = a.activity / cfg3.shadow_div;
            let sh_dec = (a.shadow / cfg3.shadow_decay_div) * sh_dec_mult / 100;
            let sh_delta = ((sh_inc - sh_dec) * hs) / 100;
            a.shadow = (a.shadow + sh_delta).max(0);

            // dark: у мага dark_mult
            let d_mult_class = if a.class == CLASS_MAGE { cl.mage_dark_mult } else { 100 };
            let d_base = ((a.shadow * cfg3.assembly_dark_rate) / SCALE)
                * dark_mult(a.km_type, cfg2) / 100;
            let d_gain = d_base * hd / 100 * d_mult_class / 100;
            let d_decay = a.assembly_dark / cfg3.assembly_decay_div;
            a.assembly_dark = (a.assembly_dark + d_gain - d_decay).max(0).min(SCALE);

            // light: у жреца light_mult
            let l_mult_class = if a.class == CLASS_PRIEST { cl.priest_light_mult } else { 100 };
            let l_base = (a.potential / cfg3.assembly_light_div)
                * light_mult(a.km_type, cfg2) / 100;
            let l_gain = l_base * hl / 100 * l_mult_class / 100;
            let l_decay = a.assembly_light / cfg3.assembly_decay_div;
            a.assembly_light = (a.assembly_light + l_gain - l_decay).max(0).min(SCALE);
        }

        // ---- Фаза 2: мировые агрегаты ----
        let excess: i64 = GROWTH;
        pool = (pool - excess * DRAIN / SCALE * (N_AGENTS as i64)).max(100_000);
        pool = (pool + cfg3.pool_regen + hpr).min(SCALE);
        memory = memory - memory * FORGET / SCALE + hm / 100;
        omen_residue = (omen_residue - cfg2.omen_residue_decay).max(0);

        // ---- Фаза 3: события ----
        for &(et, ref ev) in &scene.events {
            if et != tick { continue; }
            match ev {
                MacroEvent::Crisis => {
                    pool = 600_000;
                    memory = (memory + CRISIS_INJECT).min(SCALE);
                    let bump = CRISIS_INJECT / (N_AGENTS as i64);
                    for a in agents.iter_mut() {
                        a.potential = (a.potential + bump).min(SCALE);
                        a.shadow = a.shadow / 2;
                        a.assembly_dark = a.assembly_dark / cfg3.crisis_dark_div;
                    }
                }
                MacroEvent::Epoch => { epoch += 1; }
                MacroEvent::Omen => {
                    omen_residue = (omen_residue + cfg2.omen_residue_gain).min(SCALE);
                    for a in agents.iter_mut() {
                        let sees = (a.light_mask & cfg2.omen_mask_light) != 0
                            || (a.sound_mask & cfg2.omen_mask_sound) != 0;
                        if !sees { continue; }
                        match a.km_type {
                            KM_R => {
                                // Жрец получает +priest_memory_bonus_pct к memory-прибавке
                                let bonus = if a.class == CLASS_PRIEST { cl.priest_memory_bonus_pct } else { 0 };
                                let m_bump = cfg2.omen_bump + cfg2.omen_bump * bonus / 100;
                                memory = (memory + m_bump).min(SCALE);
                                a.assembly_light = (a.assembly_light + cfg2.omen_bump).min(SCALE);
                            }
                            KM_MG => {
                                // Маг получает +mage_omen_bump_pct к omen_bump (и к light, и к dark)
                                let bonus = if a.class == CLASS_MAGE { cl.mage_omen_bump_pct } else { 0 };
                                let b = cfg2.omen_bump + cfg2.omen_bump * bonus / 100;
                                a.assembly_dark = (a.assembly_dark + b).min(SCALE);
                                a.assembly_light = (a.assembly_light + b).min(SCALE);
                                a.shadow += cfg2.omen_shadow_inc;
                            }
                            KM_U => {
                                a.assembly_light = (a.assembly_light + cfg2.omen_bump / 2).min(SCALE);
                                a.assembly_dark = (a.assembly_dark + cfg2.omen_bump / 2).min(SCALE);
                            }
                            _ => {}
                        }
                    }
                }
            }
        }

        // ---- Фаза 4: производные ----
        for a in agents.iter_mut() {
            let m = a.assembly_light.max(a.assembly_dark);
            a.soul_tier = if m < cfg2.soul_tier_low { 0 }
                else if m < cfg2.soul_tier_high { 1 } else { 2 };
            a.path = if a.assembly_light > a.assembly_dark { 1 }
                else if a.assembly_dark > a.assembly_light { 2 } else { 0 };
        }

        let mut sum_ld: i64 = 0;
        for a in agents.iter() { sum_ld += a.assembly_light + a.assembly_dark; }
        let tt_v3 = sum_ld / (2 * N_AGENTS as i64);

        let d = digest_v31(tick, pool, debt, memory, epoch, omen_residue, tt_v3,
            ch_idx as i64, if night { 1 } else { 0 }, &agents);
        digests.push(d);
    }
    digests
}