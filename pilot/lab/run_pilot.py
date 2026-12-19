# -*- coding: utf-8 -*-
"""Пилот DSL «Лестница» — каркас тика (правка 68, шаг 1).

Каркас: RNG xorshift64, порядок фаз 0–5 (фиксирован, правка 63), дайджест
FNV-1a-64, инициализация, планирование событий, загрузка пака с валидацией
на загрузке (ошибка формулы → пак не загружается). ВСЕ формулы — в паковом
DSL (packs/minin.json); в каркасе формул нет (I5).

Эталоны: golden_p3.json (v2, S6–S15), golden_p4.json (v3, L1–L6),
golden_p5.json (v3.1, M1–M4). Сверка бит-в-бит — назначение пилота.

Запуск (из корня репозитория):
  python3 lab/run_pilot.py --mode v2 --scene S6            # дайджесты сцены
  python3 lab/run_pilot.py --mode v2 --scene S6 --dump-tick 50
  python3 lab/run_pilot.py --mode v31 --scene M1 --check --goldendir golden --golden golden_p5.json
  python3 lab/run_pilot.py --mode v2 --scene S6 --write-golden out_p3_mine.json
"""

import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from dsl_eval import (DSLError, SCALE, M64, I64_MAX, parse_expr, eval_node,  # noqa: E402
                      NatureEnv, check_natures, fnv1a64_feed)

# ----------------------------- RNG: xorshift64 -------------------------------

def xs_next(x):
    x ^= (x << 13) & M64
    x ^= x >> 7
    x ^= (x << 17) & M64
    return x & M64


# ------------------------------ конфиг --------------------------------------

# Константы v1 (ядро legacy; I5: после калибровки уедут в configs/tick.json)
BASE = {
    "FORGET": 20, "GROWTH": 30, "DRAIN": 2, "ACTIVITY_BASE": 5,
    "init_pool": 900000, "init_debt": 1000000, "init_memory": 900000,
    "init_pot_base": 800000, "init_pot_span": 200000,
    "pool_floor": 100000,
}

V2_KEYS = ("activity_cap", "shadow_div", "assembly_dark_rate", "assembly_light_div",
           "km_dark_mult", "km_light_mult", "assembly_init_light",
           "assembly_init_dark", "km_light_mask", "km_sound_mask",
           "soul_tier_low", "soul_tier_high", "omen_residue_gain",
           "omen_residue_decay", "omen_bump", "omen_shadow_inc",
           "omen_mask_light", "omen_mask_sound", "drain_loss",
           "drain_gain_rate", "contract_debt_inc", "drain_shadow_inc")

V3_KEYS = ("shadow_div", "shadow_decay_div", "assembly_dark_rate",
           "assembly_light_div", "assembly_decay_div", "pool_regen",
           "crisis_dark_div")

# канон oracle_p5: id классов 0=народ, 1=элита, 2=жрец, 3=маг
CLS_PARAM_CLASS = {"elite_activity_mult": 1, "priest_light_mult": 2,
                   "mage_dark_mult": 3, "mage_shadow_decay_mult": 3,
                   "priest_memory_bonus_pct": 2, "mage_omen_bump_pct": 3}
CLS_NEUTRAL = {"elite_activity_mult": 100, "priest_light_mult": 100,
               "mage_dark_mult": 100, "mage_shadow_decay_mult": 100,
               "priest_memory_bonus_pct": 0, "mage_omen_bump_pct": 0}

HEART_NAMES = ("light", "dark", "shadow", "potential", "activity",
               "pool_regen", "memory", "omen")


