import json, sys, os

# ============================================================================
#  КОНСТАНТЫ
# ============================================================================
SCALE = 10 ** 6
N_AGENTS = 100
N_TICKS = 100
MASK64 = (1 << 64) - 1

# --- Legacy v1 (НЕ МЕНЯТЬ: golden S1–S5 должны совпасть бит-в-бит) ---
FORGET = 20
GROWTH = 30
DRAIN = 2
ACTIVITY_BASE = 5
CRISIS_INJECT = 150_000
CIRC_INJECT = 100_000

# --- v2 (читаются из configs/tick.json, секция v2_thin; fallback — дефолты) ---
def _load_v2_thin():
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        repo = os.path.dirname(here)
        path = os.path.join(repo, "configs", "tick.json")
        if not os.path.exists(path):
            return {}
        with open(path) as f:
            data = json.load(f)
        return data.get("v2_thin", {}) or {}
    except Exception:
        return {}

_v2 = _load_v2_thin()

ACTIVITY_CAP = _v2.get("activity_cap", SCALE)
SHADOW_DIV = _v2.get("shadow_div", 20)
ASSEMBLY_DARK_RATE = _v2.get("assembly_dark_rate", 10_000_000)
ASSEMBLY_LIGHT_DIV = _v2.get("assembly_light_div", 1000)
OMEN_RESIDUE_GAIN = _v2.get("omen_residue_gain", 50_000)
OMEN_RESIDUE_DECAY = _v2.get("omen_residue_decay", 500)
OMEN_BUMP = _v2.get("omen_bump", 1_000)
OMEN_SHADOW_INC = _v2.get("omen_shadow_inc", 500)
DRAIN_LOSS = _v2.get("drain_loss", 200_000)
DRAIN_GAIN_RATE = _v2.get("drain_gain_rate", 700_000)
CONTRACT_DEBT_INC = _v2.get("contract_debt_inc", 50_000)
DRAIN_SHADOW_INC = _v2.get("drain_shadow_inc", 5_000)
SOUL_TIER_LOW = _v2.get("soul_tier_low", 700_000)
SOUL_TIER_HIGH = _v2.get("soul_tier_high", 900_000)

KM_MT, KM_R, KM_MG, KM_U = 0, 1, 2, 3

_lm = _v2.get("km_light_mask", [1, 3, 15, 15])
_sm = _v2.get("km_sound_mask", [1, 1, 7, 15])
MASK_BY_KM = {
    KM_MT: (_lm[0], _sm[0]),
    KM_R:  (_lm[1], _sm[1]),
    KM_MG: (_lm[2], _sm[2]),
    KM_U:  (_lm[3], _sm[3]),
}

_ail = _v2.get("assembly_init_light", [200_000, 500_000, 300_000, 400_000])
_aid = _v2.get("assembly_init_dark", [100_000, 200_000, 400_000, 300_000])
ASSEMBLY_INIT_LIGHT = {KM_MT: _ail[0], KM_R: _ail[1], KM_MG: _ail[2], KM_U: _ail[3]}
ASSEMBLY_INIT_DARK = {KM_MT: _aid[0], KM_R: _aid[1], KM_MG: _aid[2], KM_U: _aid[3]}

_dm = _v2.get("km_dark_mult", [50, 80, 130, 100])
_lgm = _v2.get("km_light_mult", [100, 130, 100, 100])
DARK_MULT = {KM_MT: _dm[0], KM_R: _dm[1], KM_MG: _dm[2], KM_U: _dm[3]}
LIGHT_MULT = {KM_MT: _lgm[0], KM_R: _lgm[1], KM_MG: _lgm[2], KM_U: _lgm[3]}

OMEN_MASK_LIGHT = _v2.get("omen_mask_light", 0b0000_0010)
OMEN_MASK_SOUND = _v2.get("omen_mask_sound", 0b0000_0010)
# ============================================================================
#  СЦЕНЫ
# ============================================================================
SCENES = {
    "S1":  {"thin": False, "events": {}},
    "S2":  {"thin": False, "events": {50: "crisis"}},
    "S3":  {"thin": False, "events": {40: "circulation"}},
    "S4":  {"thin": False, "events": {30: "crisis", 60: "circulation"}},
    "S5":  {"thin": False, "events": {20: "crisis", 80: "crisis"}},
    "S6":  {"thin": True, "events": {}},
    "S7":  {"thin": True, "events": {50: "crisis"}},
    "S8":  {"thin": True, "events": {40: "circulation"}},
    "S9":  {"thin": True, "events": {10: "omen", 40: "omen"}},
    "S10": {"thin": True, "events": {50: "epoch"}},
    "S11": {"thin": True, "events": {30: ("drain", 17, 18)}},
    "S12": {"thin": True, "events": {
        20: "crisis", 35: "omen", 50: "epoch",
        70: "circulation", 85: ("drain", 33, 34),
    }},
    "S13": {"thin": True, "events": {
        20: "crisis", 80: "crisis", 30: "omen", 60: "omen",
    }},
    "S14": {"thin": True, "events": {t: "omen" for t in range(10, 100, 10)}},
    "S15": {"thin": True, "events": {t: ("drain", t, (t + 1) % 100)
                                     for t in range(15, 100, 15)}},
}

