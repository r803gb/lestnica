//! Макроцикл v3 (Сварожий круг): 10000 тиков, 16 Чертогов по 625,
//! день/ночь 5000/5000. Кризис 5000, epoch 10000, знамения 5001..9501.
//! Сцены L1–L6. Сверка с lab/oracle_p4.py.

use crate::rng::Rng;
use crate::tick::SCALE;
use crate::config::{V2Config, V3MacroConfig};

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

#[derive(Clone, Copy)]
pub enum MacroEvent {
    Crisis,
    Epoch,
    Omen,
}

pub struct MacroSceneDef {
    pub no_hearts: bool,
    pub events: Vec<(u64, MacroEvent)>,
}

pub fn scenes_macro() -> Vec<(&'static str, MacroSceneDef)> {
    let omen_ticks: Vec<(u64, MacroEvent)> = (5001..=9501).step_by(500)
        .map(|t| (t, MacroEvent::Omen)).collect();
    let mut full = omen_ticks.clone();
    full.push((5000, MacroEvent::Crisis));
    full.push((10000, MacroEvent::Epoch));
    vec![
        ("L1", MacroSceneDef { no_hearts: false, events: full.clone() }),
        ("L2", MacroSceneDef { no_hearts: false, events: vec![] }),
        ("L3", MacroSceneDef { no_hearts: false, events: vec![(5000, MacroEvent::Crisis)] }),
        ("L4", MacroSceneDef { no_hearts: false, events: vec![(10000, MacroEvent::Epoch)] }),
        ("L5", MacroSceneDef { no_hearts: false, events: omen_ticks.clone() }),
        ("L6", MacroSceneDef { no_hearts: true, events: full }),
    ]
}

struct AgentV3 {
    potential: i64, activity: i64, shadow: i64,
    km_type: u8, light_mask: u16, sound_mask: u16,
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

fn digest_v3(
    tick: u64, pool: i64, debt: i64, memory: i64,
    epoch: i64, omen_residue: i64, tt_v3: i64,
    ch_global: i64, night: i64, agents: &[AgentV3],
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

pub fn run_scene_macro(
    seed: u64, scene: &MacroSceneDef, cfg2: &V2Config, cfg3: &V3MacroConfig,
) -> Vec<String> {
    let mut rng = Rng::new(seed);
    let mut agents: Vec<AgentV3> = Vec::with_capacity(N_AGENTS);
    for _ in 0..N_AGENTS {
        let s = rng.next_u64();
        let potential = 800_000 + (s % 200_000) as i64;
        let km = (s % 4) as u8;
        let (lm, sm) = km_mask(km, cfg2);
        let (al, ad) = assembly_init(km, cfg2);
        agents.push(AgentV3 {
            potential, activity: 0, shadow: 0,
            km_type: km, light_mask: lm, sound_mask: sm,
            assembly_light: al, assembly_dark: ad,
            soul_tier: 0, path: 0, contract_debt: 0,
        });
    }
    let mut pool: i64 = 900_000;
    let mut debt: i64 = 1_000_000;
    let mut memory: i64 = 900_000;
    let mut epoch: i64 = 0;
    let mut omen_residue: i64 = 0;
    let mut digests: Vec<String> = Vec::with_capacity(cfg3.ticks_per_macrocycle as usize);

    for tick in 1..=cfg3.ticks_per_macrocycle {
        let (ch_idx, night) = heart_of(tick, cfg3);
        let (lm, dm, sm, pm, am, preg, mm, _om) = if scene.no_hearts {
            (100i64, 100i64, 100i64, 100i64, 100i64, 10i64, 100i64, 100i64)
        } else {
            (cfg3.hearts_light[ch_idx], cfg3.hearts_dark[ch_idx], cfg3.hearts_shadow[ch_idx],
             cfg3.hearts_potential[ch_idx], cfg3.hearts_activity[ch_idx],
             cfg3.hearts_pool_regen[ch_idx], cfg3.hearts_memory[ch_idx],
             cfg3.hearts_omen[ch_idx])
        };

        // Фаза 1: агенты
        for a in agents.iter_mut() {
            a.potential = a.potential - a.potential * FORGET / SCALE + (ACTIVITY_BASE * pm) / 100;
            a.activity = (a.activity + (ACTIVITY_BASE * am) / 100).min(cfg2.activity_cap);
            let shadow_inc = a.activity / cfg3.shadow_div;
            let shadow_decay = a.shadow / cfg3.shadow_decay_div;
            let shadow_delta = ((shadow_inc - shadow_decay) * sm) / 100;
            a.shadow = (a.shadow + shadow_delta).max(0);

            let km = a.km_type;
            let dark_base = ((a.shadow * cfg3.assembly_dark_rate) / SCALE) * dark_mult(km, cfg2) / 100;
            let dark_gain = dark_base * dm / 100;
            let dark_decay = a.assembly_dark / cfg3.assembly_decay_div;
            a.assembly_dark = (a.assembly_dark + dark_gain - dark_decay).max(0).min(SCALE);

            let light_base = (a.potential / cfg3.assembly_light_div) * light_mult(km, cfg2) / 100;
            let light_gain = light_base * lm / 100;
            let light_decay = a.assembly_light / cfg3.assembly_decay_div;
            a.assembly_light = (a.assembly_light + light_gain - light_decay).max(0).min(SCALE);
        }

        // Фаза 2: мировые агрегаты
        let excess: i64 = GROWTH;
        pool = (pool - excess * DRAIN / SCALE * (N_AGENTS as i64)).max(100_000);
        pool = (pool + cfg3.pool_regen + preg).min(SCALE);
        memory = memory - memory * FORGET / SCALE + mm / 100;
        omen_residue = (omen_residue - cfg2.omen_residue_decay).max(0);

        // Фаза 3: события (по индексу сцены, порядок — как в списке)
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
                                memory = (memory + cfg2.omen_bump).min(SCALE);
                                a.assembly_light = (a.assembly_light + cfg2.omen_bump).min(SCALE);
                            }
                            KM_MG => {
                                a.assembly_dark = (a.assembly_dark + cfg2.omen_bump).min(SCALE);
                                a.assembly_light = (a.assembly_light + cfg2.omen_bump).min(SCALE);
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

        // Фаза 4: производные
        for a in agents.iter_mut() {
            let m = a.assembly_light.max(a.assembly_dark);
            a.soul_tier = if m < cfg2.soul_tier_low { 0 }
                else if m < cfg2.soul_tier_high { 1 } else { 2 };
            a.path = if a.assembly_light > a.assembly_dark { 1 }
                else if a.assembly_dark > a.assembly_light { 2 } else { 0 };
        }

        // tt_v3 = avg((light+dark)/2)
        let mut sum_ld: i64 = 0;
        for a in agents.iter() {
            sum_ld += a.assembly_light + a.assembly_dark;
        }
        let tt_v3 = sum_ld / (2 * N_AGENTS as i64);

        // Фаза 5: дайджест
        let d = digest_v3(tick, pool, debt, memory, epoch, omen_residue, tt_v3,
            ch_idx as i64, if night { 1 } else { 0 }, &agents);
        digests.push(d);
    }
    digests
}