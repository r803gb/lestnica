# -*- coding: utf-8 -*-
"""Оракул правки 68, шаг 2: частотный слой Нави (сцены K0–K6).

Правка 68 §15: реализация частотного слоя в оракуле; сцены K0–K6; эталон
golden_p6.json (freeze-guard). Оракул самодостаточен (канон oracle_p2..p5).

Частотный слой (модель шага 2):
  - реестр частот: freq_id u8, 16 полос; таблица резонансов R[16][16] —
    lookup целых процентов (I9); R=100 — тождество (вырождение в v3.1);
  - сигнал: (freq_id, амплитуда M, полярность V ±1, адресат);
  - broadcast — базовая операция: знамение, соблазн, слив, власть;
  - доминант фазы: конфиг Прави (I10); ночью доминант у тьмы;
  - держатели цикла модулируют множители фаз: mod = hearts_X[ch] *
    R[field_freq(X)][dom] / 100 — канал меры (правка 68 §7);
  - вертикаль: heart/crown (якоря), connection 0/1/2, possession;
  - барабан: drum_mask u16 + капиталы drum_light/drum_dark (I15 — переживает сброс);
  - осадок: world.omen_residue (как в v3) + agent.residue (осадок замысла);
  - серые: judge_slot=0 — слот Судьи отсутствует.

Правила приёма P1–P11: см. docs/architecture_v4.md, разделы 4–6.

Вырождение (условие правки 68 §10): все частоты в полосе 1, R=100 → механика
сводится к v3.1. Деградационный тест: --degrade-check сверяет dump полей
v3.1 на M1-сцене с эталонной v3.1-таблицей (встроенной в этот файл).

Запуск:
  python3 lab/oracle_p6.py --scene K0 --check --golden golden_p6.json
  python3 lab/oracle_p6.py --all --write-golden golden_p6.json   # заморозка
  python3 lab/oracle_p6.py --degrade-check                       # тест вырождения
"""

import argparse
import json
import os
import sys

SCALE = 1000000
I64_MAX = (1 << 63) - 1
M64 = (1 << 64) - 1
N_FREQ = 16
HEART_SLOT = 13
CROWN_SLOT = 15


class OracleError(Exception):
    pass


def div_euclid(a, b):
    q, r = divmod(a, abs(b))
    return q if b > 0 else -q


def xs_next(x):
    x ^= (x << 13) & M64
    x ^= x >> 7
    x ^= (x << 17) & M64
    return x & M64


def fnv1a64_feed(h, data):
    for b in data:
        h ^= b
        h = (h * 0x100000001b3) & M64
    return h


# ------------------------------ конфиг --------------------------------------

# v3.1-база: канон configs/tick.json (репо r803gb/lestnica, схема v2).
BASE = {
    "FORGET": 20, "GROWTH": 30, "DRAIN": 2,
    "init_pool": 900000, "init_debt": 1000000, "init_memory": 900000,
    "init_pot_base": 800000, "init_pot_span": 200000,
    "activity_cap": 1000000, "shadow_div": 60, "shadow_decay_div": 1000,
    "assembly_dark_rate": 300, "assembly_light_div": 10000,
    "assembly_decay_div": 10000, "pool_regen_const": 10, "crisis_dark_div": 2,
    "km_dark_mult": [50, 80, 130, 100], "km_light_mult": [100, 130, 100, 100],
    "assembly_init_light": [200000, 500000, 300000, 400000],
    "assembly_init_dark": [100000, 200000, 400000, 300000],
    "km_light_mask": [1, 3, 15, 15], "km_sound_mask": [1, 1, 7, 15],
    "soul_tier_low": 700000, "soul_tier_high": 900000,
    "omen_residue_gain": 50000, "omen_residue_decay": 500,
    "omen_bump": 1000, "omen_shadow_inc": 500,
    "omen_mask_light": 2, "omen_mask_sound": 2,
    "drain_loss": 200000, "drain_gain_rate": 700000,
    "contract_debt_inc": 50000, "drain_shadow_inc": 5000,
    "priest_mage_extra_mask": 2,
    # классы v3.1 (канон configs/tick.json npc_classes; действует в v3.1 и v4)
    "elite_activity_mult": 130, "priest_light_mult": 130,
    "mage_dark_mult": 130, "mage_shadow_decay_mult": 130,
    "priest_memory_bonus_pct": 50, "mage_omen_bump_pct": 50,
}
HEART_NAMES = ("light", "dark", "shadow", "potential", "activity",
               "pool_regen", "memory", "omen")