def build_cfg(mode, raw, flat_hearts):
    cfg = dict(BASE)
    v2 = raw.get("v2_thin", {})
    for k in V2_KEYS:
        if k in v2:
            cfg[k] = v2[k]
    cfg.setdefault("shadow_div", 20)
    flag_v3 = mode in ("v3", "v31")
    flag_classes = mode == "v31"
    cfg["flag_v3"] = 1 if flag_v3 else 0
    cfg["flag_classes"] = 1 if flag_classes else 0
    if flag_v3:
        v3 = raw["v3_macrocycle"]
        for k in V3_KEYS:
            cfg[k] = v3[k]
        for k in ("ticks_per_macrocycle", "day_ticks", "heart_ticks",
                  "crisis_tick", "epoch_tick", "omen_first_tick", "omen_step"):
            cfg[k] = v3[k]
        if flat_hearts:
            # канон oracle L6 no_hearts: все Чертоги 100, pool_regen = 10
            # (oracle: preg=10 при no_hearts; pool += C_POOL_REGEN + preg)
            cfg["hearts"] = {n: ([100] * 16 if n != "pool_regen" else [10] * 16)
                             for n in HEART_NAMES}
        else:
            cfg["hearts"] = {n: v3["hearts_" + n] for n in HEART_NAMES}
    else:
        # в v2 Чертогов нет — множители вырождаются в 100 (pool_regen не используется)
        cfg["hearts"] = {n: [100] * 16 for n in HEART_NAMES}
    cfg["npc"] = raw.get("npc_classes", {})
    return cfg


# ------------------------------ сцены ---------------------------------------

def _omens3():
    return {t: [("omen", None)] for t in range(5001, 10000, 500)}


SCENES = {
    "v2": {
        "S6": {}, "S7": {50: [("crisis", None)]},
        "S8": {40: [("circulation", None)]},
        "S9": {10: [("omen", None)], 40: [("omen", None)]},
        "S10": {50: [("epoch", None)]},
        "S11": {30: [("drain", {"hunter": 17, "target": 18})]},
        "S12": {20: [("crisis", None)], 35: [("omen", None)],
                50: [("epoch", None)], 70: [("circulation", None)],
                85: [("drain", {"hunter": 33, "target": 34})]},
        "S13": {20: [("crisis", None)], 80: [("crisis", None)],
                30: [("omen", None)], 60: [("omen", None)]},
        "S14": {t: [("omen", None)] for t in range(10, 100, 10)},
        # канон oracle_p3: пары (t, (t+1) % 100)
        "S15": {t: [("drain", {"hunter": t, "target": (t + 1) % 100})]
                for t in (15, 30, 45, 60, 75, 90)},
    },
    "v3": {
        "L1": {**_omens3(), 5000: [("crisis", None)], 10000: [("epoch", None)]},
        "L2": {}, "L3": {5000: [("crisis", None)]},
        "L4": {10000: [("epoch", None)]}, "L5": _omens3(),
        "L6": {**_omens3(), 5000: [("crisis", None)], 10000: [("epoch", None)]},
    },
    "v31": {
        "M1": {**_omens3(), 5000: [("crisis", None)], 10000: [("epoch", None)]},
        "M2": {}, "M3": {5000: [("crisis", None)]}, "M4": _omens3(),
    },
}
SCENE_FLAT = {"L6": True}

SCENE_PARAMS = {"v2": (100, 100), "v3": (100, 10000), "v31": (100, 10000)}


# ------------------------------ пак ------------------------------------------

def load_pack(path):
    with open(path, "r", encoding="utf-8") as f:
        pack = json.load(f)
    # валидация на загрузке: парсинг всех формул + проверка закона меры
    env = NatureEnv(pack.get("nature_env", {}).get("fields", {}),
                    pack.get("nature_env", {}).get("cfg_nature", {}))
    rules = pack.get("rules", [])
    rules.sort(key=lambda r: (r["phase"], r.get("order", 0)))
    for rule in rules:
        for eff in rule.get("do", []):
            eff["_ast"] = parse_expr(eff["expr"])
            check_natures(eff["_ast"], env)
            if "clamp" in eff:
                eff["_lo_ast"] = parse_expr(eff["clamp"][0])
                eff["_hi_ast"] = parse_expr(eff["clamp"][1])
                check_natures(eff["_lo_ast"], env)
                check_natures(eff["_hi_ast"], env)
        if "when" in rule:
            rule["_when_ast"] = parse_expr(rule["when"])
            check_natures(rule["_when_ast"], env)
    return pack


