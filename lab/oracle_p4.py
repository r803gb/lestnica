# -*- coding: utf-8 -*-
"""Оракул P4 (макроцикл v3, Сварожий круг).
6 сцен L1–L6 × 10000 тиков. Сверка с Rust (macrocycle.rs) через lab/verify_rust_p4.py.
Запуск:
  python3 lab/oracle_p4.py --write   # заморозка (создать golden_p4.json)
  python3 lab/oracle_p4.py           # сверка (ORACLE OK / FAIL)
"""
import json, sys, os

SCALE = 10**6
N = 100
N_TICKS = 10000

FORGET = 20; GROWTH = 30; DRAIN = 2
ACTIVITY_BASE = 5
CRISIS_INJECT = 150_000
MASK64 = (1 << 64) - 1

KM_MT, KM_R, KM_MG, KM_U = 0, 1, 2, 3

# --- v2-константы (для инициализации агентов и событий) ---
V2_ACTIVITY_CAP = SCALE
V2_OMEN_RESIDUE_GAIN = 50_000
V2_OMEN_RESIDUE_DECAY = 500
V2_OMEN_BUMP = 1_000
V2_OMEN_SHADOW_INC = 500
V2_SOUL_LOW = 700_000
V2_SOUL_HIGH = 900_000
V2_KM_DARK = {KM_MT: 50, KM_R: 80, KM_MG: 130, KM_U: 100}
V2_KM_LIGHT = {KM_MT: 100, KM_R: 130, KM_MG: 100, KM_U: 100}
V2_INIT_L = {KM_MT: 200_000, KM_R: 500_000, KM_MG: 300_000, KM_U: 400_000}
V2_INIT_D = {KM_MT: 100_000, KM_R: 200_000, KM_MG: 400_000, KM_U: 300_000}
V2_MASK = {KM_MT: (1, 1), KM_R: (3, 1), KM_MG: (15, 7), KM_U: (15, 15)}
OMEN_MASK_LIGHT = 2
OMEN_MASK_SOUND = 2

# --- v3 (Чертоги + константы) ---
H_NAMES = ["Дева","Вепрь","Щука","Лебедь","Змей","Ворон","Медведь","Бусел",
           "Волк","Лис","Тур","Лось","Финист","Конь","Орёл","Сварог"]
H_LIGHT     = [120,100,100,130, 90,100,100, 80, 90,100,100, 70,100,100, 90, 80]
H_DARK      = [ 90,100, 80,100,130,110,100,120,130,110,100,110,100,110,130,110]
H_SHADOW    = [100,100,100,100,130,110,100,110,130,120,100,110,110,100,100,120]
H_POTENTIAL = [110,130,100,100,100,100,110,100,100,100,120,100,100,115,100,110]
H_ACTIVITY  = [100,110,115,100,100,100,100,100,100,120,100,100,100,115,100,100]
H_POOL_REGEN= [ 10, 20, 10, 10,  5,  5, 15,  5,  5,  5, 20,  5,  5, 10,  5,  5]
H_MEMORY    = [100,100,110,110,100,120,100,100,100,100,100,100,100,100,100,120]
H_OMEN      = [100,100,100,110,100,100,100,120,100,100,100,100,120,100,110,130]

C_SHADOW_DIV = 60
C_SHADOW_DECAY_DIV = 1000
C_ASSEMBLY_DARK_RATE = 300
C_ASSEMBLY_LIGHT_DIV = 10000
C_ASSEMBLY_DECAY_DIV = 10000
C_POOL_REGEN = 10
C_CRISIS_DARK_DIV = 2

DAY = 5000
HEART = 625


def xorshift(state):
    x = (state & MASK64) or 1
    x ^= (x << 13) & MASK64
    x ^= x >> 7
    x ^= (x << 17) & MASK64
    return x


def fnv1a_int(v, h):
    for b in (v & MASK64).to_bytes(8, "little"):
        h ^= b
        h = (h * 0x100000001b3) & MASK64
    return h


