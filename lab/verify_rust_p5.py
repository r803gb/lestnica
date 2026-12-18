# -*- coding: utf-8 -*-
"""Сверка Rust (macrocycle_v31::run_scene_macro_v31) с golden_p5.json."""
import json, subprocess, sys, os


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    repo_root = os.path.dirname(here)
    golden_path = os.path.join(here, "golden_p5.json")
    if not os.path.exists(golden_path):
        print("ОШИБКА: golden_p5.json не найден — сначала: python3 lab/oracle_p5.py --write")
        return 2
    with open(golden_path) as f:
        golden = json.load(f)

    proc = subprocess.run(
        ["cargo", "run", "-p", "lestnica-cli", "--", "p5"],
        capture_output=True, text=True, cwd=repo_root,
    )
    if proc.returncode != 0:
        print("ОШИБКА: cargo run failed (%d)" % proc.returncode)
        print(proc.stderr[-3000:])
        return 3

    computed = {}
    for line in proc.stdout.splitlines():
        parts = line.strip().split()
        if len(parts) != 3: continue
        name, idx_s, digest = parts
        try: idx = int(idx_s) - 1
        except ValueError: continue
        computed.setdefault(name, [None] * 10000)
        if 0 <= idx < 10000:
            computed[name][idx] = digest

    ok = True
    for name in sorted(golden.keys()):
        g = golden[name]
        c = computed.get(name)
        if c is None:
            print("FAIL %s: нет в выводе Rust" % name); ok = False; continue
        if c != g:
            ok = False
            diffs = [i + 1 for i, (a, b) in enumerate(zip(c, g)) if a != b]
            first = diffs[0] if diffs else "?"
            print("FAIL %s: первый расходящийся тик %s (всего %d)" % (name, first, len(diffs)))
            if diffs:
                i = diffs[0] - 1
                print("  Rust  : %s" % c[i])
                print("  Golden: %s" % g[i])

    if ok:
        print("RUST P5 OK (сцен: %d)" % len(golden))
        return 0
    print("RUST P5 FAIL")
    return 1


if __name__ == "__main__":
    sys.exit(main())