//! Устойчивый парсер configs/tick.json: v2_thin + v3_macrocycle + npc_classes.
//! Целочисленная арифметика: float в конфиге не читаем (только целые и массивы).
use std::collections::BTreeMap;
use std::path::Path;
use crate::tick::SCALE;

#[derive(Clone)]
pub struct V2Config {
    pub activity_cap: i64, pub shadow_div: i64,
    pub assembly_dark_rate: i64, pub assembly_light_div: i64,
    pub omen_residue_gain: i64, pub omen_residue_decay: i64,
    pub omen_bump: i64, pub omen_shadow_inc: i64,
    pub drain_loss: i64, pub drain_gain_rate: i64,
    pub contract_debt_inc: i64, pub drain_shadow_inc: i64,
    pub soul_tier_low: i64, pub soul_tier_high: i64,
    pub km_dark_mult: [i64; 4], pub km_light_mult: [i64; 4],
    pub assembly_init_light: [i64; 4], pub assembly_init_dark: [i64; 4],
    pub km_light_mask: [u16; 4], pub km_sound_mask: [u16; 4],
    pub omen_mask_light: u16, pub omen_mask_sound: u16,
}
impl Default for V2Config {
    fn default() -> Self {
        V2Config {
            activity_cap: SCALE, shadow_div: 20,
            assembly_dark_rate: 10_000_000, assembly_light_div: 1000,
            omen_residue_gain: 50_000, omen_residue_decay: 500,
            omen_bump: 1_000, omen_shadow_inc: 500,
            drain_loss: 200_000, drain_gain_rate: 700_000,
            contract_debt_inc: 50_000, drain_shadow_inc: 5_000,
            soul_tier_low: 700_000, soul_tier_high: 900_000,
            km_dark_mult: [50, 80, 130, 100], km_light_mult: [100, 130, 100, 100],
            assembly_init_light: [200_000, 500_000, 300_000, 400_000],
            assembly_init_dark: [100_000, 200_000, 400_000, 300_000],
            km_light_mask: [1, 3, 15, 15], km_sound_mask: [1, 1, 7, 15],
            omen_mask_light: 2, omen_mask_sound: 2,
        }
    }
}

#[derive(Clone)]
pub struct V3MacroConfig {
    pub ticks_per_macrocycle: u64, pub day_ticks: u64, pub heart_ticks: u64,
    pub crisis_tick: u64, pub epoch_tick: u64,
    pub omen_first_tick: u64, pub omen_step: u64,
    pub hearts_light: [i64; 16], pub hearts_dark: [i64; 16],
    pub hearts_shadow: [i64; 16], pub hearts_potential: [i64; 16],
    pub hearts_activity: [i64; 16], pub hearts_pool_regen: [i64; 16],
    pub hearts_memory: [i64; 16], pub hearts_omen: [i64; 16],
    pub shadow_div: i64, pub shadow_decay_div: i64,
    pub assembly_dark_rate: i64, pub assembly_light_div: i64,
    pub assembly_decay_div: i64, pub pool_regen: i64, pub crisis_dark_div: i64,
}
impl Default for V3MacroConfig {
    fn default() -> Self {
        V3MacroConfig {
            ticks_per_macrocycle: 10_000, day_ticks: 5_000, heart_ticks: 625,
            crisis_tick: 5_000, epoch_tick: 10_000, omen_first_tick: 5_001, omen_step: 500,
            hearts_light: [120,100,100,130,90,100,100,80,90,100,100,70,100,100,90,80],
            hearts_dark: [90,100,80,100,130,110,100,120,130,110,100,110,100,110,130,110],
            hearts_shadow: [100,100,100,100,130,110,100,110,130,120,100,110,110,100,100,120],
            hearts_potential: [110,130,100,100,100,100,110,100,100,100,120,100,100,115,100,110],
            hearts_activity: [100,110,115,100,100,100,100,100,100,120,100,100,100,115,100,100],
            hearts_pool_regen: [10,20,10,10,5,5,15,5,5,5,20,5,5,10,5,5],
            hearts_memory: [100,100,110,110,100,120,100,100,100,100,100,100,100,100,100,120],
            hearts_omen: [100,100,100,110,100,100,100,120,100,100,100,100,120,100,110,130],
            shadow_div: 60, shadow_decay_div: 1000,
            assembly_dark_rate: 300, assembly_light_div: 10_000,
            assembly_decay_div: 10_000, pool_regen: 10, crisis_dark_div: 2,
        }
    }
}