# ----------------------------- движок ---------------------------------------

AGENT_TAIL = ["km_type", "light_mask", "sound_mask", "assembly_light",
              "assembly_dark", "soul_tier", "path", "contract_debt"]


class Engine:
    def __init__(self, mode, cfg, rules, events, n_agents, seed,
                 digest_pack="uniform"):
        self.mode = mode
        self.cfg = cfg
        self.rules = rules  # отсортированы по (phase, order)
        self.events = events or {}
        self.n = n_agents
        self.digest_pack = digest_pack
        self.world = {}
        self.agents = []
        self.ch = 0
        self.night = 0
        self._init_state(seed)

    # --- инициализация (Правь-закон каркаса; A3) ---
    def _init_state(self, seed):
        w = self.world
        w.update(tick=0, pool=self.cfg["init_pool"], debt=self.cfg["init_debt"],
                 memory=self.cfg["init_memory"], epoch=0, omen_residue=0,
                 thin_tension=0, excess=0)
        x = seed if seed else 1
        self.agents = []
        for i in range(self.n):
            x = xs_next(x)
            km = x % 4  # канон oracle_p3/p4/p5: km = state % 4 (тот же вызов RNG, что и potential)
            lm, sm = self.cfg["km_light_mask"][km], self.cfg["km_sound_mask"][km]
            m10 = i % 10
            cls = (1 if m10 == 0 else (2 if m10 == 1 else (3 if m10 == 2 else 0))) \
                if self.cfg["flag_classes"] else None  # канон oracle_p5 class_of
            if cls in (2, 3):
                lm |= self.cfg["npc"].get("priest_mage_extra_light_mask", 2)
                sm |= self.cfg["npc"].get("priest_mage_extra_sound_mask", 2)
            a = {
                "idx": i,
                "potential": self.cfg["init_pot_base"] + (x % self.cfg["init_pot_span"]),
                "activity": 0, "shadow": 0,
                "km_type": km, "light_mask": lm, "sound_mask": sm,
                "assembly_light": self.cfg["assembly_init_light"][km],
                "assembly_dark": self.cfg["assembly_init_dark"][km],
                "soul_tier": 0, "path": 0, "contract_debt": 0,
            }
            if cls is not None:
                a["class"] = cls
            self.agents.append(a)

    # --- контекст DSL ---
    def _cls_view(self, a):
        if not self.cfg["flag_classes"]:
            return dict(CLS_NEUTRAL)
        out = {}
        for name, pc in CLS_PARAM_CLASS.items():
            out[name] = self.cfg["npc"][name] if a.get("class", 0) == pc else CLS_NEUTRAL[name]
        return out

    def _heart_view(self, t):
        if not self.cfg["flag_v3"]:
            return {n: (100 if n != "pool_regen" else 0) for n in HEART_NAMES}
        hm = self.cfg["ticks_per_macrocycle"]
        ch = ((t - 1) % hm) // self.cfg["heart_ticks"]
        return {n: self.cfg["hearts"][n][ch] for n in HEART_NAMES}

    def _ctx(self, agent=None, heart=None, idx=None, event=None):
        a = agent
        evd = event[1] if event else None
        return {
            "agent": a, "world": self.world, "cfg": self.cfg,
            "heart": heart or {}, "kmtab": {
                "dark": self.cfg["km_dark_mult"][a["km_type"]],
                "light": self.cfg["km_light_mult"][a["km_type"]],
            } if a else {},
            "cls": self._cls_view(a) if a else dict(CLS_NEUTRAL),
            "n": self.n, "idx": idx if idx is not None else (a["idx"] if a else 0),
            "target": (evd or {}).get("target_agent"),
            "hunter": (evd or {}).get("hunter_agent"),
            "agg": self._agg,
        }

    def _agg(self, kind, ast, ctx):
        total = 0
        for a in self.agents:
            c = dict(ctx)
            c["agent"] = a
            c["idx"] = a["idx"]
            c["kmtab"] = {"dark": self.cfg["km_dark_mult"][a["km_type"]],
                          "light": self.cfg["km_light_mult"][a["km_type"]]}
            c["cls"] = self._cls_view(a)
            total += eval_node(ast, c)
        return total if kind == "sum_agents" else div(total, self.n)

    # --- исполнение правил фазы ---
    def _run_phase(self, phase, heart, event=None):
        for rule in self.rules:
            if rule["phase"] != phase:
                continue
            if rule.get("event") and (event is None or rule["event"] != event[0]):
                continue
            if rule.get("kind") == "per_agent":
                for a in self.agents:
                    self._apply(rule, self._ctx(a, heart, event=event))
            else:
                self._apply(rule, self._ctx(heart=heart, event=event))

    def _apply(self, rule, ctx):
        if "when" in rule and eval_node(rule["_when_ast"], ctx) == 0:
            return
        for eff in rule["do"]:
            self._effect(eff, ctx)

    def _effect(self, eff, ctx):
        op = eff["op"]
        parts = eff["target"].split(".")
        head, name = parts[0], parts[1]
        d = self.world if head == "world" else ctx.get(head)
        if d is None or name not in d:
            raise DSLError("цель не найдена: %r" % eff["target"])
        if op == "set":
            d[name] = eval_node(eff["_ast"], ctx)
        elif op == "add":
            d[name] = d[name] + eval_node(eff["_ast"], ctx)
        elif op == "sub":
            d[name] = d[name] - eval_node(eff["_ast"], ctx)
        else:
            raise DSLError("неизвестный эффект %r" % op)
        # clamp — пост-условие любого эффекта (A11/A13)
        if "clamp" in eff:
            lo = eval_node(eff["_lo_ast"], ctx)
            hi = eval_node(eff["_hi_ast"], ctx)
            if d[name] < lo:
                d[name] = lo
            if d[name] > hi:
                d[name] = hi
        # I2: границы i64
        if isinstance(d[name], int) and abs(d[name]) > I64_MAX:
            raise DSLError("переполнение i64 в %s" % eff["target"])

    # --- тик ---
    def tick(self, t):
        w = self.world
        w["tick"] = t
        heart = self._heart_view(t)
        if self.cfg["flag_v3"]:
            self.ch = ((t - 1) % self.cfg["ticks_per_macrocycle"]) // self.cfg["heart_ticks"]
            self.night = 1 if ((t - 1) % self.cfg["ticks_per_macrocycle"]) >= self.cfg["day_ticks"] else 0
        else:
            self.ch, self.night = 0, 0
        evs = self.events.get(t, [])
        # фаза 0: класс события известен заранее (сцена); фазы 1-4:
        self._run_phase(1, heart)
        self._invariant_agents()
        self._run_phase(2, heart)
        self._invariant_world()
        for ev in evs:
            etype, params = ev[0], ev[1] or {}
            evc = {"type": etype}
            if etype == "drain":
                evc["hunter_agent"] = self.agents[params["hunter"]]
                evc["target_agent"] = self.agents[params["target"]]
            self._run_phase(3, heart, event=(etype, evc))
            self._invariant_agents()
        self._run_phase(4, heart)
        return self.digest()

    def _invariant_agents(self):
        for a in self.agents:
            for f in ("potential", "activity", "shadow", "assembly_light",
                      "assembly_dark", "contract_debt"):
                if a[f] < 0:
                    raise DSLError("I3: %s < 0 у агента %d" % (f, a["idx"]))

    def _invariant_world(self):
        w = self.world
        for f in ("pool", "debt", "memory", "omen_residue", "thin_tension"):
            if w[f] < 0:
                raise DSLError("I3: world.%s < 0" % f)

    # --- дайджест (§10/§16/§17; A4) ---
    def digest(self):
        w, mode = self.world, self.mode
        if mode == "v2":
            head = [w["tick"], w["pool"], w["debt"], w["memory"], w["epoch"],
                    w["omen_residue"], w["thin_tension"]]
        else:
            head = [w["tick"], w["pool"], w["debt"], w["memory"], w["epoch"],
                    w["omen_residue"], w["thin_tension"], self.ch, self.night]
        h = 0xcbf29ce484222325
        for v in head:
            h = _feed(h, v, self.digest_pack, is_head=True)
        # канон digest_v31 (oracle_p5): class стоит ПОСЛЕ km_type
        tail = (["km_type"] + (["class"] if mode == "v31" else []) +
                ["light_mask", "sound_mask", "assembly_light", "assembly_dark",
                 "soul_tier", "path", "contract_debt"])
        for a in self.agents:
            for f in ("potential", "activity", "shadow") + tuple(tail):
                h = _feed(h, a[f], self.digest_pack)
        return "%016x" % h


