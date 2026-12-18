use lestnica_core::config::TickConfig;
use lestnica_core::tick::World;
use lestnica_core::thin;
use lestnica_core::macrocycle;
use std::path::Path;

fn main() {
    let args: Vec<String> = std::env::args().collect();
    match args.get(1).map(|s| s.as_str()) {
        Some("p3") => run_p3(),
        Some("p3-view") => run_p3_view(&args),
        Some("p3-stats") => run_p3_stats(),
        Some("p4") => run_p4(),
        Some("p5") => run_p5(),
        _ => run_default(),
    }
}

fn load_cfg() -> TickConfig {
    TickConfig::load(Path::new("configs/tick.json"))
        .expect("не найден configs/tick.json (запускать из корня)")
}

fn run_default() {
    let cfg = load_cfg();
    let mut world = World::new(42, 100);
    for _ in 0..10 {
        world.step();
        println!("tick {:02} digest {}", world.tick, world.digest());
    }
    println!("config bytes: {}", cfg.raw_len);
}

fn run_p3() {
    let cfg = load_cfg();
    for (name, scene) in thin::scenes() {
        let digests = thin::run_scene(42, scene.thin, &scene.events, &cfg.v2_thin);
        for (i, d) in digests.iter().enumerate() {
            println!("{} {} {}", name, i + 1, d);
        }
    }
}

fn run_p3_view(args: &[String]) {
    let scene_name = args.get(2).map(|s| s.as_str()).unwrap_or("S6");
    let n_ticks: u64 = args.get(3).and_then(|s| s.parse().ok()).unwrap_or(100);
    let cfg = load_cfg();
    let scenes = thin::scenes();
    let found = scenes.iter().find(|(n, _)| *n == scene_name);
    let (_, scene) = match found {
        Some(x) => x,
        None => {
            eprintln!("сцена '{}' не найдена", scene_name);
            std::process::exit(2);
        }
    };
    let (_, snap) =
        thin::run_scene_with_snapshot(42, scene.thin, &scene.events, &cfg.v2_thin, n_ticks);
    print_snapshot(&snap);
}

fn run_p3_stats() {
    let cfg = load_cfg();
    let scenes = thin::scenes();
    let ticks = [10u64, 50, 100, 200, 500, 1000, 5000, 10000];
    for (name, scene) in &scenes {
        if *name != "S6" {
            continue;
        }
        println!("\n########## S6 (baseline) ##########");
        for &tick in &ticks {
            let (_, snap) =
                thin::run_scene_with_snapshot(42, scene.thin, &scene.events, &cfg.v2_thin, tick);
            print_snapshot(&snap);
        }
    }
}

fn run_p4() {
    let cfg = load_cfg();
    for (name, scene) in macrocycle::scenes_macro() {
        let digests = macrocycle::run_scene_macro(
            42, &scene, &cfg.v2_thin, &cfg.v3_macro,
        );
        for (i, d) in digests.iter().enumerate() {
            println!("{} {} {}", name, i + 1, d);
        }
    }
}

fn run_p5() {
    let cfg = load_cfg();
    for (name, scene) in lestnica_core::macrocycle_v31::scenes_macro_v31() {
        let digests = lestnica_core::macrocycle_v31::run_scene_macro_v31(
            42, &scene, &cfg.v2_thin, &cfg.v3_macro, &cfg.npc_classes,
        );
        for (i, d) in digests.iter().enumerate() {
            println!("{} {} {}", name, i + 1, d);
        }
    }
}

fn print_snapshot(s: &thin::WorldSnapshot) {
    println!("=== Snapshot at tick {} ===", s.tick);
    println!(
        "World: pool={} debt={} memory={} epoch={} omen_residue={} thin_tension={}",
        s.pool, s.debt, s.memory, s.epoch, s.omen_residue, s.thin_tension
    );
    let mut km_counts = [0u32; 4];
    let mut tier_counts = [0u32; 3];
    let mut path_counts = [0u32; 3];
    let mut n: i64 = 0;
    let (mut sum_l, mut sum_d, mut sum_sh, mut sum_p, mut sum_a) = (0i64, 0i64, 0i64, 0i64, 0i64);
    let (mut max_l, mut max_d, mut max_sh) = (i64::MIN, i64::MIN, i64::MIN);
    for a in &s.agents {
        n += 1;
        let ki = a.km_type as usize;
        if ki < 4 { km_counts[ki] += 1; }
        let ti = a.soul_tier as usize;
        if ti < 3 { tier_counts[ti] += 1; }
        let pi = a.path as usize;
        if pi < 3 { path_counts[pi] += 1; }
        sum_l += a.assembly_light;
        sum_d += a.assembly_dark;
        sum_sh += a.shadow;
        sum_p += a.potential;
        sum_a += a.activity;
        max_l = max_l.max(a.assembly_light);
        max_d = max_d.max(a.assembly_dark);
        max_sh = max_sh.max(a.shadow);
    }
    if n > 0 {
        println!("Agents (n={}):", n);
        println!(
            "  KM  : MT={} R={} MG={} U={}",
            km_counts[0], km_counts[1], km_counts[2], km_counts[3]
        );
        println!(
            "  tier: 0={} 1={} 2={}",
            tier_counts[0], tier_counts[1], tier_counts[2]
        );
        println!(
            "  path: 0={} 1={} 2={}",
            path_counts[0], path_counts[1], path_counts[2]
        );
        println!(
            "  avg : light={} dark={} shadow={} potential={} activity={}",
            sum_l / n, sum_d / n, sum_sh / n, sum_p / n, sum_a / n
        );
        println!("  max : light={} dark={} shadow={}", max_l, max_d, max_sh);
    }
}