//! Оракул П3 / v2: полная космология Минина.
//! 15 сцен: S1–S5 legacy v1 (бит-в-бит с oracle_p2.py), S6–S15 v2.
//! Один порядок фаз, целочисленная арифметика, FNV-1a-64.
//! Сверка с lab/oracle_p3.py → golden_p3.json через lab/verify_rust_p3.py.

use crate::rng::Rng;
use crate::tick::SCALE;

// --- v1 константы (legacy S1–S5) ---
const FORGET: i64 = 20;
const GROWTH: i64 = 30;
const DRAIN: i64 = 2;
const ACTIVITY_BASE: i64 = 5;
const CRISIS_INJECT: i64 = 150_000;
const CIRC_INJECT: i64 = 100_000;

// --- v2 константы (S6–S15) ---
const ACTIVITY_CAP: i64 = SCALE;
const SHADOW_DIV: i64 = 20;
const ASSEMBLY_DARK_RATE: i64 = 10_000_000;
const ASSEMBLY_LIGHT_DIV: i64 = 1000;
const OMEN_RESIDUE_GAIN: i64 = 50_000;
const OMEN_RESIDUE_DECAY: i64 = 500;
const OMEN_BUMP: i64 = 1_000;
const OMEN_SHADOW_INC: i64 = 500;
const DRAIN_LOSS: i64 = 200_000;
const DRAIN_GAIN_RATE: i64 = 700_000;
const CONTRACT_DEBT_INC: i64 = 50_000;
const DRAIN_SHADOW_INC: i64 = 5_000;
const SOUL_TIER_LOW: i64 = 700_000;
const SOUL_TIER_HIGH: i64 = 900_000;

const N_AGENTS: usize = 100;
const N_TICKS: u64 = 100;

const KM_MT: u8 = 0;
const KM_R: u8 = 1;
const KM_MG: u8 = 2;
const KM_U: u8 = 3;

const OMEN_MASK_LIGHT: u16 = 0b0000_0010;
const OMEN_MASK_SOUND: u16 = 0b0000_0010;

fn km_mask(km: u8) -> (u16, u16) {
    match km {
        KM_MT => (0b0000_0001, 0b0000_0001),
        KM_R  => (0b0000_0011, 0b0000_0001),
        KM_MG => (0b0000_1111, 0b0000_0111),
        KM_U  => (0b0000_1111, 0b0000_1111),
        _     => (0, 0),
    }
}

fn assembly_init(km: u8) -> (i64, i64) {
    let light = match km {
        KM_MT => 200_000,
        KM_R  => 500_000,
        KM_MG => 300_000,
        KM_U  => 400_000,
        _     => 0,
    };
    let dark = match km {
        KM_MT => 100_000,
        KM_R  => 200_000,
        KM_MG => 400_000,
        KM_U  => 300_000,
        _     => 0,
    };
    (light, dark)
}

fn dark_mult(km: u8) -> i64 {
    match km {
        KM_MT => 50,
        KM_R  => 80,
        KM_MG => 130,
        KM_U  => 100,
        _     => 100,
    }
}

fn light_mult(km: u8) -> i64 {
    match km {
        KM_MT => 100,
        KM_R  => 130,
        KM_MG => 100,
        KM_U  => 100,
        _     => 100,
    }
}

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
    potential: i64,
    activity: i64,
    shadow: i64,
    km_type: u8,
    light_mask: u16,
    sound_mask: u16,
    assembly_light: i64,
    assembly_dark: i64,
    soul_tier: u8,
    path: u8,
    contract_debt: i64,
}

fn digest_u64(v: u64, h: u64) -> u64 {
    let mut hh = h;
    let bytes = v.to_le_bytes();
    for &b in &bytes {
        hh ^= b as u64;
        hh = hh.wrapping_mul(0x100000001b3);
    }
    hh
}

fn digest_i64(v: i64, h: u64) -> u64 {
    digest_u64(v as u64, h)
}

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