def div(a, b):
    q, r = divmod(a, abs(b))
    return q if b > 0 else -q


def _feed(h, v, pack, is_head=False):
    if pack == "uniform" or (is_head and pack != "raw"):
        return fnv1a64_feed(h, int(v).to_bytes(8, "little", signed=True))
    # A4/опция raw: u8 -> 1 байт, u16 -> 2, иначе 8
    if 0 <= v < 256:
        return fnv1a64_feed(h, bytes([v]))
    if 0 <= v < 65536:
        return fnv1a64_feed(h, int(v).to_bytes(2, "little"))
    return fnv1a64_feed(h, int(v).to_bytes(8, "little", signed=True))


# ------------------------------- запуск сцены --------------------------------

def run_scene(mode, scene, pack, cfg_raw, n=None, ticks=None, seed=42,
              events=None, flat_hearts=None, digest_pack="uniform",
              dump_tick=None, digest_every=1):
    cfg = build_cfg(mode, cfg_raw, flat_hearts if flat_hearts is not None
                    else SCENE_FLAT.get(scene, False))
    n = n or SCENE_PARAMS[mode][0]
    ticks = ticks or SCENE_PARAMS[mode][1]
    events = events if events is not None else SCENES[mode][scene]
    eng = Engine(mode, cfg, pack["rules"], events, n, seed,
                 digest_pack=digest_pack)
    digests = []
    for t in range(1, ticks + 1):
        d = eng.tick(t)
        if t % digest_every == 0 or t == ticks:
            digests.append(d)
        if dump_tick == t:
            _dump(eng, t)
    return eng, digests


