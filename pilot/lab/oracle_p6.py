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
v3.1 на M1-сцене с эталонной v3.1-таблицей
# из lab/oracle_p6_ref.py.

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
# ==== ПАРТ 2: движок тика v4 — события, Судья, барабан, вертикаль ====
# Оракул правки 68, шаг 2 (реконструкция частей 2-4 после обрыва коммита;
# якорь — вырождение в v3.1, внешний тест --degrade-check).
#
# Правила приёма P1-P11 (полный текст — docs/architecture_v4.md, разделы 4-6):
#   P1  полоса приёма: бит b маски open_mask = light_mask | sound_mask,
#       open_bit = 1 << b (канон v3.1: знамение = бит 1, значение 2; МТ слеп);
#   P2  резонанс: res = R[f][dom]; приём требует res >= accept_min_res (50);
#   P3  мера: eff = amplitude * res // 100 — принятая амплитуда; множители
#       Чертогов в события не входят (bump чистый, как в v3.1);
#   P4  полюс: свет (+1) -> drum_light/assembly_light; тьма (-1) ->
#       drum_dark/assembly_dark;
#   P5  вертикаль: heart/crown — якоря (heart_init/crown_init, пороги
#       heart_open_min/crown_open_min); connection: 0 = серый (judge_slot=0),
#       1 = обычная связь, 2 = одержим (possession > 0);
#   P6  ночная конвертация света: свет, не удержавший резонанс с тёмным
#       доминантом (res < accept_min_res, ночью): открытая полоса + открытое
#       сердце -> память (world.memory += eff); открытая полоса + закрытое
#       сердце -> тень и тёмный капитал (shadow += eff, dark += eff); слепой
#       (полоса закрыта) -> чистый осадок (residue += eff). Днём отвергнутый
#       свет -> осадок замысла (residue += eff);
#   P7  защита сердца: при heart < heart_open_min слив невозможен — потеря
#       ровно 0, побочных эффектов нет;
#   P8  барабан: принятый сигнал копится в drum_light/drum_dark, бит полосы
#       ставится в drum_mask; барабан переживает сброс (I15) — не затухает;
#   P9  осадок: agent.residue затухает на residue_decay за тик; possession —
#       на possession_decay; world.omen_residue — как в v3.1 (затухание через
#       канал меры);
#   P10 Судья: кризис разбирает только носителей слота (judge_slot != 0);
#       серый не отчитывается; на рубеже эпох осадок преготовленных
#       претворяется в память (world.memory += residue // 2, residue = 0);
#   P11 власть: possession растёт на power_possession_gain только при
#       connection == 1 (перенасыщенный/серый не впускает).
#
# circulation удалена как неканоническая: долговое списание — прерогатива
# юбилея (шаг 3), в частотном слое ей нет места.

CRISIS_INJECT = 150_000
CRISIS_POOL = 600_000
ACTIVITY_BASE = 5  # канон v3.1 (oracle_p5)
KM_MT, KM_R, KM_MG, KM_U = 0, 1, 2, 3
CLASS_POP, CLASS_ELITE, CLASS_PRIEST, CLASS_MAGE = 0, 1, 2, 3
AGENT_FIELDS_V31 = ('potential', 'activity', 'shadow', 'km_type', 'class',
                    'light_mask', 'sound_mask', 'assembly_light',
                    'assembly_dark', 'soul_tier', 'path', 'contract_debt')
AGENT_FIELDS_V4 = AGENT_FIELDS_V31 + ('heart', 'crown', 'possession',
                                      'residue', 'drum_mask', 'drum_light',
                                      'drum_dark', 'judge_slot')


def class_of(idx):
    m = idx % 10
    if m == 0:
        return CLASS_ELITE
    if m == 1:
        return CLASS_PRIEST
    if m == 2:
        return CLASS_MAGE
    return CLASS_POP


def heart_of(tick, tpm, day_ticks, heart_ticks):
    # канон v3.1: до полуцикла — свет, после — тьма; Чертог = тик // 625
    if tick <= day_ticks:
        return ((tick - 1) % day_ticks) // heart_ticks, False
    return 8 + ((tick - 1 - day_ticks) % day_ticks) // heart_ticks, True


def res_of(cfg, f, dom):
    return cfg['cosmo']['resonance'][f][dom]


