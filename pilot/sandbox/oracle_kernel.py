#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""oracle_kernel.py — CLI универсального ядра песочницы.

Назначение:
  - прогон сцены через ядро (kernel.py) в legacy-режиме дайджеста
    (воспроизведение эталонов lab/golden_p3/p4/p5.json бит-в-бит);
  - прогон в kernel-режиме дайджеста на контрольных тиках
    (запись/проверка pilot/sandbox/golden_kernel.json);
  - линтер пака --lint-pack: схема, реестр мер, закон мер, smoke-прогон
    профилей (короткая безэвентная сцена).

Примеры:
  python3 pilot/sandbox/oracle_kernel.py --scene S1 --packs minin --check lab/golden_p3.json
  python3 pilot/sandbox/oracle_kernel.py --all --packs minin \
      --digest-mode kernel --write-golden pilot/sandbox/golden_kernel.json
  python3 pilot/sandbox/oracle_kernel.py --all --packs minin \
      --digest-mode kernel --golden pilot/sandbox/golden_kernel.json
  python3 pilot/sandbox/oracle_kernel.py --lint-pack minin
  python3 pilot/sandbox/oracle_kernel.py --lint-pack minin,overlay_demo

Коды выхода: 0 — все проверки пройдены; 1 — расхождение с эталоном;
3 — freeze-guard (--write-golden поверх существующего непустого файла).
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)

import kernel  # noqa: E402

# Контрольные тики kernel-дайджеста по умолчанию.
KERNEL_TICKS_SHORT = [10, 25, 50, 75, 100]
KERNEL_TICKS_LONG = [100, 500, 1000, 5000, 10000]

GOLDEN_FORMAT = "kernel-1"


def load_packs(names):
    packs = []
    for name in names.split(","):
        path = os.path.join(HERE, "packs", name.strip() + ".json")
        if not os.path.isfile(path):
            raise SystemExit("пак не найден: %s" % path)
        packs.append(kernel.load_pack(path))
    return packs


def load_scene(sid):
    path = os.path.join(HERE, "scenes", sid + ".json")
    if not os.path.isfile(path):
        raise SystemExit("сцена не найдена: %s" % path)
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def scene_ids(all_flag, single):
    if all_flag:
        return sorted(fn[:-5] for fn in os.listdir(os.path.join(HERE, "scenes"))
                      if fn.endswith(".json"))
    if single:
        return [single]
    raise SystemExit("укажите --scene <id> или --all")


def control_ticks(sid):
    return KERNEL_TICKS_SHORT if sid.startswith("S") else KERNEL_TICKS_LONG


def hex16(value):
    return "%016x" % (value & ((1 << 64) - 1))


def run_scene(scene, packs, digest_mode, digest_ticks=None):
    """Прогон сцены. Возвращает список hex-дайджестов (по каждому тику,
    на котором дайджест вычислен). Движок возвращает готовые hex-строки."""
    eng = kernel.Engine(packs, scene)
    return eng.run(digest_mode=digest_mode, digest_ticks=digest_ticks)


def load_golden(path):
    """Список эталонов через запятую сливается: lab/golden_p3.json,lab/golden_p4.json,...
    Формат {scene_id: [digests]} — legacy; kernel-формат — dict с ключом scenes."""
    merged = {}
    for p in path.split(","):
        p = p.strip()
        if not os.path.isfile(p):
            raise SystemExit("эталон не найден: %s" % p)
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and "scenes" in data:
            for sid, entry in data["scenes"].items():
                merged[sid] = (entry["digests"], entry["ticks"])
        else:
            for sid, digests in data.items():
                merged[sid] = (digests, None)
    return merged


def check_against(sid, digests, gold):
    """gold: {sid: (digests, ticks|None)}. Отсутствие сцены в эталоне — SKIP."""
    if sid not in gold:
        return "SKIP", "нет в эталоне"
    ref, ticks = gold[sid]
    if ticks is not None:
        if len(ref) != len(digests):
            return "FAIL", "длина %d != %d" % (len(digests), len(ref))
        for t, mine, their in zip(ticks, digests, ref):
            if mine != their:
                return "FAIL", "тик %s: %s != %s" % (t, mine, their)
        return "OK", ""
    if len(digests) != len(ref):
        return "FAIL", "длина %d != %d" % (len(digests), len(ref))
    for i, (mine, theirs) in enumerate(zip(digests, ref)):
        if mine != theirs:
            return "FAIL", "тик %d: %s != %s" % (i + 1, mine, theirs)
    return "OK", ""


# ----------------------------- линтер пака ----------------------------------

VALID_OPS = ("set", "add", "sub", "mul", "div", "clamp",
             "create_relation", "remove_relation", "emit")
VALID_PHASES = range(0, 8)