HEARTS_V3 = {  # канон configs/tick.json v3_macrocycle
    "light": [120, 100, 100, 130, 90, 100, 100, 80, 90, 100, 100, 70, 100, 100, 90, 80],
    "dark": [90, 100, 80, 100, 130, 110, 100, 120, 130, 110, 100, 110, 100, 110, 130, 110],
    "shadow": [100, 100, 100, 100, 130, 110, 100, 110, 130, 120, 100, 110, 110, 100, 100, 120],
    "potential": [110, 130, 100, 100, 100, 100, 110, 100, 100, 100, 120, 100, 100, 115, 100, 110],
    "activity": [100, 110, 115, 100, 100, 100, 100, 100, 100, 120, 100, 100, 100, 115, 100, 100],
    "pool_regen": [10, 20, 10, 10, 5, 5, 15, 5, 5, 5, 20, 5, 5, 10, 5, 5],
    "memory": [100, 100, 110, 110, 100, 120, 100, 100, 100, 100, 100, 100, 100, 100, 100, 120],
    "omen": [100, 100, 100, 110, 100, 100, 100, 120, 100, 100, 100, 100, 120, 100, 110, 130],
}
CLS_NEUTRAL = {"elite_activity_mult": 100, "priest_light_mult": 100,
               "mage_dark_mult": 100, "mage_shadow_decay_mult": 100,
               "priest_memory_bonus_pct": 0, "mage_omen_bump_pct": 0}
CLS_PARAM_CLASS = {"elite_activity_mult": 1, "priest_light_mult": 2,
                   "mage_dark_mult": 3, "mage_shadow_decay_mult": 3,
                   "priest_memory_bonus_pct": 2, "mage_omen_bump_pct": 3}

# вырожденная R-таблица: все 100 (условие правки 68 §10);
# единый бин вырождения — полоса 1 (канон v3.1: маски знамения = бит 1)
DEGENERATE_R = [[100] * 16 for _ in range(16)]


def _degenerate_cosmo():
    return {
        "n_freq": 16,
        "resonance": DEGENERATE_R,
        "dominant_day": [1] * 16,
        "dominant_night": [1] * 16,
        "field_freq": {n: 1 for n in HEART_NAMES},
        "km_freq": [1, 1, 1, 1],
        "heart_freq": 1,
        "accept_min_res": 50,
        "heart_open_min": 1, "crown_open_min": 1,
        "heart_init": SCALE, "crown_init": SCALE,
        "residue_decay": 300,
        "possession_decay": 200,
        "power_possession_gain": 300000,
        "judge_slot_init": 1,
        "judge_mode": 0,
        "carriers": [],
    }


def _k_cosmo():
    """Живой частотный конфиг K-сцен: свет=1, тьма=2, база=0."""
    R = [[0] * 16 for _ in range(16)]
    for a in range(16):
        for b in range(16):
            if a == b:
                R[a][b] = 130
            elif a == 0 or b == 0:
                R[a][b] = 100
            elif a % 2 != b % 2:
                R[a][b] = 60
            elif a == 1 and b == 2:
                R[a][b] = 30
            else:
                R[a][b] = 110
    R[1][2] = 30
    R[2][1] = 30
    return {
        "n_freq": 16,
        "resonance": R,
        # доминанты по Чертогам: днём свет (1), ночью тьма (2) — конфиг Прави (I10)
        "dominant_day": [1] * 16,
        "dominant_night": [2] * 16,
        # частота поля = частота держателя его полюса (канал меры, §7-1)
        "field_freq": {"light": 1, "potential": 1, "memory": 1, "activity": 0,
                       "shadow": 2, "dark": 2, "pool_regen": 2, "omen": 2},
        "km_freq": [0, 1, 2, 0],  # МТ база, Р свет, МГ тьма, У база
        "heart_freq": 1,          # сердечный канал — световая частота вверх
        "accept_min_res": 50,
        "heart_open_min": 1, "crown_open_min": 1,
        "heart_init": SCALE, "crown_init": SCALE,
        "residue_decay": 300,
        "possession_decay": 200,
        "power_possession_gain": 300000,
        "judge_slot_init": 1,
        "judge_mode": 1,
        # носители: 2 полюса × 3 класса (§7); powers — маска каналов влияния
        "carriers": [
            {"id": 0, "pole": 1, "klass": 0, "freq": 1, "amplitude": 500000, "powers": 65535},
            {"id": 1, "pole": 1, "klass": 1, "freq": 1, "amplitude": 400000, "powers": 65535},
            {"id": 2, "pole": 1, "klass": 2, "freq": 1, "amplitude": 300000, "powers": 65535},
            {"id": 3, "pole": -1, "klass": 0, "freq": 2, "amplitude": 500000, "powers": 65535},
            {"id": 4, "pole": -1, "klass": 1, "freq": 2, "amplitude": 400000, "powers": 65535},
            {"id": 5, "pole": -1, "klass": 2, "freq": 2, "amplitude": 300000, "powers": 65535},
        ],
    }


def build_cfg(scenario):
    cfg = dict(BASE)
    cfg.update(HEARTS_V3)
    cfg["ticks_per_macrocycle"] = 10000
    cfg["day_ticks"] = 5000
    cfg["heart_ticks"] = 625
    cosmo = _degenerate_cosmo() if scenario == "DEGRADE" else _k_cosmo()
    cfg["cosmo"] = cosmo
    return cfg

# __PART2__
