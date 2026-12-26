# Универсальное ядро песочницы (kernel-1)

Статус: пилот (шаг 2 ТЗ «Песочница — универсальное ядро + пилотный пак minin»)
ADR: docs/ADR/D11-universal-kernel-and-packs.md

## Что это

`pilot/sandbox/kernel.py` — интерпретатор декларативной модели мира, которая
пошагово воспроизводит все существующие legacy-режимы (v1, v2, v3, v3.1) как
**данные в паке**, а не как код. Точка перехода от копий кода (run_pilot,
oracle_p3..p5) к единому исполняемому описанию:

- **DSL** — целочисленный язык формул: только `int` (FNV-случайность даёт V),
  арифметика `+ - * / %` (деление евклидово, взятие остатка согласовано с
  делением), битовые `& |`, сравнения, `and/or/not`;
  вызовы: `if/min/max/clamp/abs/sign/fnv/manifest/resonance/pick/cfg/hearts/km/cls/sum_agents/avg_agents/count_agents`.
  Float, строки, массивы, циклы и ввод-вывод в формулах запрещены.
- **Закон меры** (реестр природ): M (мера/ресурс, насыщаемый по SCALE=10^6),
  I (показатель, агрегаты, счётчики), V (множители/константы), B (биты/маски).
  Проверяется на этапе загрузки пака: умножение требует V-сторону, деление —
  только на V, M+I запрещено, арифметика однородна по природе. Суффиксы
  `#M/#I/#V/#B` — только у литералов.
- **8 фаз тика**: 0 пре-тик (макроцикл ch/night), 1 Явь, 2 Навь, 3 мосты,
  4 события, 5 отношения, 6 нормализация приоритетов, 7 производные.
- **Порядок исполнения**: правила сортируются по `(phase, rule_id)`;
  в фазе 4 — сначала правила без `event`, затем события сцены по порядку
  сцены, для каждого события — правила с `event == type` по `(rule_id, entity_id)`.
- **Init**: `world_init` + `agent_template` (порядок полей = порядок
  зависимостей); РНГ — xorshift64 с seed=42, одно значение RNG на агента.
- **Права**: Правь-закон каркаса — `world.priority[N]` с суммой = SCALE (N=6);
  нормализация приоритетов в фазе 6; инварианты негативности для M-полей.
- **Слияние паков**: сцена может загружать несколько паков (`packs: ["minin", "overlay_x"]`);
  приоритет — у последнего в списке, init — только у базового, правила —
  конкатенация + сортировка, повторная проверка закона мер против слитого
  реестра (см. docs/packs/authoring.md, разд. 8).
- **Два режима дайджеста**:
  - `legacy` — профили `digest_legacy` из пака (v1/v2/v3/v31): поля и порядок
    точно как в старых оракулах; критерий — бит-в-бит совпадение с
    `lab/golden_p3/p4/p5.json`;
  - `kernel` — стабильный дайджест ядра: `kernel_version` + `packs_hash` +
    tick + поля мира (sorted) + сущности (sorted by type_id, entity_id,
    поля sorted, списки поэлементно) + связи (sorted by from, to, kind).

## Файлы

| путь | назначение |
|---|---|
| `pilot/sandbox/kernel.py` | ядро: DSL, закон меры, движок, дайджесты, слияние паков |
| `pilot/sandbox/oracle_kernel.py` | CLI: прогон/проверка/запись эталонов, `--lint-pack` |
| `docs/packs/authoring.md` | принципы создания паков (пошаговый процесс, типичные ошибки) |
| `pilot/sandbox/packs/minin.json` | пилотный пак (все режимы v1/v2/v3/v31) |
| `pilot/sandbox/packs/overlay_demo.json` | демо-оверлей (конвенции слияния) |
| `pilot/sandbox/scenes/S*.json`, `L*.json`, `M*.json`, `D1.json` | сцены (25 + сцена слияния) |
| `pilot/sandbox/golden_kernel.json` | эталон kernel-дайджеста (контрольные тики) |
| `docs/sandbox_report.md` | отчёт шага 2 |

## Команды

```
# полная legacy-регрессия против старых эталонов (25 сцен)
python3 pilot/sandbox/oracle_kernel.py --all --packs minin \
    --check lab/golden_p3.json,lab/golden_p4.json,lab/golden_p5.json

# kernel-дайджест на контрольных тиках (запись нового эталона;
# freeze-guard: существующий файл защищён — exit 3)
python3 pilot/sandbox/oracle_kernel.py --all --packs minin \
    --digest-mode kernel --write-golden pilot/sandbox/golden_kernel.json

# проверка против kernel-эталона
python3 pilot/sandbox/oracle_kernel.py --all --packs minin \
    --digest-mode kernel --check pilot/sandbox/golden_kernel.json

# проверка пака без привязки к сценам (схема, реестр мер, smoke-прогон профилей);
# оверлей линтится в слиянии с базой
python3 pilot/sandbox/oracle_kernel.py --lint-pack minin
python3 pilot/sandbox/oracle_kernel.py --lint-pack minin,overlay_demo

# сцена слияния (демо-оверлей)
python3 pilot/sandbox/oracle_kernel.py --scene D1 --packs minin,overlay_demo --digest-mode kernel --digest-ticks 10
```

## Контрольные тики

- S-сцены (100 тиков): 10, 25, 50, 75, 100
- L/M-сцены (10000 тиков): 100, 500, 1000, 5000, 10000

## Ограничения

- Шаг 3 (Rust-ядро + verify_rust_kernel.py) в этом шаге не выполнен: в
  песочнице нет Rust-тулчейна (cargo/rustc отсутствуют); обоснование и план —
  в docs/sandbox_report.md.
- legacy-модули и эталоны (tick.rs, thin.rs, macrocycle*.rs, oracle_p2..p7.py,
  golden*.json, golden_p6.sha256) не изменены.