def lint_pack(names, smoke_ticks=20, smoke_agents=8):
    """Проверка пака (или слияния паков) без привязки к сценам.
    names: имена через запятую; при более чем одном — проверяется
    merged-пак (оверлей обязан идти после базового). Возвращает ошибки.

    Слои проверки:
      1. схема: pack_id, overlay-инварианты, правила (id/фаза/эффекты), дублей;
      2. реестр мер: каждое поле/константа/таблица описана, и наоборот;
      3. компиляция: все формулы парсятся и проходят закон мер (load_pack;
         оверлеи — против слияния, см. load_pack/merge_loaded);
      4. smoke-прогон: короткая безэвентная сцена на каждом профиле —
         ошибки времени исполнения (нет поля, индекс вне таблицы) до сцен.
    """
    names = [n.strip() for n in names.split(",") if n.strip()]
    errs = []
    loaded = []
    for name in names:
        path = os.path.join(HERE, "packs", name + ".json")
        if not os.path.isfile(path):
            raise SystemExit("пак не найден: %s" % path)
        try:
            loaded.append(kernel.load_pack(path))
        except kernel.KernelError as e:
            errs.append("%s: компиляция/закон мер: %s" % (name, e))
            loaded.append({"pack_id": name, "rules": []})
    if errs:
        return errs
    if len(loaded) == 1:
        if loaded[0].get("overlay"):
            return ["оверлей без базового пака: передайте базовый первым, "
                    "например --lint-pack minin,%s" % names[0]]
        pack = loaded[0]
    else:
        try:
            pack = kernel.merge_loaded(loaded)
        except kernel.KernelError as e:
            return ["слияние: %s" % e]
    has_overlay = any(p.get("overlay") for p in loaded)
    base = loaded[0]
    pid = pack.get("pack_id")
    if not pid or not isinstance(pid, str):
        errs.append("нет pack_id")
        pid = "?"
    if not has_overlay:
        for sec in ("types", "world_init", "agent_template"):
            if not base.get(sec):
                errs.append("нет %s (для базового пака обязателен)" % sec)
    for p in loaded:
        pp = p.get("pack_id")
        if not pp or not isinstance(pp, str):
            errs.append("пак без pack_id в наборе %r" % names)
        if p.get("overlay") and (p.get("world_init") or p.get("agent_template")):
            errs.append("оверлей %r не может определять world_init/agent_template" % pp)

    # --- правила ---
    seen_ids = set()
    for r in pack.get("rules", []):
        rid = r.get("id", "?")
        if rid in seen_ids:
            errs.append("дубль id правила: %r" % rid)
        seen_ids.add(rid)
        if r.get("phase") not in VALID_PHASES:
            errs.append("правило %r: фаза %r вне 0..7" % (rid, r.get("phase")))
        if r.get("event") and r.get("phase") != 4:
            errs.append("правило %r: событийное правило должно быть в фазе 4" % rid)
        if r.get("kind", "world") not in ("world", "per_agent"):
            errs.append("правило %r: kind=%r (world|per_agent)" % (rid, r.get("kind")))
        for eff in r.get("do", []):
            op = eff.get("op")
            if op not in VALID_OPS:
                errs.append("правило %r: неизвестный эффект %r" % (rid, op))
                continue
            if op in ("set", "add", "sub", "mul", "div", "clamp") and not eff.get("target"):
                errs.append("правило %r (%s): нет target" % (rid, op))
            if op == "clamp" and not ("lo" in eff and "hi" in eff):
                errs.append("правило %r (clamp): нет lo/hi" % rid)
            if op in ("create_relation", "remove_relation"):
                if eff.get("kind") not in kernel.RELATION_KINDS:
                    errs.append("правило %r: kind связи %r вне 7 видов" % (rid, eff.get("kind")))
                if not eff.get("to"):
                    errs.append("правило %r (%s): нет to" % (rid, op))

    # --- реестр мер против секций (в merged-паке — против слияния) ---
    ne = pack.get("nature_env", {})
    fields = ne.get("fields", {})
    cfg_nat = ne.get("cfg_nature", {})
    tbl_nat = ne.get("tables_nature", {})
    consts = dict(pack.get("constants", {}))
    tables = dict(pack.get("tables", {}))
    for pk, pv in pack.get("profiles", {}).items():
        if "consts" in pv:
            consts.update(pv["consts"])
        else:
            consts.update({k: v for k, v in pv.items() if k not in ("consts", "tables")})
        tables.update(pv.get("tables", {}))
    for k in consts:
        if k not in cfg_nat:
            errs.append("константа %r не описана в cfg_nature" % k)
    for k in cfg_nat:
        if k not in consts:
            errs.append("cfg_nature %r не имеет константы" % k)
    for k in tables:
        if k not in tbl_nat:
            errs.append("таблица %r не описана в tables_nature" % k)
        v = tables[k]
        if not (isinstance(v, list) and v and all(isinstance(x, int) for x in v)):
            errs.append("таблица %r: не непустой список целых" % k)
    for k in tbl_nat:
        if k not in tables:
            errs.append("tables_nature %r не имеет таблицы" % k)
    for k in pack.get("world_init", {}):
        if ("world." + k) not in fields:
            errs.append("поле мира %r не описано в nature_env.fields (world.%s)" % (k, k))
    for k in pack.get("agent_template", {}):
        if ("agent." + k) not in fields:
            errs.append("поле агента %r не описано в nature_env.fields (agent.%s)" % (k, k))
    if not pack.get("digest_legacy") and not has_overlay:
        errs.append("нет digest_legacy (для базового пака обязателен)")

    # --- smoke-прогон: короткая безэвентная сцена на каждом профиле ---
    if not errs and pack.get("profiles"):
        for prof in sorted(pack["profiles"]):
            try:
                eng = kernel.Engine(loaded, {"scene_id": "lint:%s" % pid,
                                             "packs": names, "profile": prof,
                                             "seed": 42, "n_agents": smoke_agents,
                                             "ticks": smoke_ticks})
                eng.run(digest_mode="kernel", digest_ticks=[smoke_ticks])
            except kernel.KernelError as e:
                errs.append("smoke профиль %r: %s" % (prof, e))
            except ZeroDivisionError:
                errs.append("smoke профиль %r: деление на ноль" % prof)
    return errs


