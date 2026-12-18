//! Оракул П3 / v2: полная космология Минина.
//! 15 сцен: S1–S5 legacy v1 (бит-в-бит с oracle_p2.py), S6–S15 v2.
//! v2-константы читаются из configs/tick.json (секция v2_thin).

use crate::rng::Rng;
use crate::tick::SCALE;
use crate::config::V2Config;

// --- v1 константы (legacy S1–S5, заморожены) ---
const FORGET: i64 = 20;
const GROWTH: i64 = 30;
const DRAIN: i64 = 2;
const ACTIVITY_BASE: i64 = 5;
const CRISIS_INJECT: i64 = 150_000;
const CIRC_INJECT: i64 = 100_000;

const N_AGENTS: usize = 100;
const N_TICKS: u64 = 100;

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
pub enum Event {
    Crisis,
    Circulation,
    Omen,
    Epoch,
    Drain { hunter: usize, target: usize },
}

pub struct SceneDef {
    pub thin: bool,
    pub events: Vec<(u64, Event)>,
}

pub fn scenes() -> Vec<(&'static str, SceneDef)> {
    vec![
        ("S1", SceneDef { thin: false, events: vec![] }),
        ("S2", SceneDef { thin: false, events: vec![(50, Event::Crisis)] }),
        ("S3", SceneDef { thin: false, events: vec![(40, Event::Circulation)] }),
        ("S4", SceneDef { thin: false, events: vec![(30, Event::Crisis), (60, Event::Circulation)] }),
        ("S5", SceneDef { thin: false, events: vec![(20, Event::Crisis), (80, Event::Crisis)] }),
        ("S6", SceneDef { thin: true, events: vec![] }),
        ("S7", SceneDef { thin: true, events: vec![(50, Event::Crisis)] }),
        ("S8", SceneDef { thin: true, events: vec![(40, Event::Circulation)] }),
        ("S9", SceneDef { thin: true, events: vec![(10, Event::Omen), (40, Event::Omen)] }),
        ("S10", SceneDef { thin: true, events: vec![(50, Event::Epoch)] }),
        ("S11", SceneDef { thin: true, events: vec![(30, Event::Drain { hunter: 17, target: 18 })] }),
        ("S12", SceneDef { thin: true, events: vec![
            (20, Event::Crisis), (35, Event::Omen), (50, Event::Epoch),
            (70, Event::Circulation), (85, Event::Drain { hunter: 33, target: 34 }),
        ]}),
        ("S13", SceneDef { thin: true, events: vec![
            (20, Event::Crisis), (80, Event::Crisis),
            (30, Event::Omen), (60, Event::Omen),
        ]}),
        ("S14", SceneDef { thin: true, events: (1..=9).map(|k| (k * 10, Event::Omen)).collect() }),
        ("S15", SceneDef { thin: true, events: (1..=6).map(|k| {
            let t = k * 15;
            (t, Event::Drain { hunter: t as usize, target: ((t + 1) % 100) as usize })
        }).collect() }),
    ]
}

struct AgentV2 {
    potential: i64, activity: i64, shadow: i64,
    km_type: u8, light_mask: u16, sound_mask: u16,
    assembly_light: i64, assembly_dark: i64,
    soul_tier: u8, path: u8, contract_debt: i64,
}

#[derive(Clone)]
pub struct AgentSnapshot {
    pub potential: i64, pub activity: i64, pub shadow: i64,
    pub km_type: u8, pub light_mask: u16, pub sound_mask: u16,
    pub assembly_light: i64, pub assembly_dark: i64,
    pub soul_tier: u8, pub path: u8, pub contract_debt: i64,
}

pub struct WorldSnapshot {
    pub tick: u64,
    pub pool: i64, pub debt: i64, pub memory: i64,
    pub epoch: i64, pub omen_residue: i64, pub thin_tension: i64,
    pub agents: Vec<AgentSnapshot>,
}

struct InnerState {
    pool: i64, debt: i64, memory: i64,
    epoch: i64, omen_residue: i64, thin_tension: i64,
    agents: Vec<AgentV2>,
}

