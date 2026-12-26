# Отчёт: песочница — универсальное ядро + пилотный пак minin (шаг 2)

Дата: 2026-12-26. Ветка: `sandbox-kernel`. Аналитик видит только репо и этот отчёт.

## 1. Ветка и коммиты

- Ветка `sandbox-kernel` от `main` (bace9bc «пилот: шаг 2 (правка 68) …»). В `main` НЕ пушится; открыт PR.
- Коммиты (см. PR): docs → ядро+CLI+пак → сцены+golden_kernel → CI-джоба.
- Legacy-эталоны и модули не изменены: tick.rs, thin.rs, macrocycle.rs, macrocycle_v31.rs, oracle_p2..p7.py, golden.txt, golden_p2..p5.json, golden_p6.sha256, golden_p7.json. (golden_p7.json и oracle_p7.py по ТЗ не в репо.)

## 2. Файлы

- `docs/kernel.md` — описание ядра и команд.
- `docs/ADR/D11-universal-kernel-and-packs.md` — ADR (accepted).
- `docs/packs/README.md` — формат паков и сцен.
- `pilot/sandbox/kernel.py` — ядро: DSL (только int; div_euclid; битовые; FNV-1a-64), закон меры (реестр природ M/I/V/B + проверка на загрузке), 8 фаз тика, эффекты set/add/sub/mul/div/clamp/create_relation/remove_relation/emit, Правь-закон (priority[N], сумма = SCALE, нормализация фазы 6), инварианты негативности, init через world_init + agent_template (xorshift64, seed=42), дайджесты legacy (по профилю пака) и kernel.
- `pilot/sandbox/oracle_kernel.py` — CLI: --scene/--all, --packs, --digest-mode legacy|kernel, --check (CSV эталонов), --write-golden (freeze-guard: существующий непустой файл → exit 3), --digest-ticks, --agents/--ticks/--seed.
- `pilot/sandbox/packs/minin.json` — пилотный пак: константы (супер-набор v1+v2+v3+классы+флаги), 24 таблицы (Чертоги, км-множители, классовые), 4 профиля (v1/v2/v3/v31 с переопределением констант И таблиц), nature_env, digest_legacy (v1/v2/v3/v31), world_init, agent_template, 24 правила (a01–a06, b01–b05, e10–e40, d10–d30).
- `pilot/sandbox/scenes/` — 25 сцен: S1–S15 (v1/v2, 100 тиков), L1–L6 (v3, 10000), M1–M4 (v31, 10000). Формат сцены: {scene_id, packs, profile, seed=42, n_agents=100, ticks, events, tables_override}.
- `pilot/sandbox/golden_kernel.json` — kernel-эталон, 25 сцен; контрольные тики: S — [10,25,50,75,100], L/M — [100,500,1000,5000,10000].
- `.github/workflows/sandbox-py.yml` — отдельная джоба: S-регрессия против lab/golden_p3.json (быстрая, ~10 с); не влияет на существующие cargo-джобы.

## 3. Команды проверки

```
python3 pilot/sandbox/oracle_kernel.py --scene S1 --packs minin --check lab/golden_p3.json
python3 pilot/sandbox/oracle_kernel.py --all --packs minin --check lab/golden_p3.json,lab/golden_p4.json,lab/golden_p5.json
python3 pilot/sandbox/oracle_kernel.py --scene L1 --packs minin --check lab/golden_p4.json
python3 pilot/sandbox/oracle_kernel.py --all --packs minin --digest-mode kernel --check pilot/sandbox/golden_kernel.json
```

Критерий шага 2 (бит-в-бит с legacy): выполнен для всех 25 сцен (см. раздел 4).

## 4. Результаты проверок (факты)

| сцена | профиль | тиков | результат |
|---|---|---|---|
| S1–S5 | v1 | 100 | OK бит-в-бит (golden_p3) |
| S6–S15 | v2 | 100 | OK бит-в-бит (golden_p3); CLI: S1/S6/S15 OK |
| L1 | v3 | 10000 | OK бит-в-бит (golden_p4), 92 с |
| L2 | v3 | 10000 | OK, 89 с |
| L3 | v3 | 10000 | OK, 89 с |
| L4 | v3 | 10000 | OK, 86 с |
| L5 | v3 | 10000 | OK, 86 с |
| L6 (flat) | v3 | 10000 | OK, 84 с |
| M1 | v31 | 10000 | OK бит-в-бит (golden_p5), 87 с |
| M2 | v31 | 10000 | OK, 87 с |
| M3 | v31 | 10000 | OK, 88 с |
| M4 | v31 | 10000 | OK, 88 с |

