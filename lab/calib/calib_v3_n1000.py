# -*- coding: utf-8 -*-
# КАЛИБРОВКА v3 / v3.1 на N=1000 (только анализ, НЕ эталон, НЕ в репозиторий).
#
# Цель:
#   1) Проверить устойчивость средних по популяции (light/dark/shadow/TT)
#      при N=1000 по сравнению с N=100.
#   2) Посмотреть распределение tier/path при большем населении
#      (пороги 700k/900k могут «плыть», если кривая другая).
#   3) Сравнить v3 (без классов) и v3.1 (с классами: элита/жрец/маг/народ).
#
# Что не делаем:
#   - не пишем golden, не коммитим, не трогаем репозиторий;
#   - формулы — те же, что в macrocycle.rs (v3) и macrocycle_v31.rs (v3.1).
#
# Запуск:
#   python3 /tmp/calib_v3_n1000.py            # N=1000, оба варианта
#   python3 /tmp/calib_v3_n1000.py 2000       # N=2000
#   python3 /tmp/calib_v3_n1000.py 1000 v3    # только v3
#   python3 /tmp/calib_v3_n1000.py 1000 v31   # только v3.1

import sys

SCALE = 10**6
N_TICKS = 10000
FORGET = 20; GROWTH = 30; DRAIN = 2; ACTIVITY_BASE = 5
CRISIS_INJECT = 150_000
MASK64 = (1 << 64) - 1

KM_MT, KM_R, KM_MG, KM_U = 0, 1, 2, 3
CLASS_POP, CLASS_ELITE, CLASS_PRIEST, CLASS_MAGE = 0, 1, 2, 3

# --- v2 (для инициализации агентов и событий) ---
V2_ACTIVITY_CAP = SCALE
V2_OMEN_RESIDUE_GAIN = 50_000; V2_OMEN_RESIDUE_DECAY = 500
V2_OMEN_BUMP = 1_000; V2_OMEN_SHADOW_INC = 500
V2_SOUL_LOW = 700_000; V2_SOUL_HIGH = 900_000
V2_KM_DARK = {KM_MT: 50, KM_R: 80, KM_MG: 130, KM_U: 100}
V2_KM_LIGHT = {KM_MT: 100, KM_R: 130, KM_MG: 100, KM_U: 100}
V2_INIT_L = {KM_MT: 200_000, KM_R: 500_000, KM_MG: 300_000, KM_U: 400_000}
V2_INIT_D = {KM_MT: 100_000, KM_R: 200_000, KM_MG: 400_000, KM_U: 300_000}
V2_MASK = {KM_MT: (1, 1), KM_R: (3, 1), KM_MG: (15, 7), KM_U: (15, 15)}
OMEN_MASK_LIGHT = 2; OMEN_MASK_SOUND = 2

# --- v3 (Чертоги + константы B1) ---
H_LIGHT     = [120,100,100,130, 90,100,100, 80, 90,100,100, 70,100,100, 90, 80]
H_DARK      = [ 90,100, 80,100,130,110,100,120,130,110,100,110,100,110,130,110]
H_SHADOW    = [100,100,100,100,130,110,100,110,130,120,100,110,110,100,100,120]
H_POTENTIAL = [110,130,100,100,100,100,110,100,100,100,120,100,100,115,100,110]
H_ACTIVITY  = [100,110,115,100,100,100,100,100,100,120,100,100,100,115,100,100]
H_POOL_REGEN= [ 10, 20, 10, 10,  5,  5, 15,  5,  5,  5, 20,  5,  5, 10,  5,  5]
H_MEMORY    = [100,100,110,110,100,120,100,100,100,100,100,100,100,100,100,120]
C_SHADOW_DIV = 60; C_SHADOW_DECAY_DIV = 1000
C_ASSEMBLY_DARK_RATE = 300; C_ASSEMBLY_LIGHT_DIV = 10000
C_ASSEMBLY_DECAY_DIV = 10000; C_POOL_REGEN = 10; C_CRISIS_DARK_DIV = 2
DAY = 5000; HEART = 625

# --- v3.1 (NPC-классы) ---
CL_ELITE_ACTIVITY = 130; CL_PRIEST_LIGHT = 130
CL_MAGE_DARK = 130; CL_MAGE_SHADOW_DECAY = 130
CL_PRIEST_MEMORY_BONUS = 50; CL_MAGE_OMEN_BUMP = 50
CL_EXTRA_LIGHT = 2; CL_EXTRA_SOUND = 2

