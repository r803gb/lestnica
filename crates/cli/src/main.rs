use lestnica_core::config::TickConfig;
use lestnica_core::tick::World;
use std::path::Path;

fn main() {
    let path = Path::new("configs/tick.json");
    let cfg = TickConfig::load(path).expect("не найден configs/tick.json (запускать из корня)");
    let mut world = World::new(42, 100);
    for i in 0..10 {
        world.step();
        println!("tick {:02} digest {}", world.tick, world.digest());
    }
    println!("config bytes: {}", cfg.raw_len);
}
