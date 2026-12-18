use lestnica_core::config::TickConfig;
use lestnica_core::tick::World;
use lestnica_core::thin;
use std::path::Path;

fn main() {
    let args: Vec<String> = std::env::args().collect();
    match args.get(1).map(|s| s.as_str()) {
        Some("p3") => run_p3(),
        _ => run_default(),
    }
}

fn run_default() {
    let path = Path::new("configs/tick.json");
    let cfg = TickConfig::load(path).expect("не найден configs/tick.json (запускать из корня)");
    let mut world = World::new(42, 100);
    for _ in 0..10 {
        world.step();
        println!("tick {:02} digest {}", world.tick, world.digest());
    }
    println!("config bytes: {}", cfg.raw_len);
}

fn run_p3() {
    for (name, scene) in thin::scenes() {
        let digests = thin::run_scene(42, scene.thin, &scene.events);
        for (i, d) in digests.iter().enumerate() {
            println!("{} {} {}", name, i + 1, d);
        }
    }
}