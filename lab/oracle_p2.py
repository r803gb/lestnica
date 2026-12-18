# -*- coding: utf-8 -*-
"""Оракул П2 v2: 5 сцен, 100 агентов x 100 тиков, целочисленная арифметика (fixed point).
Эталон для сверки с Rust-ядром (правка 65). Спецификация: docs/tick_spec.md.
Запуск:
  python3 lab/oracle_p2.py --write   # заморозка: ДОБАВЛЯЕТ только новые сцены
  python3 lab/oracle_p2.py           # сверка (ORACLE OK / FAIL)
Замороженные сцены не перезаписываются: расхождение при --write — ошибка (exit 3).
"""
import json, sys, os

SCALE = 10 ** 6
N_AGENTS = 100
N_TICKS = 100
FORGET = 20
GROWTH = 30
DRAIN = 2
ACTIVITY_BASE = 5
CRISIS_INJECT = 150_000
CIRC_INJECT = 100_000
MASK64 = (1 << 64) - 1

SCENES = {
    "S1": {},
    "S2": {50: "crisis"},
    "S3": {40: "circulation"},
    "S4": {30: "crisis", 60: "circulation"},
    "S5": {20: "crisis", 80: "crisis"},
}

def xorshift(state):
    x = (state & MASK64) or 1
    x ^= (x << 13) & MASK64
    x ^= x >> 7
    x ^= (x << 17) & MASK64
    return x

def fnv1a(data, h=0xcbf29ce484222325):
    for b in data:
        h ^= b
        h = (h * 0x100000001b3) & MASK64
    return h

def digest_int(v, h):
    return fnv1a((v & MASK64).to_bytes(8, "little"), h)

def run_scene(seed, events):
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
            bump = CRISIS_INJECT // N_AGENTS
            for a in agents:
                a["potential"] = min(a["potential"] + bump, SCALE)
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
    golden_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "golden_p2.json")
    computed = {s: run_scene(42, SCENES[s]) for s in SCENES}
    golden = {}
    if os.path.exists(golden_path):
        with open(golden_path) as f:
            golden = json.load(f)
        for s in golden:
            if s in SCENES and golden[s] != computed[s]:
                print("FREEZE VIOLATION: замороженная сцена %s разошлась — запись запрещена" % s)
                return 3
    if "--write" in sys.argv:
        new = {s: d for s, d in computed.items() if s not in golden}
        if not new:
            print("НЕТ НОВЫХ СЦЕН: всё уже заморожено и совпадает")
        merged = dict(golden); merged.update(new)
        with open(golden_path, "w") as f:
            json.dump(merged, f, indent=1)
        print("ЗАМОРОЗКА: добавлено сцен %d (всего %d)" % (len(new), len(merged)))
        return 0
    ok = True
    for s in golden:
        cur = computed.get(s)
        if cur is None:
            print("SKIP %s (не определена в этой версии)" % s)
            continue
        if cur != golden[s]:
            ok = False
            bad = [i + 1 for i, (a, b) in enumerate(zip(cur, golden[s])) if a != b]
            print("FAIL %s: первый расходящийся тик %s из %d" % (s, bad[0] if bad else N_TICKS, N_TICKS))
    print("ORACLE OK" if ok else "ORACLE FAIL")
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())
