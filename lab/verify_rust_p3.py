# -*- coding: utf-8 -*-
"""Сверка Rust v2 (thin::run_scene) с Python-эталоном golden_p3.json.
Запускает: cargo run -p lestnica-cli -- p3
Ожидает в выводе строки: <scene> <tick> <digest>
Печатает: RUST P3 OK / RUST P3 FAIL (первый расходящийся тик)
"""
import json, subprocess, sys, os


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    repo_root = os.path.dirname(here)
    golden_path = os.path.join(here, "golden_p3.json")
    if not os.path.exists(golden_path):
        print("ОШИБКА: golden_p3.json не найден — сначала: python3 lab/oracle_p3.py --write")
        return 2
    with open(golden_path) as f:
        golden = json.load(f)

    proc = subprocess.run(
        ["cargo", "run", "-p", "lestnica-cli", "--", "p3"],
        capture_output=True, text=True, cwd=repo_root,
    )
    if proc.returncode != 0:
        print("ОШИБКА: cargo run failed (код %d)" % proc.returncode)
        print("--- stderr ---")
        print(proc.stderr[-3000:])
        return 3

    computed = {}
    for line in proc.stdout.splitlines():
        parts = line.strip().split()
        if len(parts) != 3:
            continue
        scene, idx_s, digest = parts
        try:
            idx = int(idx_s) - 1
        except ValueError:
            continue
        computed.setdefault(scene, [None] * 100)
        if 0 <= idx < 100:
            computed[scene][idx] = digest

    ok = True
    for scene in sorted(golden.keys()):
        g_list = golden[scene]
        c_list = computed.get(scene)
        if c_list is None:
            print("FAIL %s: отсутствует в выводе Rust" % scene)
            ok = False
            continue
        if c_list != g_list:
            ok = False
            diffs = [i + 1 for i, (a, b) in enumerate(zip(c_list, g_list)) if a != b]
            first = diffs[0] if diffs else "?"
            print("FAIL %s: первый расходящийся тик %s (всего %d расхождений)"
                  % (scene, first, len(diffs)))
            if diffs:
                i = diffs[0] - 1
                print("     Rust : %s" % c_list[i])
                print("     Golden: %s" % g_list[i])

    if ok:
        print("RUST P3 OK (сцен: %d)" % len(golden))
        return 0
    print("RUST P3 FAIL")
    return 1


if __name__ == "__main__":
    sys.exit(main())