def measure_mod(cfg, field, ch, dom):
    # канал меры (правка 68 §7): mod = hearts_X[ch] * R[field_freq(X)][dom] / 100
    res = res_of(cfg, cfg['cosmo']['field_freq'][field], dom)
    return cfg[field][ch] * res // 100


def open_bit(f):
    # P1: бит полосы
    return 1 << f


def open_mask_of(a):
    return a['light_mask'] | a['sound_mask']


class Engine:
    def __init__(self, cfg, scene, seed=42, n_agents=None):
        self.cfg = cfg
        self.cosmo = cfg['cosmo']
        self.events = scene.get('events', {})
        self.n = n_agents if n_agents is not None else scene.get('n', 100)
        self.ticks = scene.get('ticks', cfg['ticks_per_macrocycle'])
        self.dumps = {}
        self.event_log = []
        self.ch = 0
        self.night = False
        self.dom = 0
        x = seed or 1
        self.world = {'tick': 0, 'pool': cfg['init_pool'],
                      'debt': cfg['init_debt'], 'memory': cfg['init_memory'],
                      'epoch': 0, 'omen_residue': 0, 'thin_tension': 0}
        self.agents = []
        for i in range(self.n):
            x = xs_next(x)
            pot = cfg['init_pot_base'] + (x % cfg['init_pot_span'])
            km = x % 4
            cls = class_of(i)
            lm = cfg['km_light_mask'][km]
            sm = cfg['km_sound_mask'][km]
            if cls in (CLASS_PRIEST, CLASS_MAGE):
                lm |= cfg['priest_mage_extra_mask']
                sm |= cfg['priest_mage_extra_mask']
            a = {'potential': pot, 'activity': 0, 'shadow': 0,
                 'km_type': km, 'class': cls,
                 'light_mask': lm, 'sound_mask': sm,
                 'assembly_light': cfg['assembly_init_light'][km],
                 'assembly_dark': cfg['assembly_init_dark'][km],
                 'soul_tier': 0, 'path': 0, 'contract_debt': 0,
                 'heart': self.cosmo['heart_init'],
                 'crown': self.cosmo['crown_init'],
                 'possession': 0, 'residue': 0, 'drum_mask': 0,
                 'drum_light': 0, 'drum_dark': 0,
                 'judge_slot': self.cosmo['judge_slot_init']}
            self.agents.append(a)
        for idx, patch in (scene.get('agents') or {}).items():
            targets = self.agents if idx == 'ALL' else [self.agents[idx]]
            for a in targets:
                a.update(patch)

    def connection(self, a):
        # P5: вертикальная связь (производная)
        if a['judge_slot'] == 0:
            return 0
        return 2 if a['possession'] > 0 else 1

    def tick(self, t):
        cfg = self.cfg
        w = self.world
        w['tick'] = t
        self.ch, self.night = heart_of(t, cfg['ticks_per_macrocycle'],
                                       cfg['day_ticks'], cfg['heart_ticks'])
        self.dom = (self.cosmo['dominant_night'] if self.night
                    else self.cosmo['dominant_day'])[self.ch]
        hl = measure_mod(cfg, 'light', self.ch, self.dom)
        hd = measure_mod(cfg, 'dark', self.ch, self.dom)
        hs = measure_mod(cfg, 'shadow', self.ch, self.dom)
        hp = measure_mod(cfg, 'potential', self.ch, self.dom)
        ha = measure_mod(cfg, 'activity', self.ch, self.dom)
        hpr = measure_mod(cfg, 'pool_regen', self.ch, self.dom)
        hm = measure_mod(cfg, 'memory', self.ch, self.dom)
        FORGET = cfg['FORGET']
        GROWTH = cfg['GROWTH']
        DRAIN = cfg['DRAIN']
        AB = ACTIVITY_BASE
        SD = cfg['shadow_div']
        SDD = cfg['shadow_decay_div']
        ADR = cfg['assembly_dark_rate']
        ALD = cfg['assembly_light_div']
        ADEC = cfg['assembly_decay_div']
        CAP = cfg['activity_cap']
        res_decay = self.cosmo['residue_decay']
        pos_decay = self.cosmo['possession_decay']
        # --- фаза 1: per-agent динамика (канон v3.1 через канал меры) ---
        for a in self.agents:
            a['potential'] = (a['potential'] - a['potential'] * FORGET // SCALE
                              + AB * hp // 100)
            act_mult = cfg['elite_activity_mult'] if a['class'] == CLASS_ELITE else 100
            a['activity'] = min(a['activity'] + AB * ha // 100 * act_mult // 100, CAP)
            sh_dec_mult = cfg['mage_shadow_decay_mult'] if a['class'] == CLASS_MAGE else 100
            sh_inc = a['activity'] // SD
            sh_dec = (a['shadow'] // SDD) * sh_dec_mult // 100
            a['shadow'] = max(a['shadow'] + ((sh_inc - sh_dec) * hs) // 100, 0)
            d_mult = cfg['mage_dark_mult'] if a['class'] == CLASS_MAGE else 100
            d_base = ((a['shadow'] * ADR) // SCALE) * cfg['km_dark_mult'][a['km_type']] // 100
            d_gain = d_base * hd // 100 * d_mult // 100
            a['assembly_dark'] = min(max(a['assembly_dark'] + d_gain
                                         - a['assembly_dark'] // ADEC, 0), SCALE)
            l_mult = cfg['priest_light_mult'] if a['class'] == CLASS_PRIEST else 100
            l_base = (a['potential'] // ALD) * cfg['km_light_mult'][a['km_type']] // 100
            l_gain = l_base * hl // 100 * l_mult // 100
            a['assembly_light'] = min(max(a['assembly_light'] + l_gain
                                          - a['assembly_light'] // ADEC, 0), SCALE)
            a['residue'] = max(a['residue'] - res_decay, 0)
            a['possession'] = max(a['possession'] - pos_decay, 0)
        # --- фаза 2: мир ---
        w['pool'] = min(max(w['pool'] - GROWTH * DRAIN // SCALE * self.n, 100_000)
                        + cfg['pool_regen_const'] + hpr, SCALE)
        w['memory'] = w['memory'] - w['memory'] * FORGET // SCALE + hm // 100
        w['omen_residue'] = max(w['omen_residue']
                                - cfg['omen_residue_decay']
                                * res_of(cfg, cfg['cosmo']['field_freq']['omen'],
                                         self.dom) // 100, 0)
        # --- фаза 3: события ---
        for etype, params in self.events.get(t, []):
            self._run_event(etype, params)
        # --- фаза 4: душа/путь + натяжение ---
        lo = cfg['soul_tier_low']
        hi = cfg['soul_tier_high']
        for a in self.agents:
            m = max(a['assembly_light'], a['assembly_dark'])
            a['soul_tier'] = 0 if m < lo else (1 if m < hi else 2)
            a['path'] = (1 if a['assembly_light'] > a['assembly_dark']
                         else (2 if a['assembly_dark'] > a['assembly_light'] else 0))
        w['thin_tension'] = sum(a['assembly_light'] + a['assembly_dark']
                                for a in self.agents) // (2 * self.n)

    def _run_event(self, etype, params):
        if etype == 'crisis':
            self.ev_crisis()
        elif etype == 'epoch':
            self.ev_epoch()
        elif etype == 'omen':
            self.ev_omen(params or {})
        elif etype == 'seduce':
            self.ev_seduce(params or {})
        elif etype == 'drain':
            self.ev_drain(params)
        elif etype == 'power':
            self.ev_power(params)
        elif etype == 'patch':
            self.ev_patch(params)
        else:
            raise ValueError('unknown event: %s' % etype)

    def ev_crisis(self):
        cfg = self.cfg
        w = self.world
        w['pool'] = CRISIS_POOL
        w['memory'] = min(w['memory'] + CRISIS_INJECT, SCALE)
        bump = CRISIS_INJECT // self.n
        for a in self.agents:
            if a['judge_slot'] == 0:
                continue  # P10: серый не отчитывается перед Судьёй
            a['potential'] = min(a['potential'] + bump, SCALE)
            a['shadow'] //= 2
            a['assembly_dark'] //= cfg['crisis_dark_div']
        self.event_log.append(('crisis', w['tick'], None))

    def ev_epoch(self):
        w = self.world
        w['epoch'] += 1
        for a in self.agents:
            # P10: на рубеже эпох Судья претворяет осадок преготовленных
            if a['judge_slot'] != 0 and a['residue'] > 0:
                w['memory'] = min(w['memory'] + a['residue'] // 2, SCALE)
                a['residue'] = 0
        self.event_log.append(('epoch', w['tick'], None))

    def ev_omen(self, params):
        cfg = self.cfg
        cosmo = self.cosmo
        w = self.world
        f = params.get('freq', 1)
        ampl = params.get('amplitude', cfg['omen_bump'])
        res = res_of(cfg, f, self.dom)
        eff = ampl * res // 100  # P3: принятая амплитуда; bump чистый
        accepted = res >= cosmo['accept_min_res']
        bit = open_bit(f)
        # осадок знамения — событие мира, как в v3.1 (до per-agent приёма)
        w['omen_residue'] = min(w['omen_residue'] + cfg['omen_residue_gain'], SCALE)
        for a in self.agents:
            om = open_mask_of(a)
            if not accepted:
                if not (om & bit):
                    a['residue'] += eff  # слепой: чистый осадок
                elif self.night and a['heart'] >= cosmo['heart_open_min']:
                    w['memory'] = min(w['memory'] + eff, SCALE)  # память (P6)
                elif self.night:
                    a['shadow'] += eff  # свет тьмы: тень (P6, K4)
                    a['assembly_dark'] = min(a['assembly_dark'] + eff, SCALE)
                else:
                    a['residue'] += eff  # осадок замысла
                continue
            a['drum_mask'] |= bit  # P8: барабан
            if self.night:
                a['drum_dark'] += eff
            else:
                a['drum_light'] += eff
            km = a['km_type']
            if km == KM_R:
                bonus = cfg['priest_memory_bonus_pct'] if a['class'] == CLASS_PRIEST else 0
                m_bump = eff + eff * bonus // 100
                w['memory'] = min(w['memory'] + m_bump, SCALE)
                a['assembly_light'] = min(a['assembly_light'] + eff, SCALE)
            elif km == KM_MG:
                bonus = cfg['mage_omen_bump_pct'] if a['class'] == CLASS_MAGE else 0
                b = eff + eff * bonus // 100
                a['assembly_dark'] = min(a['assembly_dark'] + b, SCALE)
                a['assembly_light'] = min(a['assembly_light'] + b, SCALE)
                a['shadow'] += cfg['omen_shadow_inc']
            elif km == KM_U:
                a['assembly_light'] = min(a['assembly_light'] + eff // 2, SCALE)
                a['assembly_dark'] = min(a['assembly_dark'] + eff // 2, SCALE)
            # KM_MT: слеп — приёма нет (P1)
        self.event_log.append(('omen', w['tick'], eff))

    def ev_seduce(self, params):
        cfg = self.cfg
        cosmo = self.cosmo
        f = params.get('freq', 2)
        ampl = params.get('amplitude', 400_000)
        res = res_of(cfg, f, self.dom)
        eff = ampl * res // 100
        bit = open_bit(f)
        for a in self.agents:
            if res < cosmo['accept_min_res']:
                a['residue'] += ampl  # отвергнут: осадок замысла (весь сигнал)
                continue
            if not (open_mask_of(a) & bit):
                continue  # слепой приём не открывает
            a['drum_mask'] |= bit  # K2: принятый соблазн остаётся в барабане
            if self.night:
                a['drum_dark'] += eff
            else:
                a['drum_light'] += eff
        self.event_log.append(('seduce', self.world['tick'], eff))

    def ev_drain(self, params):
        cfg = self.cfg
        hunter = self.agents[params['hunter']]
        target = self.agents[params['target']]
        if target['heart'] >= self.cosmo['heart_open_min']:
            loss = min(target['potential'], cfg['drain_loss'])
            target['potential'] -= loss
            hunter['potential'] = min(hunter['potential']
                                      + loss * cfg['drain_gain_rate'] // SCALE, SCALE)
            target['contract_debt'] += cfg['contract_debt_inc']
            target['shadow'] += cfg['drain_shadow_inc']
        else:
            loss = 0  # P7: защита сердца (K3)
        self.event_log.append(('drain', self.world['tick'], loss))
        return loss

    def ev_power(self, params):
        a = self.agents[params['target']]
        ok = 0
        if self.connection(a) == 1:  # P11 (K5)
            a['possession'] = min(a['possession'] + self.cosmo['power_possession_gain'],
                                  SCALE)
            ok = 1
        self.event_log.append(('power', self.world['tick'], ok))
        return ok

    def ev_patch(self, params):
        # служебное событие сцен: правка полей агента на ходу (вертикаль)
        a = self.agents[params['agent']]
        a.update(params['fields'])
        self.event_log.append(('patch', self.world['tick'], None))


def _feed_int(h, v):
    # FNV-1a-64 по 8 байтам little-endian (канон дайджестов v3.1)
    return fnv1a64_feed(h, (v & M64).to_bytes(8, 'little'))


def digest_v4(tick, w, agents, ch, night):
    h = 0xcbf29ce484222325
    for v in (tick, w['pool'], w['debt'], w['memory'], w['epoch'],
              w['omen_residue'], w['thin_tension'], ch, 1 if night else 0):
        h = _feed_int(h, v)
    for a in agents:
        for k in AGENT_FIELDS_V4:
            h = _feed_int(h, a[k])
    return '%016x' % h


def run_scene(cfg, scene, seed=42, n_agents=None, checkpoints=()):
    eng = Engine(cfg, scene, seed=seed, n_agents=n_agents)
    digests = []
    for t in range(1, eng.ticks + 1):
        eng.tick(t)
        digests.append(digest_v4(t, eng.world, eng.agents, eng.ch, eng.night))
        if t in checkpoints:
            eng.dumps[t] = {'world': dict(eng.world),
                            'agents': [dict(a) for a in eng.agents]}
    return eng, digests
# ==== ПАРТ 3: сцены K0-K6 (генератор сцен) ====
# K0 - вырожденная сцена: канон M1 (кризис 5000, знамения 5001..9501 шаг 500,
#      эпоха 10000) на вырожденном космоконе; якорь вырождения (v3.1).
# K1 - ночной доминант тьмы: тёмный капитал растёт до крышки, свет падает.
# K2 - соблазн: днём R=30 < порога 50 -> осадок замысла; ночью принимается
#      и остаётся в барабане (drum_dark).
# K3 - слив: с открытым сердцем потеря ровно drain_loss, улов = потеря*0.7;
#      закрытое сердце - защита: потеря ровно 0 (P7).
# K4 - ночная конвертация света (P6): закрытое сердце - тень+тёмный капитал,
#      открытое - память (с потолком памяти 1M, как в каноне v3.1).
# K5 - власть: possession растёт только при connection=1 (P11); серый и
#      перенасыщенный не впускают.
# K6 - Судья: до кризиса серый и обычный идентичны (по полям v3.1); на
#      кризисе Судья разбирает только слотового (P10); на рубеже эпох
#      претворяет его осадок в память.

M1_EVENTS = {5000: [('crisis', None)]}
for _t in range(5001, 9502, 500):
    M1_EVENTS[_t] = [('omen', None)]
M1_EVENTS[10000] = [('epoch', None)]

SEDUCE_AMPL = 400_000   # амплитуда тёмного носителя класса 1 (кариер 4)

K_SCENES = {
    'K0': {'cosmo': 'DEGRADE', 'n': 100, 'ticks': 10000, 'events': M1_EVENTS},
    'K1': {'cosmo': 'K', 'n': 3, 'ticks': 10000, 'events': {}},
    'K2': {'cosmo': 'K', 'n': 1, 'ticks': 6000,
           'events': {20: [('seduce', None)], 5200: [('seduce', None)]},
           'agents': {0: {'km_type': 3, 'light_mask': 15, 'sound_mask': 15}}},
    'K3': {'cosmo': 'K', 'n': 2, 'ticks': 400,
           'events': {100: [('drain', {'hunter': 0, 'target': 1})],
                      200: [('patch', {'agent': 1, 'fields': {'heart': 0}})],
                      300: [('drain', {'hunter': 0, 'target': 1})]}},
    'K4': {'cosmo': 'K', 'n': 2, 'ticks': 5200,
           'events': {5100: [('omen', {'freq': 1, 'amplitude': 1_000_000})]},
           'agents': {0: {'heart': 0, 'km_type': 3, 'light_mask': 15,
                          'sound_mask': 15},
                      1: {'km_type': 3, 'light_mask': 15, 'sound_mask': 15}}},
    'K5': {'cosmo': 'K', 'n': 2, 'ticks': 300,
           'events': {100: [('power', {'target': 0})],
                      150: [('power', {'target': 1})],
                      200: [('power', {'target': 0})]},
           'agents': {1: {'judge_slot': 0}}},
    'K6': {'cosmo': 'K', 'n': 2, 'ticks': 6000,
           'events': {5000: [('crisis', None)],
                      5999: [('patch', {'agent': 0,
                                        'fields': {'residue': 100_000}})],
                      6000: [('epoch', None)]},
           'agents': {'ALL': {'potential': 800_000, 'km_type': 0, 'class': 0,
                              'light_mask': 15, 'sound_mask': 15,
                              'assembly_light': 400_000,
                              'assembly_dark': 300_000},
                      1: {'judge_slot': 0}}},
}

# тики снятия dump-ов для содержательных проверок
CHECKPOINTS = {sc: [] for sc in K_SCENES}
CHECKPOINTS['K0'] = [1, 2500, 5000, 9999, 10000]
CHECKPOINTS['K1'] = [4999, 10000]
CHECKPOINTS['K2'] = [20, 5200, 6000]
CHECKPOINTS['K3'] = [100, 300]
CHECKPOINTS['K4'] = [5099, 5100]
CHECKPOINTS['K5'] = [100, 150, 200]
CHECKPOINTS['K6'] = [4000, 4999, 5050, 5999, 6000]


def scene_by_name(name):
    if name not in K_SCENES:
        raise SystemExit('unknown scene: %s' % name)
    return name, K_SCENES[name]
# ==== ПАРТ 4: деградационный тест, содержательные K-проверки, эталон, CLI ====

# Референс v3.1: реплика канонического oracle_p5 (сцена M1, seed=42), сверена
# бит-в-бит с lab/golden_p5.json (10000/10000 дайджестов). Сняты dump-ы на
# тиках 1/2500/5000/9999/10000: w = [pool, debt, memory, epoch, omen_residue,
# thin_tension, ch, night]; a = дайджест агента (FNV-1a-64, seed FNV0, по 12
# полям v3.1 в порядке AGENT_FIELDS_V31).


from oracle_p6_ref import V31_REF

def _agent_digest31(a):
    h = 0xcbf29ce484222325
    for k in AGENT_FIELDS_V31:
        h = _feed_int(h, a[k])
    return '%016x' % h


def check_degrade(verbose=True):
    # Внешний якорь шага 2: v4 с вырожденным космоконом (R=100, единая полоса
    # 1, доминанты 1) == канон v3.1 бит-в-бит на M1 (сцена K0).
    cfg = build_cfg('DEGRADE')
    eng, digests = run_scene(cfg, K_SCENES['K0'],
                             checkpoints=tuple(CHECKPOINTS['K0']))
    ok = True
    for tick in (1, 2500, 5000, 9999, 10000):
        ref = V31_REF['ticks'][str(tick)]
        d = eng.dumps[tick]
        w = d['world']
        ch, night = heart_of(tick, cfg['ticks_per_macrocycle'],
                             cfg['day_ticks'], cfg['heart_ticks'])
        w_got = [w['pool'], w['debt'], w['memory'], w['epoch'],
                 w['omen_residue'], w['thin_tension'], ch, 1 if night else 0]
        if w_got != ref['w']:
            if verbose:
                print('DEGRADE FAIL: тик %d: мир %s != эталон %s'
                      % (tick, w_got, ref['w']))
            ok = False
            break
        for i, a in enumerate(d['agents']):
            got = _agent_digest31(a)
            if got != ref['a'][i]:
                if verbose:
                    print('DEGRADE FAIL: тик %d агент %d: %s != %s'
                          % (tick, i, got, ref['a'][i]))
                ok = False
                break
        if not ok:
            break
    if ok and verbose:
        print('DEGRADE OK: вырождение v4 -> v3.1 бит-в-бит на M1 '
              '(тики 1/2500/5000/9999/10000)')
    return ok


def check_scene(name, verbose=True):
    cfg = build_cfg(K_SCENES[name]['cosmo'])
    eng, digests = run_scene(cfg, K_SCENES[name],
                             checkpoints=tuple(CHECKPOINTS[name]))
    problems = []
    D = eng.dumps
    R_K = build_cfg('K')['cosmo']['resonance']
    if name == 'K1':
        for i, a in enumerate(D[10000]['agents']):
            if a['assembly_dark'] != SCALE:
                problems.append('K1: агент %d: тёмный капитал не вырос до крышки (%d)'
                                % (i, a['assembly_dark']))
            if a['assembly_light'] >= SCALE:
                problems.append('K1: агент %d: свет не упал (=%d)'
                                % (i, a['assembly_light']))
    elif name == 'K2':
        a = D[20]['agents'][0]
        if a['residue'] != SEDUCE_AMPL:
            problems.append('K2: днём соблазн не в осадок (residue=%d)' % a['residue'])
        if a['drum_dark'] != 0 or a['drum_mask'] != 0:
            problems.append('K2: днём соблазн попал в барабан')
        a = D[6000]['agents'][0]
        want = SEDUCE_AMPL * R_K[2][2] // 100
        if a['drum_dark'] != want:
            problems.append('K2: ночью соблазн не принят в барабан (%d != %d)'
                            % (a['drum_dark'], want))
        if not (a['drum_mask'] & 4):
            problems.append('K2: бит полосы 2 не поставлен в drum_mask')
        if a['residue'] != 0:
            problems.append('K2: осадок не истёк (%d)' % a['residue'])
    elif name == 'K3':
        losses = [v for (et, t, v) in eng.event_log if et == 'drain']
        if losses != [200000, 0]:
            problems.append('K3: потери слива %s != [200000, 0]' % losses)
        a = D[300]['agents'][1]
        if a['contract_debt'] != 50000:
            problems.append('K3: у сердца открытого долг %d != 50000'
                            % a['contract_debt'])
        if losses and losses[0] * build_cfg('K')['drain_gain_rate'] // SCALE != 140000:
            problems.append('K3: улов ловца не 0.7 от потери')
    elif name == 'K4':
        a0 = D[5100]['agents'][0]
        a0p = D[5099]['agents'][0]
        w1 = D[5100]['world']
        w0 = D[5099]['world']
        eff = 1_000_000 * R_K[1][2] // 100
        ds = a0['shadow'] - a0p['shadow']
        dd = a0['assembly_dark'] - a0p['assembly_dark']
        if ds < eff * 3 // 4:
            problems.append('K4: закрытое сердце: тень не выросла (delta=%d)' % ds)
        if dd < eff * 3 // 4:
            problems.append('K4: закрытое сердце: тёмный капитал не вырос (delta=%d)' % dd)
        # точная арифметика: фаза 2 ночью при R[1][2]=30 даёт hm_eff//100 = 0
        m0 = w0['memory']
        pred = min(m0 - m0 * 20 // SCALE + eff, SCALE)  # потолок памяти 1M (канон)
        if w1['memory'] != pred:
            problems.append('K4: память: %d != ожидание %d (потолок/конвертация)'
                            % (w1['memory'], pred))
    elif name == 'K5':
        p0 = D[100]['agents'][0]['possession']
        p0b = D[200]['agents'][0]['possession']
        p1 = D[150]['agents'][1]['possession']
        if p0 != 300000:
            problems.append('K5: обычная связь: власть не принята (possession=%d)' % p0)
        if p1 != 0:
            problems.append('K5: серый впустил власть (possession=%d)' % p1)
        if p0b >= p0:
            problems.append('K5: перенасыщенный впустил власть (%d -> %d)' % (p0, p0b))
    elif name == 'K6':
        F31 = AGENT_FIELDS_V31
        pre_ok = True
        for t in (4000, 4999):
            x = tuple(D[t]['agents'][0][k] for k in F31)
            y = tuple(D[t]['agents'][1][k] for k in F31)
            if x != y:
                pre_ok = False
                problems.append('K6: до кризиса агенты уже различны (тик %d)' % t)
        if pre_ok:
            x = tuple(D[5050]['agents'][0][k] for k in F31)
            y = tuple(D[5050]['agents'][1][k] for k in F31)
            if x == y:
                problems.append('K6: Судья не сработал на кризисе')
        a0 = D[6000]['agents'][0]
        if a0['residue'] != 0:
            problems.append('K6: осадок слотового не претворён на эпохе (%d)' % a0['residue'])
        dm = D[6000]['world']['memory'] - D[5999]['world']['memory']
        if dm <= 40000:
            problems.append('K6: претворение осадка не заметно в памяти (delta=%d)' % dm)
    if problems:
        if verbose:
            for p in problems:
                print(p)
        return False
    if verbose:
        print('CHECK OK: %s — содержательные проверки' % name)
    return True


def load_golden(path):
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)


def write_golden(path, names):
    if os.path.exists(path):
        # freeze-guard: эталон заморожен — перезапись запрещена (канон p2-p5)
        print('FREEZE: %s уже существует; замена запрещена (freeze-guard)' % path)
        sys.exit(3)
    out = {'meta': {'oracle': 'p6', 'step': 2, 'seed': 42,
                    'note': 'частотный слой v4: сцены K0-K6 (правка 68)'},
           'scenes': {}}
    for name in names:
        cfg = build_cfg(K_SCENES[name]['cosmo'])
        eng, digests = run_scene(cfg, K_SCENES[name], checkpoints=())
        out['scenes'][name] = digests
    with open(path, 'w') as f:
        json.dump(out, f)
    print('GOLDEN: заморожено %s (%d сцен)' % (path, len(out['scenes'])))


def main(argv=None):
    ap = argparse.ArgumentParser(
        description='Оракул правки 68, шаг 2: частотный слой Нави (сцены K0-K6)')
    ap.add_argument('--scene')
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--golden', default='golden_p6.json')
    ap.add_argument('--write-golden', action='store_true')
    ap.add_argument('--degrade-check', action='store_true', dest='degrade_check')
    ap.add_argument('--kcheck', action='store_true')
    ap.add_argument('--dump-tick', type=int)
    ap.add_argument('--seed', type=int, default=42)
    ap.add_argument('--n', type=int, default=None)
    args = ap.parse_args(argv)
    if args.degrade_check:
        ok = check_degrade()
        if not ok:
            sys.exit(1)
        if not (args.scene or args.all):
            return
    if args.kcheck:
        names2 = (list(K_SCENES) if args.all
                  else ([args.scene] if args.scene else list(K_SCENES)))
        ok2 = True
        for nm in names2:
            if nm == 'K0':
                ok2 = check_degrade() and ok2
            else:
                ok2 = check_scene(nm) and ok2
        if not ok2:
            sys.exit(1)
        return
    if args.write_golden:
        if not (args.all or args.scene):
            print('уточни: --all или --scene Kx')
            sys.exit(2)
        write_golden(args.golden, list(K_SCENES) if args.all else [args.scene])
        return
    if not args.scene and not args.all:
        ap.print_help()
        return
    names = list(K_SCENES) if args.all else [args.scene]
    if args.check:
        golden = load_golden(args.golden)
        if golden is None:
            print('эталон %s не найден; сначала --write-golden' % args.golden)
            sys.exit(2)
    fail = False
    for name in names:
        cfg = build_cfg(K_SCENES[name]['cosmo'])
        eng, digests = run_scene(cfg, K_SCENES[name], seed=args.seed,
                                 n_agents=args.n,
                                 checkpoints=tuple(CHECKPOINTS[name]))
        if args.dump_tick is not None and args.dump_tick in eng.dumps:
            d = eng.dumps[args.dump_tick]
            print('DUMP %s тик %d:' % (name, args.dump_tick))
            print('  world: %s' % (d['world'],))
            for i, a in enumerate(d['agents']):
                print('  агент %d: %s' % (i, a))
        if args.check:
            want = golden['scenes'][name]
            if digests == want:
                print('ORACLE OK: сцена %s (%d тиков) — дайджесты бит-в-бит'
                      % (name, len(digests)))
            else:
                print('ORACLE FAIL: сцена %s: длина %d != эталон %d'
                      % (name, len(digests), len(want)))
                for i, (g, w2) in enumerate(zip(digests, want)):
                    if g != w2:
                        print('  первый расход: тик %d: %s != %s' % (i + 1, g, w2))
                        break
                fail = True
    if fail:
        sys.exit(1)


if __name__ == '__main__':
    main()