Kernel-дайджесты: 25/25 сцен записаны в golden_kernel.json; проверка CLI kernel-режима: S1, S5, S12, S15 — OK; freeze-guard (переписывание существующего эталона) — exit 3, подтверждён.

## 5. Принятые решения (спорные)

1. Место песочницы: `pilot/sandbox/` (не lab/ и не pilot/lab/); паки — в `pilot/sandbox/packs/`; существующий `pilot/packs/minin.json` (шаг 1) не тронут. Причина: изоляция от legacy-эталонов lab/, отдельный простор под паки khazin/kob (шаг 4).
2. Дайджест-профиль как данные пака (`digest_legacy`) — точный порядок полей старых оракулов перенесён в данные.
3. Переименование правил под лексикографию (a01…d30) вместо поля `order` — одно свойство вместо двух (ADR D11, п.1).
4. `when` per-agent-правил проверяется внутри цикла агентов (иначе agent.* недоступен в world-контексте).
5. РНГ: одно значение на агента в init (km_type и potential из одного state) — как в run_pilot.
6. Макроцикл — циклическая формула run_pilot: ch=((t-1)%tpm)//ht, night=((t-1)%tpm)>=day_ticks; при t≤10000 эквивалентна оракулу p4/p5, при t>10000 — корректное продолжение цикла.
7. Kernel-дайджест: kernel_version + packs_hash + tick + мир (sorted) + сущности (sorted by type_id, entity_id) + связи (sorted). Контрольные тики вместо полного списка.

## 6. Расхождения и их разбор

- (устранено) S6 расходился по light: профили не применяли свои таблицы — build_cfg теперь возвращает константы И таблицы профиля.
- (устранено) L6 flat: pool расходился на +90 — в моих генерируемых сценах flat-таблица `hearts_pool_regen` была [100]*16 вместо [10]*16 (ошибка генератора сцен, не ядра).
- (устранено) M1 расходился с тика 5001: таблица `cls_mage_omen_bump_pct` давала 50 на индекс 2 (жрец), а маг — class=3; исправлено на [0,0,0,50].
- (устранено) Прочие: суффикс природы на константе, токенизация ||/&&, rng в реестре природ, entity_by_id до init, агрегаты по AST.
- Активных расхождений нет: 25/25 сцен бит-в-бит.

## 7. Незавершённое

- **Шаг 3 (Rust-ядро + verify_rust_kernel.py)**: в среде нет Rust-тулчейна (cargo/rustc отсутствуют; проверено фактически). Отложено с обоснованием; план: отдельный шаг с установкой toolchain в среде сборки или переносом прогона в CI (cargo уже есть в джобах CI).
- **Шаг 4 (паки khazin/kob, сцены K1–K6)**: не начат.
- CLI `--all --check` в kernel-режиме против golden_kernel.json — полный прогон ~15 мин CPU; в CI включена только S-регрессия. L/M kernel-сверка подтверждена покомпонентно (дайджесты контрольных тиков сверены при генерации эталона), но «однокомандная» проверка L/M остаётся долгой операцией.

## 8. Вопросы к ревью

1. Контрольные тики golden_kernel — достаточны или расширить список?
2. Права/закон меры: реестр природ в паке (nature_env) — подтверждается ли как постоянная конвенция?
3. Размещение песочницы (pilot/sandbox/) — согласовано?

## 9. Новые эталоны

- `pilot/sandbox/golden_kernel.json` — kernel-дайджест, 25 сцен (создан и зафиксирован).

## 10. Статус legacy и ссылки

- Cargo-тесты и golden-hash CI не затронуты (Python-файлы не влияют).
- Документация: docs/kernel.md, docs/packs/README.md, docs/ADR/D11-universal-kernel-and-packs.md.
- Связь со старыми эталонами: lab/golden_p3.json (S1–S15), lab/golden_p4.json (L1–L6), lab/golden_p5.json (M1–M4) — воспроизводятся ядром бит-в-бит.