def _dump(eng, t):
    w = eng.world
    print("--- состояние на тике %d ---" % t)
    print("ch_global=%d night=%d" % (eng.ch, eng.night))
    print("world: " + json.dumps({k: w[k] for k in
          ("pool", "debt", "memory", "epoch", "omen_residue", "thin_tension", "excess")}))
    for a in eng.agents[:8]:
        print("agent[%2d]: " % a["idx"] + json.dumps(a))


# ------------------------------- сравнение эталонов --------------------------

def _hex16(s):
    return isinstance(s, str) and len(s) == 16 and all(c in "0123456789abcdef" for c in s)


def extract_scene_digests(golden, scene):
    """Гибко: сцена -> список хешей | одна строка | {"digests": [...]}."""
    def walk(d):
        if not isinstance(d, dict):
            return None
        if scene in d:
            return d[scene]
        for v in d.values():
            if isinstance(v, dict):
                r = walk(v)
                if r is not None:
                    return r
        return None
    val = walk(golden)
    if val is None:
        return None
    if isinstance(val, str):
        return [val]
    if isinstance(val, dict) and "digests" in val:
        val = val["digests"]
    if isinstance(val, list):
        return [x for x in val if _hex16(x)]
    return None


def compare(mode, scene, digests, goldendir, golden_file):
    path = os.path.join(goldendir or os.path.join(ROOT, "golden"),
                        golden_file or {"v2": "golden_p3.json", "v3": "golden_p4.json",
                                        "v31": "golden_p5.json"}[mode])
    if not os.path.exists(path):
        print("FAIL: эталон не найден: %s" % path)
        return 2
    with open(path, "r", encoding="utf-8") as f:
        golden = json.load(f)
    ref = extract_scene_digests(golden, scene)
    if ref is None:
        print("FAIL: сцена %s не найдена в %s" % (scene, path))
        return 2
    if len(ref) == 1 and len(digests) > 1:
        ok = ref[0] == digests[-1]
        print(("OK (итоговый)" if ok else "FAIL (итоговый)") +
              ": ours=%s ref=%s" % (digests[-1], ref[0]))
        return 0 if ok else 1
    m = min(len(ref), len(digests))
    for i in range(m):
        if ref[i] != digests[i]:
            print("FAIL: первый расходящийся тик %d: ours=%s ref=%s"
                  % (i + 1, digests[i], ref[i]))
            print("подсказка: перезапустите с --dump-tick %d и сверьте поля "
                  "с оракулом; вероятные причины — A1-A15 в README" % (i + 1))
            return 1
    if len(ref) != len(digests):
        print("ВНИМАНИЕ: длины траекторий различаются: ours=%d ref=%d "
              "(сравнены первые %d)" % (len(digests), len(ref), m))
    print("OK: %s/%s — %d тиков бит-в-бит" % (mode, scene, m))
    return 0