def digest_v3(tick, pool, debt, memory, epoch, omen_residue, tt_v3, ch_global, night, agents):
    h = 0xcbf29ce484222325
    h = fnv1a_int(tick, h)
    h = fnv1a_int(pool, h)
    h = fnv1a_int(debt, h)
    h = fnv1a_int(memory, h)
    h = fnv1a_int(epoch, h)
    h = fnv1a_int(omen_residue, h)
    h = fnv1a_int(tt_v3, h)
    h = fnv1a_int(ch_global, h)
    h = fnv1a_int(night, h)
    for a in agents:
        h = fnv1a_int(a["potential"], h)
        h = fnv1a_int(a["activity"], h)
        h = fnv1a_int(a["shadow"], h)
        h = fnv1a_int(a["km_type"], h)
        h = fnv1a_int(a["light_mask"], h)
        h = fnv1a_int(a["sound_mask"], h)
        h = fnv1a_int(a["assembly_light"], h)
        h = fnv1a_int(a["assembly_dark"], h)
        h = fnv1a_int(a["soul_tier"], h)
        h = fnv1a_int(a["path"], h)
        h = fnv1a_int(a["contract_debt"], h)
    return "%016x" % h


def heart_of(tick):
    if tick <= DAY:
        return ((tick - 1) % DAY) // HEART, False
    return 8 + ((tick - 1 - DAY) % DAY) // HEART, True