#[derive(Clone)]
pub struct NpcClassesConfig {
    pub elite_activity_mult: i64,
    pub priest_light_mult: i64,
    pub mage_dark_mult: i64,
    pub mage_shadow_decay_mult: i64,
    pub priest_memory_bonus_pct: i64,
    pub mage_omen_bump_pct: i64,
    pub priest_mage_extra_light_mask: u16,
    pub priest_mage_extra_sound_mask: u16,
}
impl Default for NpcClassesConfig {
    fn default() -> Self {
        NpcClassesConfig {
            elite_activity_mult: 130, priest_light_mult: 130,
            mage_dark_mult: 130, mage_shadow_decay_mult: 130,
            priest_memory_bonus_pct: 50, mage_omen_bump_pct: 50,
            priest_mage_extra_light_mask: 2, priest_mage_extra_sound_mask: 2,
        }
    }
}

pub struct TickConfig {
    pub raw_len: usize,
    pub v2_thin: V2Config,
    pub v3_macro: V3MacroConfig,
    pub npc_classes: NpcClassesConfig,
}

impl TickConfig {
    pub fn load(path: &Path) -> std::io::Result<Self> {
        let bytes = std::fs::read(path)?;
        let raw_len = bytes.len();
        let text = String::from_utf8_lossy(&bytes).to_string();
        Ok(TickConfig {
            raw_len,
            v2_thin: parse_v2_thin(&text).unwrap_or_default(),
            v3_macro: parse_v3_macro(&text).unwrap_or_default(),
            npc_classes: parse_npc_classes(&text).unwrap_or_default(),
        })
    }
}

// ---- низкоуровневый JSON-сканер (без внешних крейтов) ----

fn extract_object<'a>(src: &'a str, key: &str) -> Option<&'a str> {
    let needle = format!("\"{}\"", key);
    let nb = needle.as_bytes();
    let b = src.as_bytes();
    let mut i = 0usize;
    let mut in_string = false;
    let mut found_after_colon: Option<usize> = None;
    while i < b.len() {
        let c = b[i];
        if in_string {
            if c == b'\\' { i += 2; continue; }
            if c == b'"' { in_string = false; }
            i += 1; continue;
        }
        if c == b'"' {
            if b[i..].starts_with(nb) {
                let mut j = i + nb.len();
                while j < b.len() && matches!(b[j], b' ' | b'\n' | b'\r' | b'\t') { j += 1; }
                if j < b.len() && b[j] == b':' { found_after_colon = Some(j + 1); break; }
            }
            in_string = true; i += 1; continue;
        }
        i += 1;
    }
    let mut i2 = found_after_colon?;
    while i2 < b.len() && b[i2] != b'{' { i2 += 1; }
    if i2 >= b.len() { return None; }
    let start = i2;
    let mut depth: i32 = 0;
    let mut in_str = false;
    let mut idx = start;
    while idx < b.len() {
        let c = b[idx];
        if in_str {
            if c == b'\\' { idx += 2; continue; }
            if c == b'"' { in_str = false; }
            idx += 1; continue;
        }
        if c == b'"' { in_str = true; idx += 1; continue; }
        if c == b'{' { depth += 1; }
        else if c == b'}' {
            depth -= 1;
            if depth == 0 { return Some(&src[start + 1..idx]); }
        }
        idx += 1;
    }
    None
}