pub fn run_scene(seed: u64, thin: bool, events: &[(u64, Event)]) -> Vec<String> {
    // init: 100 вызовов xorshift (одинаково для v1 и v2)
    let mut rng = Rng::new(seed);
    let mut agents: Vec<AgentV2> = Vec::with_capacity(N_AGENTS);
    for _ in 0..N_AGENTS {
        let s = rng.next_u64();
        let potential = 800_000 + (s % 200_000) as i64;
        if thin {
            let km = (s % 4) as u8;
            let (lm, sm) = km_mask(km);
            let (al, ad) = assembly_init(km);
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

    let mut pool: i64 = 900_000;
    let mut debt: i64 = 1_000_000;
    let mut memory: i64 = 900_000;
    let mut epoch: i64 = 0;
    let mut omen_residue: i64 = 0;
    let mut thin_tension: i64 = 0;
    let mut digests: Vec<String> = Vec::with_capacity(N_TICKS as usize);

    let find_event = |t: u64| -> Option<Event> {
        for &(et, ev) in events {
            if et == t {
                return Some(ev);
            }
        }
        None
    };

    for tick in 1..=N_TICKS {
        let ev = find_event(tick);

        // --- Фаза 1: агенты по индексам 0..N-1 ---
        for a in agents.iter_mut() {
            a.potential = a.potential - a.potential * FORGET / SCALE + ACTIVITY_BASE;
            if thin {
                a.activity = (a.activity + ACTIVITY_BASE).min(ACTIVITY_CAP);
            } else {
                a.activity += ACTIVITY_BASE;
            }
            if thin {
                a.shadow += a.activity / SHADOW_DIV;
            } else {
                a.shadow = a.shadow + (GROWTH * FORGET) / SCALE / (N_AGENTS as i64);
            }
            if thin {
                let km = a.km_type;
                let dark_gain = ((a.shadow * ASSEMBLY_DARK_RATE) / SCALE) * dark_mult(km) / 100;
                a.assembly_dark = (a.assembly_dark + dark_gain).min(SCALE);
                let light_gain = (a.potential / ASSEMBLY_LIGHT_DIV) * light_mult(km) / 100;
                a.assembly_light = (a.assembly_light + light_gain).min(SCALE);
            }
        }

        // --- Фаза 2: мировые агрегаты ---
        let excess: i64 = GROWTH;
        pool = (pool - excess * DRAIN / SCALE * (N_AGENTS as i64)).max(100_000);
        memory = memory - memory * FORGET / SCALE + 1;
        if thin {
            omen_residue = (omen_residue - OMEN_RESIDUE_DECAY).max(0);
            let mut tt_sum: i64 = 0;
            for a in agents.iter() {
                let d = a.assembly_dark - a.assembly_light;
                if d > 0 {
                    tt_sum += d;
                }
            }
            thin_tension = tt_sum / (N_AGENTS as i64);
        }

        // --- Фаза 3: события ---
        if let Some(ev) = ev {
            match ev {
                Event::Crisis => {
                    pool = 600_000;
                    memory = (memory + CRISIS_INJECT).min(SCALE);
                    let bump = CRISIS_INJECT / (N_AGENTS as i64);
                    for a in agents.iter_mut() {
                        a.potential = (a.potential + bump).min(SCALE);
                        a.shadow = a.shadow / 2;
                    }
                }
                Event::Circulation => {
                    debt = debt / 2;
                    memory = (memory + CIRC_INJECT).min(SCALE);
                }
                Event::Omen if thin => {
                    omen_residue = (omen_residue + OMEN_RESIDUE_GAIN).min(SCALE);
                    for a in agents.iter_mut() {
                        let sees = (a.light_mask & OMEN_MASK_LIGHT) != 0
                            || (a.sound_mask & OMEN_MASK_SOUND) != 0;
                        if !sees {
                            continue;
                        }
                        match a.km_type {
                            KM_R => {
                                memory = (memory + OMEN_BUMP).min(SCALE);
                                a.assembly_light = (a.assembly_light + OMEN_BUMP).min(SCALE);
                            }
                            KM_MG => {
                                a.assembly_dark = (a.assembly_dark + OMEN_BUMP).min(SCALE);
                                a.assembly_light = (a.assembly_light + OMEN_BUMP).min(SCALE);
                                a.shadow += OMEN_SHADOW_INC;
                            }
                            KM_U => {
                                a.assembly_light = (a.assembly_light + OMEN_BUMP / 2).min(SCALE);
                                a.assembly_dark = (a.assembly_dark + OMEN_BUMP / 2).min(SCALE);
                            }
                            _ => {}
                        }
                    }
                }
                Event::Epoch if thin => {
                    epoch += 1;
                }
                Event::Drain { hunter, target } if thin => {
                    let loss = agents[target].potential.min(DRAIN_LOSS);
                    agents[target].potential -= loss;
                    let gain = loss * DRAIN_GAIN_RATE / SCALE;
                    agents[hunter].potential = (agents[hunter].potential + gain).min(SCALE);
                    agents[target].contract_debt += CONTRACT_DEBT_INC;
                    agents[target].shadow += DRAIN_SHADOW_INC;
                }
                _ => {}
            }
        }

        // --- Фаза 4: производные поля (v2) ---
        if thin {
            for a in agents.iter_mut() {
                let m = a.assembly_light.max(a.assembly_dark);
                a.soul_tier = if m < SOUL_TIER_LOW {
                    0
                } else if m < SOUL_TIER_HIGH {
                    1
                } else {
                    2
                };
                a.path = if a.assembly_light > a.assembly_dark {
                    1
                } else if a.assembly_dark > a.assembly_light {
                    2
                } else {
                    0
                };
            }
        }

        // --- Фаза 5: дайджест ---
        let d = if thin {
            digest_v2(tick, pool, debt, memory, epoch, omen_residue, thin_tension, &agents)
        } else {
            digest_v1(tick, pool, debt, memory, &agents)
        };
        digests.push(d);
    }

    digests
}