def write_golden(path, mode, scene, digests):
    if os.path.exists(path):
        print("freeze-guard: %s существует — запись запрещена (exit 3)" % path)
        return 3
    with open(path, "w", encoding="utf-8") as f:
        json.dump({mode: {scene: {"digests": digests, "note": "пилот DSL minin"}}},
                  f, ensure_ascii=False, indent=1)
    print("записано: %s (%d хешей)" % (path, len(digests)))
    return 0


# ----------------------------------- CLI -------------------------------------

def main():
    ap = argparse.ArgumentParser(description="Пилот DSL «Лестница» (шаг 1 правки 68)")
    ap.add_argument("--mode", choices=["v2", "v3", "v31"], required=True)
    ap.add_argument("--scene", default=None)
    ap.add_argument("--all", action="store_true", help="все сцены режима")
    ap.add_argument("--agents", type=int, default=None)
    ap.add_argument("--ticks", type=int, default=None)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--dump-tick", type=int, default=None)
    ap.add_argument("--digest-every", type=int, default=1)
    ap.add_argument("--digest-pack", choices=["uniform", "raw"], default="uniform")
    ap.add_argument("--check", action="store_true", help="сверка с эталоном")
    ap.add_argument("--goldendir", default=None)
    ap.add_argument("--golden", default=None)
    ap.add_argument("--write-golden", default=None)
    ap.add_argument("--pack", default=os.path.join(ROOT, "packs", "minin.json"))
    ap.add_argument("--config", default=os.path.join(ROOT, "configs", "tick.json"))
    args = ap.parse_args()

    with open(args.config, "r", encoding="utf-8") as f:
        cfg_raw = json.load(f)
    pack = load_pack(args.pack)

    scenes = sorted(SCENES[args.mode]) if args.all else [args.scene]
    if not scenes or scenes == [None]:
        ap.error("укажите --scene или --all")

    rc = 0
    for scene in scenes:
        t0 = time.time()
        eng, digests = run_scene(args.mode, scene, pack, cfg_raw,
                                 n=args.agents, ticks=args.ticks, seed=args.seed,
                                 digest_pack=args.digest_pack,
                                 dump_tick=args.dump_tick,
                                 digest_every=args.digest_every)
        dt = time.time() - t0
        print("%s/%s: %d тиков, %d агентов, %.1f с; итог %s"
              % (args.mode, scene, args.ticks or SCENE_PARAMS[args.mode][1],
                 args.agents or SCENE_PARAMS[args.mode][0], dt, digests[-1]))
        if args.write_golden:
            rc |= write_golden(args.write_golden, args.mode, scene, digests)
        elif args.check:
            rc |= compare(args.mode, scene, digests, args.goldendir, args.golden)
    sys.exit(rc)


if __name__ == "__main__":
    main()
