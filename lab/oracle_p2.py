# -*- coding: utf-8 -*-
"""Оракул П2: 100 агентов x 100 тиков, целочисленная арифметика (fixed point).
Эталон для сверки с Rust-ядром (правка 65: Python проверяет, Rust исполняет).
Запуск:
  python3 lab/oracle_p2.py --write   # заморозка эталона
  python3 lab/oracle_p2.py           # сверка (ORACLE OK / FAIL)
Все значения неотрицательные; деление — floor; порядок полей фиксирован.
"""
import json, sys, os

SCALE = 10 ** 6
N_AGENTS = 100
N_TICKS = 100
FORGET = 20          # забывание за тик
GROWTH = 30          # рост потребления элиты за тик
DRAIN = 2
ACTIVITY_BASE = 5
CRISIS_INJECT = 150_000
CIRC_INJECT = 100_000

SCENES = {
    "S1": {"events": {}},
    "S2": {"events": {50: "crisis"}},
    "S3": {"events": {40: "circulation"}},
}

def xorshift(state):
    x = state & ((1 << 64) - 1) or 1
    x ^= (x << 13) & MASK64
    x ^= x >> 7
    x ^= (x << 17) & MASK64
    return x

MASK64 = (1 << 64) - 1

def fnv1a(data, h=0xcbf29ce484222325):
    for b in data:
        h ^= b
        h = (h * 0x100000001b3) & MASK64
    return h

def digest_int(v, h):
    return fnv1a((v & MASK64).to_bytes(8, "little"), h)

def run_scene(seed, events):
    # детерминированное инициализация агентов (совпадает с Rust: 800k + rnd%200k)
    state = seed or 1
    agents = []
    for _ in range(N_AGENTS):
        state = xorshift(state)
        agents.append({"potential": 800_000 + (state % 200_000), "activity": 0, "shadow": 0})
    pool, debt, memory = 900_000, 1_000_000, 900_000
    digests = []
    for tick in range(1, N_TICKS + 1):
        ev = events.get(tick)
        for a in agents:
            a["potential"] = a["potential"] - a["potential"] * FORGET // SCALE + ACTIVITY_BASE
            a["activity"] += ACTIVITY_BASE
            a["shadow"] = a["shadow"] + GROWTH * FORGET // SCALE // N_AGENTS
        excess = GROWTH
        pool -= excess * DRAIN // SCALE * N_AGENTS
        if pool < 100_000:
            pool = 100_000
        memory = memory - memory * FORGET // SCALE + 1
        if ev == "crisis":
            pool = 600_000
            memory = min(memory + CRISIS_INJECT, SCALE)
            for a in agents:
                a["potential"] = min(a["potential"] + CRISIS_INJECT // N_AGENTS, SCALE)
                a["shadow"] = a["shadow"] // 2
        elif ev == "circulation":
            debt = debt // 2
            memory = min(memory + CIRC_INJECT, SCALE)
        h = 0xcbf29ce484222325
        h = digest_int(tick, h)
        h = digest_int(pool, h); h = digest_int(debt, h); h = digest_int(memory, h)
        for a in agents:
            h = digest_int(a["potential"], h)
            h = digest_int(a["activity"], h)
            h = digest_int(a["shadow"], h)
        digests.append("%016x" % h)
    return digests

def main():
    golden_path = os.path.join(os.path.dirname(__file__), "golden_p2.json")
    if "--write" in sys.argv:
        data = {s: run_scene(42, cfg["events"]) for s, cfg in SCENES.items()}
        with open(golden_path, "w") as f:
            json.dump(data, f, indent=1)
        print("ETHALON записан: %s (сцен: %d, тиков: %d)" % (golden_path, len(SCENES), N_TICKS))
        return 0
    if not os.path.exists(golden_path):
        print("FAIL: эталон не найден — запусти python3 lab/oracle_p2.py --write")
        return 2
    with open(golden_path) as f:
        golden = json.load(f)
    ok = True
    for s, cfg in SCENES.items():
        cur = run_scene(42, cfg["events"])
        exp = golden.get(s)
        if cur != exp:
            ok = False
            bad = [i + 1 for i, (a, b) in enumerate(zip(cur, exp)) if a != b]
            print("FAIL %s: первый расходящийся тик %s из %s" % (s, bad[0] if bad else "?", N_TICKS))
    print("ORACLE OK" if ok else "ORACLE FAIL")
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())
