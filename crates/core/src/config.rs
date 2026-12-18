//! Загрузка конфига тика (JSON) — каркас читает байты и длину,
//! разбор полей добавится при переносе формул (недели 3-4).
use std::path::Path;

pub struct TickConfig {
    pub raw_len: usize,
}

impl TickConfig {
    pub fn load(path: &Path) -> std::io::Result<Self> {
        let bytes = std::fs::read(path)?;
        Ok(TickConfig { raw_len: bytes.len() })
    }
}
