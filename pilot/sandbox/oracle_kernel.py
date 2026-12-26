#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""oracle_kernel.py — CLI универсального ядра песочницы.

Назначение:
  - прогон сцены через ядро (kernel.py) в legacy-режиме дайджеста
    (воспроизведение эталонов lab/golden_p3/p4/p5.json бит-в-бит);
  - прогон в kernel-режиме дайджеста на контрольных тиках
    (запись/проверка pilot/sandbox/golden_kernel.json).

Примеры:
  python3 pilot/sandbox/oracle_kernel.py --scene S1 --packs minin --check lab/golden_p3.json
  python3 pilot/sandbox/oracle_kernel.py --all --packs minin --check lab/golden_p3.json
  python3 pilot/sandbox/oracle_kernel.py --all --packs minin \
      --digest-mode kernel --write-golden pilot/sandbox/golden_kernel.json
  python3 pilot/sandbox/oracle_kernel.py --all --packs minin \
      --digest-mode kernel --golden pilot/sandbox/golden_kernel.json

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
    """CSV-список эталонов сливается: lab/golden_p3.json,lab/golden_p4.json,...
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


def main():
    ap = argparse.ArgumentParser(description="CLI универсального ядра песочницы")
    ap.add_argument("--scene", help="id сцены, например S1")
    ap.add_argument("--all", action="store_true", help="все сцены из scenes/")
    ap.add_argument("--packs", default="minin", help="имена паков через запятую")
    ap.add_argument("--digest-mode", choices=["legacy", "kernel"], default="legacy")
    ap.add_argument("--digest-ticks", help="контрольные тики kernel-дайджеста через запятую")
    ap.add_argument("--check", help="путь к эталону (lab/golden_p3.json или golden_kernel.json)")
    ap.add_argument("--write-golden", help="записать новый эталон (freeze-guard: поверх существующего — exit 3)")
    ap.add_argument("--agents", type=int, default=None)
    ap.add_argument("--ticks", type=int, default=None)
    ap.add_argument("--seed", type=int, default=None)
    args = ap.parse_args()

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
