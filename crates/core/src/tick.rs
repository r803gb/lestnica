//! Скелет тика: состояние мира, детерминированный шаг, дайджест.
//! Арифметика: целые fixed point, SCALE = 10^6. Все значения неотрицательные.
use crate::rng::Rng;

pub const SCALE: i64 = 1_000_000;

pub struct Agent {
    pub potential: i64, // Q-подобный потенциал носителя
    pub activity: i64,  // накопленные следы активности
    pub shadow: i64,    // накопленная тень
}

pub struct World {
    pub tick: u64,
    pub agents: Vec<Agent>,
    pub pool: i64,   // ресурс мира E
    pub debt: i64,   // мировой долг
    pub memory: i64, // M_cr
}

const FORGET: i64 = 20;        // забывание за тик: m - m*FORGET/SCALE
const GROWTH: i64 = 30;        // рост потребления элиты за тик (на агента)
const DRAIN: i64 = 2;          // расход пула от избыточного потребления
const ACTIVITY_BASE: i64 = 5;  // базовые следы за тик

impl World {
    pub fn new(seed: u64, n_agents: usize) -> Self {
        let mut rng = Rng::new(seed);
        let mut agents = Vec::with_capacity(n_agents);
        for _ in 0..n_agents {
            agents.push(Agent {
                potential: 800_000 + rng.next_below(200_000) as i64,
                activity: 0,
                shadow: 0,
            });
        }
        World { tick: 0, agents, pool: 900_000, debt: 1_000_000, memory: 900_000 }
    }

    /// Один детерминированный шаг. Порядок полей фиксирован:
    /// сначала агенты по индексам, затем мировые агрегаты.
    pub fn step(&mut self) {
        self.tick += 1;
        let n = self.agents.len() as i64;
        for a in self.agents.iter_mut() {
            a.potential = a.potential - a.potential * FORGET / SCALE + ACTIVITY_BASE;
            a.activity += ACTIVITY_BASE;
            a.shadow = a.shadow + (GROWTH * FORGET) / SCALE / n.max(1);
        }
        let excess = self.agents.iter().map(|a| GROWTH).sum::<i64>() / n.max(1);
        self.pool -= excess * DRAIN / SCALE * n;
        if self.pool < 100_000 { self.pool = 100_000; } // предохранитель каркаса
        self.memory = self.memory - self.memory * FORGET / SCALE + 1;
    }

    /// Дайджест состояния: FNV-1a 64 over little-endian байты полей.
    pub fn digest(&self) -> String {
        let mut h: u64 = 0xcbf29ce484222325;
        let mut feed = |bytes: &[u8], h: &mut u64| {
            for &b in bytes {
                *h ^= b as u64;
                *h = h.wrapping_mul(0x100000001b3);
            }
        };
        feed(&self.tick.to_le_bytes(), &mut h);
        feed(&self.pool.to_le_bytes(), &mut h);
        feed(&self.debt.to_le_bytes(), &mut h);
        feed(&self.memory.to_le_bytes(), &mut h);
        for a in self.agents.iter() {
            feed(&a.potential.to_le_bytes(), &mut h);
            feed(&a.activity.to_le_bytes(), &mut h);
            feed(&a.shadow.to_le_bytes(), &mut h);
        }
        format!("{:016x}", h)
    }
}