fn parse_int_map(body: &str) -> BTreeMap<String, Vec<i64>> {
    let mut map: BTreeMap<String, Vec<i64>> = BTreeMap::new();
    let b = body.as_bytes();
    let mut i = 0usize;
    while i < b.len() {
        while i < b.len() && matches!(b[i], b' ' | b'\n' | b'\r' | b'\t' | b',') { i += 1; }
        if i >= b.len() { break; }
        if b[i] != b'"' { i += 1; continue; }
        i += 1;
        let start = i;
        while i < b.len() && b[i] != b'"' {
            if b[i] == b'\\' { i += 2; continue; }
            i += 1;
        }
        let key = String::from_utf8_lossy(&b[start..i]).to_string();
        i += 1;
        while i < b.len() && b[i] != b':' { i += 1; }
        if i >= b.len() { break; }
        i += 1;
        while i < b.len() && matches!(b[i], b' ' | b'\n' | b'\r' | b'\t') { i += 1; }
        if i >= b.len() { break; }
        match b[i] {
            b'[' => {
                i += 1;
                let mut vals: Vec<i64> = Vec::new();
                while i < b.len() {
                    while i < b.len() && matches!(b[i], b' ' | b'\n' | b'\r' | b'\t' | b',') { i += 1; }
                    if i >= b.len() { break; }
                    if b[i] == b']' { i += 1; break; }
                    if b[i] == b'"' {
                        i += 1;
                        while i < b.len() && b[i] != b'"' {
                            if b[i] == b'\\' { i += 2; continue; }
                            i += 1;
                        }
                        if i < b.len() { i += 1; }
                        continue;
                    }
                    if b[i] == b'-' || b[i].is_ascii_digit() {
                        let vstart = i;
                        if b[i] == b'-' { i += 1; }
                        while i < b.len() && b[i].is_ascii_digit() { i += 1; }
                        if let Ok(v) = std::str::from_utf8(&b[vstart..i]).unwrap_or("").parse::<i64>() {
                            vals.push(v);
                        }
                    } else { i += 1; }
                }
                map.insert(key, vals);
            }
            b'"' => {
                i += 1;
                while i < b.len() && b[i] != b'"' {
                    if b[i] == b'\\' { i += 2; continue; }
                    i += 1;
                }
                i += 1;
            }
            b't' | b'f' | b'n' => {
                while i < b.len() && b[i].is_ascii_alphanumeric() { i += 1; }
            }
            b'-' | b'0'..=b'9' => {
                let vstart = i;
                if b[i] == b'-' { i += 1; }
                while i < b.len() && b[i].is_ascii_digit() { i += 1; }
                if let Ok(v) = std::str::from_utf8(&b[vstart..i]).unwrap_or("").parse::<i64>() {
                    map.insert(key, vec![v]);
                }
            }
            _ => { i += 1; }
        }
    }
    map
}

fn gi(map: &BTreeMap<String, Vec<i64>>, key: &str, def: i64) -> i64 {
    map.get(key).and_then(|v| v.first().copied()).unwrap_or(def)
}
fn gu(map: &BTreeMap<String, Vec<i64>>, key: &str, def: u64) -> u64 {
    gi(map, key, def as i64) as u64
}
fn ga4i(map: &BTreeMap<String, Vec<i64>>, key: &str, def: [i64; 4]) -> [i64; 4] {
    if let Some(v) = map.get(key) { if v.len() >= 4 { return [v[0], v[1], v[2], v[3]]; } }
    def
}
fn ga4u(map: &BTreeMap<String, Vec<i64>>, key: &str, def: [u16; 4]) -> [u16; 4] {
    if let Some(v) = map.get(key) { if v.len() >= 4 {
        return [v[0] as u16, v[1] as u16, v[2] as u16, v[3] as u16];
    } }
    def
}
fn ga16(map: &BTreeMap<String, Vec<i64>>, key: &str, def: [i64; 16]) -> [i64; 16] {
    if let Some(v) = map.get(key) { if v.len() >= 16 {
        let mut out = [0i64; 16];
        for k in 0..16 { out[k] = v[k]; }
        return out;
    } }
    def
}

fn parse_v2_thin(src: &str) -> Option<V2Config> {
    let body = extract_object(src, "v2_thin")?;
    let m = parse_int_map(body);
    let d = V2Config::default();
    let mut c = d.clone();
    c.activity_cap = gi(&m, "activity_cap", d.activity_cap);
    c.shadow_div = gi(&m, "shadow_div", d.shadow_div);
    c.assembly_dark_rate = gi(&m, "assembly_dark_rate", d.assembly_dark_rate);
    c.assembly_light_div = gi(&m, "assembly_light_div", d.assembly_light_div);
    c.omen_residue_gain = gi(&m, "omen_residue_gain", d.omen_residue_gain);
    c.omen_residue_decay = gi(&m, "omen_residue_decay", d.omen_residue_decay);
    c.omen_bump = gi(&m, "omen_bump", d.omen_bump);
    c.omen_shadow_inc = gi(&m, "omen_shadow_inc", d.omen_shadow_inc);
    c.drain_loss = gi(&m, "drain_loss", d.drain_loss);
    c.drain_gain_rate = gi(&m, "drain_gain_rate", d.drain_gain_rate);
    c.contract_debt_inc = gi(&m, "contract_debt_inc", d.contract_debt_inc);
    c.drain_shadow_inc = gi(&m, "drain_shadow_inc", d.drain_shadow_inc);
    c.soul_tier_low = gi(&m, "soul_tier_low", d.soul_tier_low);
    c.soul_tier_high = gi(&m, "soul_tier_high", d.soul_tier_high);
    c.km_dark_mult = ga4i(&m, "km_dark_mult", d.km_dark_mult);
    c.km_light_mult = ga4i(&m, "km_light_mult", d.km_light_mult);
    c.assembly_init_light = ga4i(&m, "assembly_init_light", d.assembly_init_light);
    c.assembly_init_dark = ga4i(&m, "assembly_init_dark", d.assembly_init_dark);
    c.km_light_mask = ga4u(&m, "km_light_mask", d.km_light_mask);
    c.km_sound_mask = ga4u(&m, "km_sound_mask", d.km_sound_mask);
    c.omen_mask_light = gi(&m, "omen_mask_light", d.omen_mask_light as i64) as u16;
    c.omen_mask_sound = gi(&m, "omen_mask_sound", d.omen_mask_sound as i64) as u16;
    Some(c)
}

