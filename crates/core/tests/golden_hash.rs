use lestnica_core::tick::World;

/// Golden-hash: 1000 тиков от фиксированного сид-состояния.
/// Первая генерация: GOLDEN_WRITE=1 cargo test -p lestnica-core --test golden_hash
#[test]
fn golden_hash_1000_ticks() {
    let mut world = World::new(42, 100);
    for _ in 0..1000 {
        world.step();
    }
    let h = world.digest();
    let path = "tests/golden.txt";
    if std::env::var("GOLDEN_WRITE").is_ok() {
        std::fs::write(path, &h).expect("write golden");
    }
    let expected = std::fs::read_to_string(path)
        .expect("golden.txt не найден: запусти GOLDEN_WRITE=1 cargo test");
    assert_eq!(h.trim(), expected.trim(), "golden hash mismatch — недетерминизм или изменение ядра");
}