def run_lint(names):
    errs = lint_pack(names)
    if errs:
        print("%s lint FAIL (%d)" % (names, len(errs)))
        for e in errs:
            print("   ! %s" % e)
        return 1
    print("%s lint OK" % names)
    return 0


def main():
    ap = argparse.ArgumentParser(description="CLI универсального ядра песочницы")
    ap.add_argument("--scene", help="id сцены, например S1")
    ap.add_argument("--all", action="store_true", help="все сцены из scenes/")
    ap.add_argument("--packs", default="minin", help="имена паков через запятую")
    ap.add_argument("--digest-mode", choices=["legacy", "kernel"], default="legacy")
    ap.add_argument("--digest-ticks", help="контрольные тики kernel-дайджеста через запятую")
    ap.add_argument("--check", help="путь к эталону (lab/golden_p3.json или golden_kernel.json)")
    ap.add_argument("--write-golden", help="записать новый эталон (freeze-guard: поверх существующего — exit 3)")
    ap.add_argument("--lint-pack", help="проверить пак(и) через запятую: схема, закон мер, smoke-прогон профилей")
    ap.add_argument("--agents", type=int, default=None)
    ap.add_argument("--ticks", type=int, default=None)
    ap.add_argument("--seed", type=int, default=None)
    args = ap.parse_args()

    if args.lint_pack:
        raise SystemExit(run_lint(args.lint_pack))

    sids = scene_ids(args.all, args.scene)
    packs = load_packs(args.packs)

    results = []
    golden_out = {"format": GOLDEN_FORMAT, "digest_mode": args.digest_mode,
                  "kernel_version": kernel.KERNEL_VERSION, "scenes": {}}

    for sid in sids:
        scene = load_scene(sid)
        if args.agents:
            scene["n_agents"] = args.agents
        if args.ticks:
            scene["ticks"] = args.ticks
        if args.seed is not None:
            scene["seed"] = args.seed

        if args.digest_mode == "kernel":
            ticks = ([int(x) for x in args.digest_ticks.split(",")]
                     if args.digest_ticks else control_ticks(sid))
            digests = run_scene(scene, packs, "kernel", digest_ticks=ticks)
            golden_out["scenes"][sid] = {
                "profile": scene.get("profile"),
                "packs": scene.get("packs"),
                "seed": scene.get("seed", 42),
                "n_agents": scene.get("n_agents", 100),
                "ticks": ticks,
                "digests": digests,
            }
            if args.check:
                gold = load_golden(args.check)
                status, detail = check_against(sid, digests, gold)
                print("%s kernel %s %s" % (sid, status, detail))
                results.append((sid, status, detail))
            else:
                print("%s kernel: %s" % (sid, " ".join(digests)))
                results.append((sid, "WRITE", ""))
            continue

        digests = run_scene(scene, packs, "legacy")
        if args.write_golden:
            golden_out["scenes"][sid] = digests
            print("%s legacy: %s тиков, %s" % (sid, len(digests), digests[-1]))
            results.append((sid, "WRITE", ""))
            continue

        if args.check:
            gold = load_golden(args.check)
            if sid not in gold:
                print("%s SKIP нет в эталоне" % sid)
                results.append((sid, "SKIP", ""))
                continue
            status, detail = check_against(sid, digests, gold)
            print("%s %s %s" % (sid, status, detail))
            results.append((sid, status, detail))
        else:
            print("%s: %d тиков, итог %s" % (sid, len(digests), digests[-1]))
            results.append((sid, "OK", ""))

    if args.write_golden:
        if os.path.isfile(args.write_golden) and os.path.getsize(args.write_golden) > 0:
            # freeze-guard: существующий непустой эталон защищён от перезаписи
            raise SystemExit(3)
        os.makedirs(os.path.dirname(os.path.abspath(args.write_golden)), exist_ok=True)
        with open(args.write_golden, "w", encoding="utf-8") as f:
            json.dump(golden_out, f, ensure_ascii=False, indent=1)
            f.write("\n")
        print("записан эталон: %s (%d сцен)" % (args.write_golden, len(golden_out["scenes"])))

    bad = [r for r in results if r[1] == "FAIL"]
    if bad:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