def run_scene(seed, no_hearts, events):
    state = seed or 1
    agents = []
    for _ in range(N):
        state = xorshift(state)
        pot = 800_000 + (state % 200_000)
        km = state % 4
        lm, sm = V2_MASK[km]
        agents.append({
            "potential": pot, "activity": 0, "shadow": 0, "km_type": km,
            "light_mask": lm, "sound_mask": sm,
            "assembly_light": V2_INIT_L[km], "assembly_dark": V2_INIT_D[km],
            "soul_tier": 0, "path": 0, "contract_debt": 0,
        })
    pool, debt, memory = 900_000, 1_000_000, 900_000
    epoch = 0
    omen_residue = 0
    events_by_tick = {}
    for t, ev in events:
        events_by_tick.setdefault(t, []).append(ev)

    digests = []
    for tick in range(1, N_TICKS + 1):
        ch, night = heart_of(tick)
        if no_hearts:
            lm, dm, sm_h, pm, am, preg, mm, om = 100, 100, 100, 100, 100, 10, 100, 100
        else:
            lm, dm, sm_h, pm, am, preg, mm, om = (
                H_LIGHT[ch], H_DARK[ch], H_SHADOW[ch], H_POTENTIAL[ch],
                H_ACTIVITY[ch], H_POOL_REGEN[ch], H_MEMORY[ch], H_OMEN[ch],
            )

        for a in agents:
            a["potential"] = a["potential"] - a["potential"] * FORGET // SCALE + (ACTIVITY_BASE * pm) // 100
            a["activity"] = min(a["activity"] + (ACTIVITY_BASE * am) // 100, V2_ACTIVITY_CAP)
            sh_inc = a["activity"] // C_SHADOW_DIV
            sh_dec = a["shadow"] // C_SHADOW_DECAY_DIV
            sh_delta = ((sh_inc - sh_dec) * sm_h) // 100
            a["shadow"] = max(a["shadow"] + sh_delta, 0)

            km = a["km_type"]
            d_base = ((a["shadow"] * C_ASSEMBLY_DARK_RATE) // SCALE) * V2_KM_DARK[km] // 100
            d_gain = d_base * dm // 100
            d_decay = a["assembly_dark"] // C_ASSEMBLY_DECAY_DIV
            a["assembly_dark"] = min(max(a["assembly_dark"] + d_gain - d_decay, 0), SCALE)

            l_base = (a["potential"] // C_ASSEMBLY_LIGHT_DIV) * V2_KM_LIGHT[km] // 100
            l_gain = l_base * lm // 100
            l_decay = a["assembly_light"] // C_ASSEMBLY_DECAY_DIV
            a["assembly_light"] = min(max(a["assembly_light"] + l_gain - l_decay, 0), SCALE)

        pool = max(pool - GROWTH * DRAIN // SCALE * N, 100_000)
        pool = min(pool + C_POOL_REGEN + preg, SCALE)
        memory = memory - memory * FORGET // SCALE + mm // 100
        omen_residue = max(omen_residue - V2_OMEN_RESIDUE_DECAY, 0)

        for ev in events_by_tick.get(tick, []):
            if ev == "crisis":
                pool = 600_000
                memory = min(memory + CRISIS_INJECT, SCALE)
                bump = CRISIS_INJECT // N
                for a in agents:
                    a["potential"] = min(a["potential"] + bump, SCALE)
                    a["shadow"] //= 2
                    a["assembly_dark"] //= C_CRISIS_DARK_DIV
            elif ev == "epoch":
                epoch += 1
            elif ev == "omen":
                omen_residue = min(omen_residue + V2_OMEN_RESIDUE_GAIN, SCALE)
                for a in agents:
                    sees = (a["light_mask"] & OMEN_MASK_LIGHT) != 0 or (a["sound_mask"] & OMEN_MASK_SOUND) != 0
                    if not sees:
                        continue
                    km = a["km_type"]
                    if km == KM_R:
                        memory = min(memory + V2_OMEN_BUMP, SCALE)
                        a["assembly_light"] = min(a["assembly_light"] + V2_OMEN_BUMP, SCALE)
                    elif km == KM_MG:
                        a["assembly_dark"] = min(a["assembly_dark"] + V2_OMEN_BUMP, SCALE)
                        a["assembly_light"] = min(a["assembly_light"] + V2_OMEN_BUMP, SCALE)
                        a["shadow"] += V2_OMEN_SHADOW_INC
                    elif km == KM_U:
                        a["assembly_light"] = min(a["assembly_light"] + V2_OMEN_BUMP // 2, SCALE)
                        a["assembly_dark"] = min(a["assembly_dark"] + V2_OMEN_BUMP // 2, SCALE)

        for a in agents:
            m = max(a["assembly_light"], a["assembly_dark"])
            a["soul_tier"] = 0 if m < V2_SOUL_LOW else (1 if m < V2_SOUL_HIGH else 2)
            a["path"] = 1 if a["assembly_light"] > a["assembly_dark"] else (2 if a["assembly_dark"] > a["assembly_light"] else 0)

        sum_ld = sum(a["assembly_light"] + a["assembly_dark"] for a in agents)
        tt_v3 = sum_ld // (2 * N)

        d = digest_v3(tick, pool, debt, memory, epoch, omen_residue, tt_v3,
                      ch, 1 if night else 0, agents)
        digests.append(d)
    return digests


def build_scenes():
    omen_ticks = [(t, "omen") for t in range(5001, 9502, 500)]
    full = omen_ticks + [(5000, "crisis"), (10000, "epoch")]
    return {
        "L1": {"no_hearts": False, "events": full},
        "L2": {"no_hearts": False, "events": []},
        "L3": {"no_hearts": False, "events": [(5000, "crisis")]},
        "L4": {"no_hearts": False, "events": [(10000, "epoch")]},
        "L5": {"no_hearts": False, "events": omen_ticks},
        "L6": {"no_hearts": True, "events": full},
    }


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    golden_path = os.path.join(here, "golden_p4.json")
    scenes = build_scenes()
    computed = {name: run_scene(42, sc["no_hearts"], sc["events"]) for name, sc in scenes.items()}
    golden = {}
    if os.path.exists(golden_path):
        with open(golden_path) as f:
            golden = json.load(f)
        for name in golden:
            if name in scenes and golden[name] != computed[name]:
                print("FREEZE VIOLATION: сцена %s разошлась — запись запрещена" % name)
                return 3
    if "--write" in sys.argv:
        new = {name: d for name, d in computed.items() if name not in golden}
        merged = dict(golden); merged.update(new)
        with open(golden_path, "w") as f:
            json.dump(merged, f, indent=1)
        print("ЗАМОРОЗКА P4: добавлено сцен %d (всего %d)" % (len(new), len(merged)))
        return 0
    if not golden:
        print("ОШИБКА: golden_p4.json не найден — сначала: python3 lab/oracle_p4.py --write")
        return 2
    ok = True
    for name in sorted(golden):
        cur = computed.get(name)
        if cur is None:
            print("SKIP %s" % name); continue
        if cur != golden[name]:
            ok = False
            bad = [i + 1 for i, (a, b) in enumerate(zip(cur, golden[name])) if a != b]
            print("FAIL %s: первый расходящийся тик %s" % (name, bad[0] if bad else "?"))
    print("ORACLE OK (P4, сцен: %d)" % len(golden) if ok else "ORACLE FAIL (P4)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())