fn parse_v3_macro(src: &str) -> Option<V3MacroConfig> {
    let body = extract_object(src, "v3_macrocycle")?;
    let m = parse_int_map(body);
    let d = V3MacroConfig::default();
    let mut c = d.clone();
    c.ticks_per_macrocycle = gu(&m, "ticks_per_macrocycle", d.ticks_per_macrocycle);
    c.day_ticks = gu(&m, "day_ticks", d.day_ticks);
    c.heart_ticks = gu(&m, "heart_ticks", d.heart_ticks);
    c.crisis_tick = gu(&m, "crisis_tick", d.crisis_tick);
    c.epoch_tick = gu(&m, "epoch_tick", d.epoch_tick);
    c.omen_first_tick = gu(&m, "omen_first_tick", d.omen_first_tick);
    c.omen_step = gu(&m, "omen_step", d.omen_step);
    c.hearts_light = ga16(&m, "hearts_light", d.hearts_light);
    c.hearts_dark = ga16(&m, "hearts_dark", d.hearts_dark);
    c.hearts_shadow = ga16(&m, "hearts_shadow", d.hearts_shadow);
    c.hearts_potential = ga16(&m, "hearts_potential", d.hearts_potential);
    c.hearts_activity = ga16(&m, "hearts_activity", d.hearts_activity);
    c.hearts_pool_regen = ga16(&m, "hearts_pool_regen", d.hearts_pool_regen);
    c.hearts_memory = ga16(&m, "hearts_memory", d.hearts_memory);
    c.hearts_omen = ga16(&m, "hearts_omen", d.hearts_omen);
    c.shadow_div = gi(&m, "shadow_div", d.shadow_div);
    c.shadow_decay_div = gi(&m, "shadow_decay_div", d.shadow_decay_div);
    c.assembly_dark_rate = gi(&m, "assembly_dark_rate", d.assembly_dark_rate);
    c.assembly_light_div = gi(&m, "assembly_light_div", d.assembly_light_div);
    c.assembly_decay_div = gi(&m, "assembly_decay_div", d.assembly_decay_div);
    c.pool_regen = gi(&m, "pool_regen", d.pool_regen);
    c.crisis_dark_div = gi(&m, "crisis_dark_div", d.crisis_dark_div);
    Some(c)
}

fn parse_npc_classes(src: &str) -> Option<NpcClassesConfig> {
    let body = extract_object(src, "npc_classes")?;
    let m = parse_int_map(body);
    let d = NpcClassesConfig::default();
    let mut c = d.clone();
    c.elite_activity_mult = gi(&m, "elite_activity_mult", d.elite_activity_mult);
    c.priest_light_mult = gi(&m, "priest_light_mult", d.priest_light_mult);
    c.mage_dark_mult = gi(&m, "mage_dark_mult", d.mage_dark_mult);
    c.mage_shadow_decay_mult = gi(&m, "mage_shadow_decay_mult", d.mage_shadow_decay_mult);
    c.priest_memory_bonus_pct = gi(&m, "priest_memory_bonus_pct", d.priest_memory_bonus_pct);
    c.mage_omen_bump_pct = gi(&m, "mage_omen_bump_pct", d.mage_omen_bump_pct);
    c.priest_mage_extra_light_mask = gi(&m, "priest_mage_extra_light_mask", d.priest_mage_extra_light_mask as i64) as u16;
    c.priest_mage_extra_sound_mask = gi(&m, "priest_mage_extra_sound_mask", d.priest_mage_extra_sound_mask as i64) as u16;
    Some(c)
}