# --- события (как в M1 / L1) ---
OMEN_TICKS = list(range(5001, 9502, 500))
CRISIS_TICK = 5000
EPOCH_TICK = 10000


def class_of(idx):
    m = idx % 10
    if m == 0: return CLASS_ELITE
    if m == 1: return CLASS_PRIEST
    if m == 2: return CLASS_MAGE
    return CLASS_POP


def xs(state):
    x = (state & MASK64) or 1
    x ^= (x << 13) & MASK64
    x ^= x >> 7
    x ^= (x << 17) & MASK64
    return x


def heart_of(tick):
    if tick <= DAY:
        return ((tick - 1) % DAY) // HEART
    return 8 + ((tick - 1 - DAY) % DAY) // HEART


def run(seed, N, with_classes):
    """Прогон 10000 тиков. Возвращает таблицу по тикам 1000..10000.
    with_classes=False → v3 baseline (без классов).
    with_classes=True  → v3.1 (с классами).
    """
    # Инициализация: 1000 вызовов xorshift — те же, что в thin/macrocycle.
    state = seed or 1
    A = []  # плоские массивы вместо dict — быстрее
    for idx in range(N):
        state = xs(state)
        pot = 800_000 + (state % 200_000)
        km = state % 4
        cls = class_of(idx) if with_classes else CLASS_POP
        lm, sm = V2_MASK[km]
        if with_classes and cls in (CLASS_PRIEST, CLASS_MAGE):
            lm |= CL_EXTRA_LIGHT
            sm |= CL_EXTRA_SOUND
        A.append({
            "pot": pot, "act": 0, "sh": 0,
            "km": km, "cls": cls,
            "lm": lm, "sm": sm,
            "al": V2_INIT_L[km], "ad": V2_INIT_D[km],
            "tier": 0, "path": 0,
        })

    pool = 900_000
    memory = 900_000
    omen_residue = 0
    epoch = 0

    out = []
    for tick in range(1, N_TICKS + 1):
        ch = heart_of(tick)
        hl, hd, hs = H_LIGHT[ch], H_DARK[ch], H_SHADOW[ch]
        hp, ha = H_POTENTIAL[ch], H_ACTIVITY[ch]
        hpr, hm = H_POOL_REGEN[ch], H_MEMORY[ch]

        # Фаза 1: агенты
        for a in A:
            am = CL_ELITE_ACTIVITY if (with_classes and a["cls"] == CLASS_ELITE) else 100
            a["pot"] = a["pot"] - a["pot"] * FORGET // SCALE + (ACTIVITY_BASE * hp) // 100
            a["act"] = min(a["act"] + (ACTIVITY_BASE * ha) // 100 * am // 100, V2_ACTIVITY_CAP)

            sm_dec = CL_MAGE_SHADOW_DECAY if (with_classes and a["cls"] == CLASS_MAGE) else 100
            sh_inc = a["act"] // C_SHADOW_DIV
            sh_dec = (a["sh"] // C_SHADOW_DECAY_DIV) * sm_dec // 100
            sh_delta = ((sh_inc - sh_dec) * hs) // 100
            a["sh"] = max(a["sh"] + sh_delta, 0)

            dm_cl = CL_MAGE_DARK if (with_classes and a["cls"] == CLASS_MAGE) else 100
            d_base = ((a["sh"] * C_ASSEMBLY_DARK_RATE) // SCALE) * V2_KM_DARK[a["km"]] // 100
            d_gain = d_base * hd // 100 * dm_cl // 100
            d_decay = a["ad"] // C_ASSEMBLY_DECAY_DIV
            a["ad"] = min(max(a["ad"] + d_gain - d_decay, 0), SCALE)

            lm_cl = CL_PRIEST_LIGHT if (with_classes and a["cls"] == CLASS_PRIEST) else 100
            l_base = (a["pot"] // C_ASSEMBLY_LIGHT_DIV) * V2_KM_LIGHT[a["km"]] // 100
            l_gain = l_base * hl // 100 * lm_cl // 100
            l_decay = a["al"] // C_ASSEMBLY_DECAY_DIV
            a["al"] = min(max(a["al"] + l_gain - l_decay, 0), SCALE)

        # Фаза 2: мир
        pool = max(pool - GROWTH * DRAIN // SCALE * N, 100_000)
        pool = min(pool + C_POOL_REGEN + hpr, SCALE)
        memory = memory - memory * FORGET // SCALE + hm // 100
        omen_residue = max(omen_residue - V2_OMEN_RESIDUE_DECAY, 0)

        # Фаза 3: события
        if tick == CRISIS_TICK:
            pool = 600_000
            memory = min(memory + CRISIS_INJECT, SCALE)
            bump = CRISIS_INJECT // N
            for a in A:
                a["pot"] = min(a["pot"] + bump, SCALE)
                a["sh"] //= 2
                a["ad"] //= C_CRISIS_DARK_DIV
        if tick in OMEN_TICKS:
            omen_residue = min(omen_residue + V2_OMEN_RESIDUE_GAIN, SCALE)
            for a in A:
                if (a["lm"] & OMEN_MASK_LIGHT) == 0 and (a["sm"] & OMEN_MASK_SOUND) == 0:
                    continue
                km = a["km"]
                if km == KM_R:
                    bonus = CL_PRIEST_MEMORY_BONUS if (with_classes and a["cls"] == CLASS_PRIEST) else 0
                    m_bump = V2_OMEN_BUMP + V2_OMEN_BUMP * bonus // 100
                    memory = min(memory + m_bump, SCALE)
                    a["al"] = min(a["al"] + V2_OMEN_BUMP, SCALE)
                elif km == KM_MG:
                    bonus = CL_MAGE_OMEN_BUMP if (with_classes and a["cls"] == CLASS_MAGE) else 0
                    b = V2_OMEN_BUMP + V2_OMEN_BUMP * bonus // 100
                    a["ad"] = min(a["ad"] + b, SCALE)
                    a["al"] = min(a["al"] + b, SCALE)
                    a["sh"] += V2_OMEN_SHADOW_INC
                elif km == KM_U:
                    a["al"] = min(a["al"] + V2_OMEN_BUMP // 2, SCALE)
                    a["ad"] = min(a["ad"] + V2_OMEN_BUMP // 2, SCALE)
        if tick == EPOCH_TICK:
            epoch += 1

        # Фаза 4: производные
        for a in A:
            m = max(a["al"], a["ad"])
            a["tier"] = 0 if m < V2_SOUL_LOW else (1 if m < V2_SOUL_HIGH else 2)
            if a["al"] > a["ad"]: a["path"] = 1
            elif a["ad"] > a["al"]: a["path"] = 2
            else: a["path"] = 0

        # Точка замера — каждые 1000 тиков
        if tick % 1000 == 0:
            sum_l = sum(a["al"] for a in A)
            sum_d = sum(a["ad"] for a in A)
            sum_sh = sum(a["sh"] for a in A)
            sum_p = sum(a["pot"] for a in A)
            sum_a = sum(a["act"] for a in A)
            min_l = min(a["al"] for a in A); max_l = max(a["al"] for a in A)
            min_d = min(a["ad"] for a in A); max_d = max(a["ad"] for a in A)
            tier = [0, 0, 0]; path = [0, 0, 0]; km_c = [0, 0, 0, 0]
            for a in A:
                tier[a["tier"]] += 1
                path[a["path"]] += 1
                km_c[a["km"]] += 1
            tt = (sum_l + sum_d) // (2 * N)
            out.append({
                "tick": tick, "ch": ch,
                "l": sum_l // N, "d": sum_d // N,
                "sh": sum_sh // N, "p": sum_p // N, "a": sum_a // N,
                "tt": tt, "pool": pool, "mem": memory,
                "tier": tier, "path": path, "km": km_c,
                "min_l": min_l, "max_l": max_l,
                "min_d": min_d, "max_d": max_d,
                "ep": epoch,
            })
    return out


def fmt(r, N):
    t, p = r["tier"], r["path"]
    k = r["km"]
    return (f"t={r['tick']:5d} ch={r['ch']:2d} | "
            f"L={r['l']:7d} D={r['d']:7d} sh={r['sh']:8d} "
            f"p={r['p']:6d} a={r['a']:6d} TT={r['tt']:6d} | "
            f"pool={r['pool']:6d} mem={r['mem']:6d} | "
            f"tier={t} path={p} | "
            f"L[{r['min_l']}..{r['max_l']}] D[{r['min_d']}..{r['max_d']}] | ep={r['ep']}")


def main():
    N = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    mode = sys.argv[2] if len(sys.argv) > 2 else "both"

    if mode in ("both", "v3"):
        print(f"\n===== v3 baseline (без классов), N={N}, seed=42 =====")
        for r in run(42, N, with_classes=False):
            print(fmt(r, N))

    if mode in ("both", "v31"):
        print(f"\n===== v3.1 (с NPC-классами), N={N}, seed=42 =====")
        for r in run(42, N, with_classes=True):
            print(fmt(r, N))


if __name__ == "__main__":
    main()