# ============================================================================
#  RNG / FNV
# ============================================================================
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


def digest_v1(tick, pool, debt, memory, agents):
    h = 0xcbf29ce484222325
    h = digest_int(tick, h)
    h = digest_int(pool, h)
    h = digest_int(debt, h)
    h = digest_int(memory, h)
    for a in agents:
        h = digest_int(a["potential"], h)
        h = digest_int(a["activity"], h)
        h = digest_int(a["shadow"], h)
    return "%016x" % h


def digest_v2(tick, pool, debt, memory, epoch, omen_residue, thin_tension, agents):
    h = 0xcbf29ce484222325
    h = digest_int(tick, h)
    h = digest_int(pool, h)
    h = digest_int(debt, h)
    h = digest_int(memory, h)
    h = digest_int(epoch, h)
    h = digest_int(omen_residue, h)
    h = digest_int(thin_tension, h)
    for a in agents:
        h = digest_int(a["potential"], h)
        h = digest_int(a["activity"], h)
        h = digest_int(a["shadow"], h)
        h = digest_int(a["km_type"], h)
        h = digest_int(a["light_mask"], h)
        h = digest_int(a["sound_mask"], h)
        h = digest_int(a["assembly_light"], h)
        h = digest_int(a["assembly_dark"], h)
        h = digest_int(a["soul_tier"], h)
        h = digest_int(a["path"], h)
        h = digest_int(a["contract_debt"], h)
    return "%016x" % h


