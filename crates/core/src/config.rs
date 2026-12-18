//! Устойчивый парсер configs/tick.json:
//! - читает секцию "v2_thin" (целые + массивы целых)
//! - корректно пропускает строковые поля (_comment_*), true/false/null
//! - при поиске { } и ключей учитывает содержимое строк ("..."), поэтому
//!   подстрочные вхождения ключа внутри описаний не путают парсер
use std::collections::BTreeMap;
use std::path::Path;
use crate::tick::SCALE;

#[derive(Clone)]
pub struct V2Config {
    pub activity_cap: i64,
    pub shadow_div: i64,
    pub assembly_dark_rate: i64,
    pub assembly_light_div: i64,
    pub omen_residue_gain: i64,
    pub omen_residue_decay: i64,
    pub omen_bump: i64,
    pub omen_shadow_inc: i64,
    pub drain_loss: i64,
    pub drain_gain_rate: i64,
    pub contract_debt_inc: i64,
    pub drain_shadow_inc: i64,
    pub soul_tier_low: i64,
    pub soul_tier_high: i64,
    pub km_dark_mult: [i64; 4],
    pub km_light_mult: [i64; 4],
    pub assembly_init_light: [i64; 4],
    pub assembly_init_dark: [i64; 4],
    pub km_light_mask: [u16; 4],
    pub km_sound_mask: [u16; 4],
    pub omen_mask_light: u16,
    pub omen_mask_sound: u16,
}

impl Default for V2Config {
    fn default() -> Self {
        V2Config {
            activity_cap: SCALE,
            shadow_div: 20,
            assembly_dark_rate: 10_000_000,
            assembly_light_div: 1000,
            omen_residue_gain: 50_000,
            omen_residue_decay: 500,
            omen_bump: 1_000,
            omen_shadow_inc: 500,
            drain_loss: 200_000,
            drain_gain_rate: 700_000,
            contract_debt_inc: 50_000,
            drain_shadow_inc: 5_000,
            soul_tier_low: 700_000,
            soul_tier_high: 900_000,
            km_dark_mult: [50, 80, 130, 100],
            km_light_mult: [100, 130, 100, 100],
            assembly_init_light: [200_000, 500_000, 300_000, 400_000],
            assembly_init_dark: [100_000, 200_000, 400_000, 300_000],
            km_light_mask: [1, 3, 15, 15],
            km_sound_mask: [1, 1, 7, 15],
            omen_mask_light: 2,
            omen_mask_sound: 2,
        }
    }
}

pub struct TickConfig {
    pub raw_len: usize,
    pub v2_thin: V2Config,
}

impl TickConfig {
    pub fn load(path: &Path) -> std::io::Result<Self> {
        let bytes = std::fs::read(path)?;
        let raw_len = bytes.len();
        let text = String::from_utf8_lossy(&bytes).to_string();
        let v2_thin = parse_v2_thin(&text).unwrap_or_default();
        Ok(TickConfig { raw_len, v2_thin })
    }
}

/// Находит содержимое объекта по ключу. Учитывает строки ("...") —
/// скобки { } и ключ внутри строк не считаются. Возвращает срез
/// без внешних { }.
fn extract_object<'a>(src: &'a str, key: &str) -> Option<&'a str> {
    let needle = format!("\"{}\"", key);
    let needle_b = needle.as_bytes();
    let b = src.as_bytes();
    let mut i = 0usize;
    let mut in_string = false;
    let mut found_after_colon: Option<usize> = None;

    while i < b.len() {
        let c = b[i];
        if in_string {
            if c == b'\\' { i += 2; continue; }
            if c == b'"' { in_string = false; }
            i += 1;
            continue;
        }
        if c == b'"' {
            if b[i..].starts_with(needle_b) {
                let mut j = i + needle_b.len();
                while j < b.len()
                    && matches!(b[j], b' ' | b'\n' | b'\r' | b'\t')
                {
                    j += 1;
                }
                if j < b.len() && b[j] == b':' {
                    found_after_colon = Some(j + 1);
                    break;
                }
            }
            in_string = true;
            i += 1;
            continue;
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
            idx += 1;
            continue;
        }
        if c == b'"' { in_str = true; idx += 1; continue; }
        if c == b'{' { depth += 1; }
        else if c == b'}' {
            depth -= 1;
            if depth == 0 {
                return Some(&src[start + 1..idx]);
            }
        }
        idx += 1;
    }
    None
}