fn init_inner(seed: u64, thin: bool, cfg: &V2Config) -> InnerState {
    let mut rng = Rng::new(seed);
    let mut agents: Vec<AgentV2> = Vec::with_capacity(N_AGENTS);
    for _ in 0..N_AGENTS {
        let s = rng.next_u64();
        let potential = 800_000 + (s % 200_000) as i64;
        if thin {
            let km = (s % 4) as u8;
            let (lm, sm) = km_mask(km, cfg);
            let (al, ad) = assembly_init(km, cfg);
            agents.push(AgentV2 {
                potential, activity: 0, shadow: 0,
                km_type: km, light_mask: lm, sound_mask: sm,
                assembly_light: al, assembly_dark: ad,
                soul_tier: 0, path: 0, contract_debt: 0,
            });
        } else {
            agents.push(AgentV2 {
                potential, activity: 0, shadow: 0,
                km_type: 0, light_mask: 0, sound_mask: 0,
                assembly_light: 0, assembly_dark: 0,
                soul_tier: 0, path: 0, contract_debt: 0,
            });
        }
    }
    InnerState {
        pool: 900_000, debt: 1_000_000, memory: 900_000,
        epoch: 0, omen_residue: 0, thin_tension: 0, agents,
    }
}

fn step_inner(st: &mut InnerState, thin: bool, ev: Option<Event>, cfg: &V2Config) {
    for a in st.agents.iter_mut() {
        a.potential = a.potential - a.potential * FORGET / SCALE + ACTIVITY_BASE;
        if thin {
            a.activity = (a.activity + ACTIVITY_BASE).min(cfg.activity_cap);
        } else {
            a.activity += ACTIVITY_BASE;
        }
        if thin {
            a.shadow += a.activity / cfg.shadow_div;
        } else {
            a.shadow = a.shadow + (GROWTH * FORGET) / SCALE / (N_AGENTS as i64);
        }
        if thin {
            let km = a.km_type;
            let dark_gain = ((a.shadow * cfg.assembly_dark_rate) / SCALE) * dark_mult(km, cfg) / 100;
            a.assembly_dark = (a.assembly_dark + dark_gain).min(SCALE);
            let light_gain = (a.potential / cfg.assembly_light_div) * light_mult(km, cfg) / 100;
            a.assembly_light = (a.assembly_light + light_gain).min(SCALE);
        }
    }

    let excess: i64 = GROWTH;
    st.pool = (st.pool - excess * DRAIN / SCALE * (N_AGENTS as i64)).max(100_000);
    st.memory = st.memory - st.memory * FORGET / SCALE + 1;

    if thin {
        st.omen_residue = (st.omen_residue - cfg.omen_residue_decay).max(0);
        let mut tt_sum: i64 = 0;
        for a in st.agents.iter() {
            let d = a.assembly_dark - a.assembly_light;
            if d > 0 { tt_sum += d; }
        }
        st.thin_tension = tt_sum / (N_AGENTS as i64);
    }

    if let Some(ev) = ev {
        match ev {
            Event::Crisis => {
                st.pool = 600_000;
                st.memory = (st.memory + CRISIS_INJECT).min(SCALE);
                let bump = CRISIS_INJECT / (N_AGENTS as i64);
                for a in st.agents.iter_mut() {
                    a.potential = (a.potential + bump).min(SCALE);
                    a.shadow = a.shadow / 2;
                }
            }
            Event::Circulation => {
                st.debt = st.debt / 2;
                st.memory = (st.memory + CIRC_INJECT).min(SCALE);
            }
            Event::Omen if thin => {
                st.omen_residue = (st.omen_residue + cfg.omen_residue_gain).min(SCALE);
                for a in st.agents.iter_mut() {
                    let sees = (a.light_mask & cfg.omen_mask_light) != 0
                        || (a.sound_mask & cfg.omen_mask_sound) != 0;
                    if !sees { continue; }
                    match a.km_type {
                        KM_R => {
                            st.memory = (st.memory + cfg.omen_bump).min(SCALE);
                            a.assembly_light = (a.assembly_light + cfg.omen_bump).min(SCALE);
                        }
                        KM_MG => {
                            a.assembly_dark = (a.assembly_dark + cfg.omen_bump).min(SCALE);
                            a.assembly_light = (a.assembly_light + cfg.omen_bump).min(SCALE);
                            a.shadow += cfg.omen_shadow_inc;
                        }
                        KM_U => {
                            a.assembly_light = (a.assembly_light + cfg.omen_bump / 2).min(SCALE);
                            a.assembly_dark = (a.assembly_dark + cfg.omen_bump / 2).min(SCALE);
                        }
                        _ => {}
                    }
                }
            }
            Event::Epoch if thin => { st.epoch += 1; }
            Event::Drain { hunter, target } if thin => {
                let loss = st.agents[target].potential.min(cfg.drain_loss);
                st.agents[target].potential -= loss;
                let gain = loss * cfg.drain_gain_rate / SCALE;
                st.agents[hunter].potential = (st.agents[hunter].potential + gain).min(SCALE);
                st.agents[target].contract_debt += cfg.contract_debt_inc;
                st.agents[target].shadow += cfg.drain_shadow_inc;
            }
            _ => {}
        }
    }

    if thin {
        for a in st.agents.iter_mut() {
            let m = a.assembly_light.max(a.assembly_dark);
            a.soul_tier = if m < cfg.soul_tier_low { 0 }
                else if m < cfg.soul_tier_high { 1 }
                else { 2 };
            a.path = if a.assembly_light > a.assembly_dark { 1 }
                else if a.assembly_dark > a.assembly_light { 2 }
                else { 0 };
        }
    }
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

fn digest_v1(tick: u64, pool: i64, debt: i64, memory: i64, agents: &[AgentV2]) -> String {
    let mut h: u64 = 0xcbf29ce484222325;
    h = digest_u64(tick, h);
    h = digest_i64(pool, h);
    h = digest_i64(debt, h);
    h = digest_i64(memory, h);
    for a in agents {
        h = digest_i64(a.potential, h);
        h = digest_i64(a.activity, h);
        h = digest_i64(a.shadow, h);
    }
    format!("{:016x}", h)
}

fn digest_v2(
    tick: u64, pool: i64, debt: i64, memory: i64,
    epoch: i64, omen_residue: i64, thin_tension: i64,
    agents: &[AgentV2],
) -> String {
    let mut h: u64 = 0xcbf29ce484222325;
    h = digest_u64(tick, h);
    h = digest_i64(pool, h);
    h = digest_i64(debt, h);
    h = digest_i64(memory, h);
    h = digest_i64(epoch, h);
    h = digest_i64(omen_residue, h);
    h = digest_i64(thin_tension, h);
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

fn digest_inner(st: &InnerState, thin: bool, tick: u64) -> String {
    if thin {
        digest_v2(tick, st.pool, st.debt, st.memory,
            st.epoch, st.omen_residue, st.thin_tension, &st.agents)
    } else {
        digest_v1(tick, st.pool, st.debt, st.memory, &st.agents)
    }
}

fn to_snapshot(st: &InnerState, tick: u64) -> WorldSnapshot {
    WorldSnapshot {
        tick,
        pool: st.pool, debt: st.debt, memory: st.memory,
        epoch: st.epoch, omen_residue: st.omen_residue, thin_tension: st.thin_tension,
        agents: st.agents.iter().map(|a| AgentSnapshot {
            potential: a.potential, activity: a.activity, shadow: a.shadow,
            km_type: a.km_type, light_mask: a.light_mask, sound_mask: a.sound_mask,
            assembly_light: a.assembly_light, assembly_dark: a.assembly_dark,
            soul_tier: a.soul_tier, path: a.path, contract_debt: a.contract_debt,
        }).collect(),
    }
}

pub fn run_scene_with_snapshot(
    seed: u64, thin: bool, events: &[(u64, Event)], cfg: &V2Config, n_ticks: u64,
) -> (Vec<String>, WorldSnapshot) {
    let mut st = init_inner(seed, thin, cfg);
    let mut digests: Vec<String> = Vec::with_capacity(n_ticks as usize);
    for t in 1..=n_ticks {
        let ev = events.iter().find(|&&(et, _)| et == t).map(|&(_, e)| e);
        step_inner(&mut st, thin, ev, cfg);
        digests.push(digest_inner(&st, thin, t));
    }
    let snap = to_snapshot(&st, n_ticks);
    (digests, snap)
}

pub fn run_scene(seed: u64, thin: bool, events: &[(u64, Event)], cfg: &V2Config) -> Vec<String> {
    run_scene_with_snapshot(seed, thin, events, cfg, N_TICKS).0
}