# ============================================================================
#  ЯДРО: ОДИН ТИК → ТРАЕКТОРИЯ ДАЙДЖЕСТОВ
# ============================================================================
def run_scene(seed, scene_def):
    thin = scene_def["thin"]
    events = scene_def["events"]

    # init: 100 вызовов xorshift (одинаково для v1 и v2)
    state = seed or 1
    agents = []
    for _ in range(N_AGENTS):
        state = xorshift(state)
        potential = 800_000 + (state % 200_000)
        if thin:
            km = state % 4
            lm, sm = MASK_BY_KM[km]
            agents.append({
                "potential": potential,
                "activity": 0,
                "shadow": 0,
                "km_type": km,
                "light_mask": lm,
                "sound_mask": sm,
                "assembly_light": ASSEMBLY_INIT_LIGHT[km],
                "assembly_dark": ASSEMBLY_INIT_DARK[km],
                "soul_tier": 0,
                "path": 0,
                "contract_debt": 0,
            })
        else:
            agents.append({"potential": potential, "activity": 0, "shadow": 0})

    pool, debt, memory = 900_000, 1_000_000, 900_000
    epoch = 0
    omen_residue = 0
    thin_tension = 0
    digests = []

    for tick in range(1, N_TICKS + 1):
        ev = events.get(tick)

        # --- Фаза 1: агенты по индексам 0..N-1, порядок полей фиксирован ---
        for a in agents:
            a["potential"] = a["potential"] - a["potential"] * FORGET // SCALE + ACTIVITY_BASE
            if thin:
                a["activity"] = min(a["activity"] + ACTIVITY_BASE, ACTIVITY_CAP)
            else:
                a["activity"] += ACTIVITY_BASE
            if thin:
                a["shadow"] += a["activity"] // SHADOW_DIV
            else:
                a["shadow"] = a["shadow"] + GROWTH * FORGET // SCALE // N_AGENTS
            if thin:
                km = a["km_type"]
                dark_gain = (a["shadow"] * ASSEMBLY_DARK_RATE // SCALE) * DARK_MULT[km] // 100
                a["assembly_dark"] = min(a["assembly_dark"] + dark_gain, SCALE)
                light_gain = (a["potential"] // ASSEMBLY_LIGHT_DIV) * LIGHT_MULT[km] // 100
                a["assembly_light"] = min(a["assembly_light"] + light_gain, SCALE)

        # --- Фаза 2: мировые агрегаты ---
        excess = GROWTH
        pool = max(pool - excess * DRAIN // SCALE * N_AGENTS, 100_000)
        memory = memory - memory * FORGET // SCALE + 1
        if thin:
            omen_residue = max(omen_residue - OMEN_RESIDUE_DECAY, 0)
            tt_sum = 0
            for a in agents:
                d = a["assembly_dark"] - a["assembly_light"]
                if d > 0:
                    tt_sum += d
            thin_tension = tt_sum // N_AGENTS

        # --- Фаза 3: события ---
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

        elif thin and ev == "omen":
            omen_residue = min(omen_residue + OMEN_RESIDUE_GAIN, SCALE)
            for a in agents:
                sees = (a["light_mask"] & OMEN_MASK_LIGHT) != 0 or \
                       (a["sound_mask"] & OMEN_MASK_SOUND) != 0
                if not sees:
                    continue
                km = a["km_type"]
                if km == KM_R:
                    memory = min(memory + OMEN_BUMP, SCALE)
                    a["assembly_light"] = min(a["assembly_light"] + OMEN_BUMP, SCALE)
                elif km == KM_MG:
                    a["assembly_dark"] = min(a["assembly_dark"] + OMEN_BUMP, SCALE)
                    a["assembly_light"] = min(a["assembly_light"] + OMEN_BUMP, SCALE)
                    a["shadow"] += OMEN_SHADOW_INC
                elif km == KM_U:
                    a["assembly_light"] = min(a["assembly_light"] + OMEN_BUMP // 2, SCALE)
                    a["assembly_dark"] = min(a["assembly_dark"] + OMEN_BUMP // 2, SCALE)

        elif thin and ev == "epoch":
            epoch += 1

        elif thin and isinstance(ev, tuple) and ev[0] == "drain":
            _, hunter_idx, target_idx = ev
            hunter = agents[hunter_idx]
            target = agents[target_idx]
            loss = min(target["potential"], DRAIN_LOSS)
            target["potential"] -= loss
            gain = loss * DRAIN_GAIN_RATE // SCALE
            hunter["potential"] = min(hunter["potential"] + gain, SCALE)
            target["contract_debt"] += CONTRACT_DEBT_INC
            target["shadow"] += DRAIN_SHADOW_INC

        # --- Фаза 4: производные поля (v2) ---
        if thin:
            for a in agents:
                m = max(a["assembly_light"], a["assembly_dark"])
                if m < SOUL_TIER_LOW:
                    a["soul_tier"] = 0
                elif m < SOUL_TIER_HIGH:
                    a["soul_tier"] = 1
                else:
                    a["soul_tier"] = 2
                if a["assembly_light"] > a["assembly_dark"]:
                    a["path"] = 1
                elif a["assembly_dark"] > a["assembly_light"]:
                    a["path"] = 2
                else:
                    a["path"] = 0

        # --- Фаза 5: дайджест ---
        if thin:
            d = digest_v2(tick, pool, debt, memory, epoch, omen_residue, thin_tension, agents)
        else:
            d = digest_v1(tick, pool, debt, memory, agents)
        digests.append(d)

    return digests


# ============================================================================
#  MAIN: FREEZE-GUARD + СВЕРКА
# ============================================================================
def main():
    here = os.path.dirname(os.path.abspath(__file__))
    golden_p2_path = os.path.join(here, "golden_p2.json")
    golden_p3_path = os.path.join(here, "golden_p3.json")

    computed = {s: run_scene(42, SCENES[s]) for s in SCENES}

    # 1) Legacy-совместимость: S1–S5 обязаны совпасть с golden_p2.json бит-в-бит
    if os.path.exists(golden_p2_path):
        with open(golden_p2_path) as f:
            g2 = json.load(f)
        for s in ("S1", "S2", "S3", "S4", "S5"):
            if s in g2 and g2[s] != computed[s]:
                print("LEGACY VIOLATION: сцена %s разошлась с golden_p2.json — запись запрещена" % s)
                return 3

    # 2) Freeze-guard по golden_p3.json (если он уже есть)
    golden = {}
    if os.path.exists(golden_p3_path):
        with open(golden_p3_path) as f:
            golden = json.load(f)
        for s in golden:
            if s in SCENES and golden[s] != computed[s]:
                print("FREEZE VIOLATION: замороженная сцена %s разошлась — запись запрещена" % s)
                return 3

    # 3) --write: добавляет только новые сцены
    if "--write" in sys.argv:
        new = {s: d for s, d in computed.items() if s not in golden}
        if not new:
            print("НЕТ НОВЫХ СЦЕН: всё уже заморожено и совпадает")
        merged = dict(golden)
        merged.update(new)
        with open(golden_p3_path, "w") as f:
            json.dump(merged, f, indent=1)
        print("ЗАМОРОЗКА P3: добавлено сцен %d (всего %d)" % (len(new), len(merged)))
        return 0

    # 4) Проверка
    if not golden:
        print("ОШИБКА: golden_p3.json не найден — сначала запустите: python3 lab/oracle_p3.py --write")
        return 2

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

    if ok:
        print("ORACLE OK (P3, сцен: %d)" % len(golden))
        return 0
    print("ORACLE FAIL (P3)")
    return 1


if __name__ == "__main__":
    sys.exit(main())