/// Разбор содержимого объекта: числа и массивы чисел попадают в map;
/// строковые значения, true/false/null — пропускаются.
fn parse_int_map(body: &str) -> BTreeMap<String, Vec<i64>> {
    let mut map: BTreeMap<String, Vec<i64>> = BTreeMap::new();
    let b = body.as_bytes();
    let mut i = 0usize;
    while i < b.len() {
        while i < b.len()
            && matches!(b[i], b' ' | b'\n' | b'\r' | b'\t' | b',')
        {
            i += 1;
        }
        if i >= b.len() { break; }
        if b[i] != b'"' { i += 1; continue; }

        // читаем ключ
        i += 1;
        let start = i;
        while i < b.len() && b[i] != b'"' {
            if b[i] == b'\\' { i += 2; continue; }
            i += 1;
        }
        let key = String::from_utf8_lossy(&b[start..i]).to_string();
        i += 1;

        // ищем :
        while i < b.len() && b[i] != b':' { i += 1; }
        if i >= b.len() { break; }
        i += 1;

        // пропускаем пробелы
        while i < b.len()
            && matches!(b[i], b' ' | b'\n' | b'\r' | b'\t')
        {
            i += 1;
        }
        if i >= b.len() { break; }

        match b[i] {
            b'[' => {
                i += 1;
                let mut vals: Vec<i64> = Vec::new();
                while i < b.len() {
                    while i < b.len()
                        && matches!(b[i], b' ' | b'\n' | b'\r' | b'\t' | b',')
                    {
                        i += 1;
                    }
                    if i >= b.len() || b[i] == b']' { i += 1; break; }
                    let vstart = i;
                    if b[i] == b'-' { i += 1; }
                    while i < b.len() && b[i].is_ascii_digit() { i += 1; }
                    if let Ok(v) = std::str::from_utf8(&b[vstart..i])
                        .unwrap_or("")
                        .parse::<i64>()
                    {
                        vals.push(v);
                    }
                }
                map.insert(key, vals);
            }
            b'"' => {
                // строковое значение — пропускаем (комментарии и пр.)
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
                if let Ok(v) = std::str::from_utf8(&b[vstart..i])
                    .unwrap_or("")
                    .parse::<i64>()
                {
                    map.insert(key, vec![v]);
                }
            }
            _ => { i += 1; }
        }
    }
    map
}

fn get_i64(map: &BTreeMap<String, Vec<i64>>, key: &str, def: i64) -> i64 {
    map.get(key).and_then(|v| v.first().copied()).unwrap_or(def)
}

fn get_arr4_i64(map: &BTreeMap<String, Vec<i64>>, key: &str, def: [i64; 4]) -> [i64; 4] {
    if let Some(v) = map.get(key) {
        if v.len() >= 4 {
            return [v[0], v[1], v[2], v[3]];
        }
    }
    def
}

fn get_arr4_u16(map: &BTreeMap<String, Vec<i64>>, key: &str, def: [u16; 4]) -> [u16; 4] {
    if let Some(v) = map.get(key) {
        if v.len() >= 4 {
            return [v[0] as u16, v[1] as u16, v[2] as u16, v[3] as u16];
        }
    }
    def
}

fn parse_v2_thin(src: &str) -> Option<V2Config> {
    let body = extract_object(src, "v2_thin")?;
    let map = parse_int_map(body);
    let d = V2Config::default();
    let mut cfg = d.clone();
    cfg.activity_cap = get_i64(&map, "activity_cap", d.activity_cap);
    cfg.shadow_div = get_i64(&map, "shadow_div", d.shadow_div);
    cfg.assembly_dark_rate = get_i64(&map, "assembly_dark_rate", d.assembly_dark_rate);
    cfg.assembly_light_div = get_i64(&map, "assembly_light_div", d.assembly_light_div);
    cfg.omen_residue_gain = get_i64(&map, "omen_residue_gain", d.omen_residue_gain);
    cfg.omen_residue_decay = get_i64(&map, "omen_residue_decay", d.omen_residue_decay);
    cfg.omen_bump = get_i64(&map, "omen_bump", d.omen_bump);
    cfg.omen_shadow_inc = get_i64(&map, "omen_shadow_inc", d.omen_shadow_inc);
    cfg.drain_loss = get_i64(&map, "drain_loss", d.drain_loss);
    cfg.drain_gain_rate = get_i64(&map, "drain_gain_rate", d.drain_gain_rate);
    cfg.contract_debt_inc = get_i64(&map, "contract_debt_inc", d.contract_debt_inc);
    cfg.drain_shadow_inc = get_i64(&map, "drain_shadow_inc", d.drain_shadow_inc);
    cfg.soul_tier_low = get_i64(&map, "soul_tier_low", d.soul_tier_low);
    cfg.soul_tier_high = get_i64(&map, "soul_tier_high", d.soul_tier_high);
    cfg.km_dark_mult = get_arr4_i64(&map, "km_dark_mult", d.km_dark_mult);
    cfg.km_light_mult = get_arr4_i64(&map, "km_light_mult", d.km_light_mult);
    cfg.assembly_init_light = get_arr4_i64(&map, "assembly_init_light", d.assembly_init_light);
    cfg.assembly_init_dark = get_arr4_i64(&map, "assembly_init_dark", d.assembly_init_dark);
    cfg.km_light_mask = get_arr4_u16(&map, "km_light_mask", d.km_light_mask);
    cfg.km_sound_mask = get_arr4_u16(&map, "km_sound_mask", d.km_sound_mask);
    cfg.omen_mask_light = get_i64(&map, "omen_mask_light", d.omen_mask_light as i64) as u16;
    cfg.omen_mask_sound = get_i64(&map, "omen_mask_sound", d.omen_mask_sound as i64) as u16;
    Some(cfg)
}