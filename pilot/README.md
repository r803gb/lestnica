# Пилот DSL «Лестница» — шаги 1–2 правки 68 (сверены с каноном)

Цель: доказать, что ограниченный DSL (вариант E из обсуждения ядра) воспроизводит
legacy-механику v2/v3/v3.1 бит-в-бит. Все формулы переписаны из спецификации в пак
`packs/minin.json`; каркас (лаборатория) — только RNG, порядок фаз, дайджест,
инициализация.

**Статус (19.12.2026): СВЕРЕНО.** Все 20 сцен сходятся бит-в-бит с эталонами
репозитория `r803gb/lestnica` (ветка main):

- v2: S6–S15 (10 сцен × 100 тиков) ↔ `lab/golden_p3.json` — OK;
- v3: L1–L6 (6 × 10 000 тиков) ↔ `lab/golden_p4.json` — OK;
- v3.1: M1–M4 (4 × 10 000 тиков) ↔ `lab/golden_p5.json` — OK.

Канон семантики — оракулы репозитория: `lab/oracle_p2.py` … `oracle_p5.py`
(там же golden-файлы; сами оракулы воспроизводят свои golden без расхождений).

## Состав

```
configs/tick.json      — конфиг (схема v2; секции v2_thin, v3_macrocycle, npc_classes)
lab/dsl_eval.py        — evaluator: парсер строковых выражений, floor-деление,
                         агрегаты, закон меры (проверка природы M/I/V/B на загрузке)
lab/run_pilot.py       — каркас: xorshift64, фазы 0–5, FNV-1a-64, сцены, CLI
packs/minin.json       — ВСЕ формулы v2/v3/v3.1 в DSL-правилах
golden/                — сюда кладутся golden_p3.json / golden_p4.json / golden_p5.json
```

## Запуск

```bash
python3 lab/run_pilot.py --mode v2  --scene S6                 # печать хешей сцены
python3 lab/run_pilot.py --mode v2  --scene S6 --dump-tick 50  # состояние на тике
python3 lab/run_pilot.py --mode v2  --all --check              # сверка с golden_p3.json
python3 lab/run_pilot.py --mode v3  --all --check              # golden_p4.json (~10 мин)
python3 lab/run_pilot.py --mode v31 --all --check              # golden_p5.json (~7 мин)
python3 lab/run_pilot.py --mode v2 --scene S6 --digest-pack raw  # кодировка полей u8/u16
```

Сверка: `--check` ищет первый расходящийся тик; дальше — `--dump-tick T` и
сверка полей с оракулом. `--write-golden out.json` пишет наш дайджест для
ручной сверки; перезапись существующих golden-файлов запрещена (freeze-guard,
exit 3) — эталоны не подгоняются под код.

## Канонические правила (сверено с oracle_p3/p4/p5)

- **RNG**: xorshift64 (13/7/17), state = seed or 1; по агенту — один вызов на
  инициализацию, дальше seed-независимая динамика.
- **Инициализация**: potential = 800 000 + (state % 200 000); **km_type =
  state % 4** — тот же вызов RNG, что и potential (НЕ по индексу). activity =
  shadow = contract_debt = soul_tier = path = 0; world: pool = 900 000,
  debt = 1 000 000, memory = 900 000, epoch = omen_residue = thin_tension = 0.
  assembly — из assembly_init_light/dark по КМ; маски — км-маски; в v3.1 жрецу
  и магу добавляется бит 2 (однократно, при инициализации).
- **Классы v3.1**: class_of(idx%10): 0→элита(1), 1→жрец(2), 2→маг(3),
  иначе народ(0). В дайджесте v3.1 поле class стоит ПОСЛЕ km_type. В дайджесте
  хранится именно маппнутое значение 0..3, не сырой остаток.
- **Чертоги (v3+)**: ch = ((t−1) % 10 000) // 625; night = 1 при t > 5000.
  Множители hearts_* на прирост; pool_regen прибавляется к регенерации пула.
  Сцена L6 (no_hearts): все Чертоги 100, pool_regen = 10 (= C_POOL_REGEN,
  прибавляется всегда).
- **Фаза 1 (v2)**: potential −= potential·20//SCALE + 5; activity =
  min(activity + 5, 1M); shadow += activity//20; dark_gain =
  ((shadow·10M)//SCALE)·km_dark//100; light_gain = (potential//1000)·km_light//100;
  clamp только верх (1M), decay нет.
- **Фаза 1 (v3+)**: potential −= potential·20//SCALE + (5·h_pot)//100;
  activity = min(activity + ((5·h_act)//100)·cls_act//100, 1M);
  shadow: inc = activity//60, dec = shadow//1000 (у мага ×130//100),
  delta = ((inc−dec)·h_shadow)//100, shadow = max(shadow+delta, 0);
  dark: base = ((shadow·300)//SCALE)·km_dark//100, gain = base·h_dark//100
  (у мага ×130//100), decay = dark//10 000, dark = clamp(gain−decay, 0, 1M);
  light: base = (potential//10 000)·km_light//100, gain = base·h_light//100
  (у жреца ×130//100), decay = light//10 000, light = clamp(gain−decay, 0, 1M).
- **Фаза 2**: v2 — pool = max(pool − 0, 100k); v3 — pool = min(max(pool − 6,
  100k) + 10 + h_pool_regen, 1M) (верхний кап ЕСТЬ, порядок: сначала пол, потом
  кап); memory = memory − memory·20//SCALE + h_memory//100 (v2: +1);
  omen_residue = max(res − 500, 0) — ДО событий.
- **thin_tension**: v2 — (Σ max(0, d−l)) // N, считается в фазе 2 (до событий);
  v3 — (Σ(l+d)) // (2N), считается в фазе 4 (после событий; кризис halving
  assembly_dark успевает повлиять).
- **События (фаза 3)**: кризис: pool = 600k; memory = min(mem+150k, 1M);
  bump = 150k//N = 1500; potential = min(pot+1500, 1M); shadow //= 2; в v3
  assembly_dark //= 2 (в v2 НЕ трогается). Циркуляция: debt //= 2;
  memory = min(mem+100k, 1M). Знамение: residue = min(res+50k, 1M); sees по
  маскам; реакции по km_type: R: memory += 1000 + 1000·priest_pct//100
  (жрец), light += 1000 (все R); МГ: dark += 1000 + 1000·mage_pct//100
  (маг), light += 1000 + 1000·mage_pct//100 (МАГИЧЕСКИЙ БОНУС И НА СВЕТ —
  не только на тьму), shadow += 500; У: light += 500, dark += 500; МТ — слеп.
  В bump НЕ входит множитель Чертогов (чистый omen_bump = 1000).
- **Слив (drain)**: loss = min(target.pot, 200k); target.pot −= loss;
  gain = loss·700k//SCALE; hunter.pot = min(hunter+gain, 1M);
  target.contract_debt += 50k; target.shadow += 5k. Сцена S15: пары
  (t, (t+1)%100), t = 15, 30, 45, 60, 75, 90.
- **Эпоха**: epoch += 1 (эпоха чисто счётчик).
- **Фаза 4**: soul_tier по max(l,d): <700k→0, <900k→1, иначе 2; path:
  l>d→1, d>l→2, иначе 0.
- **Дайджест**: все поля 8 байт little-endian; v2: tick, pool, debt, memory,
  epoch, omen_residue, thin_tension + агенты (potential, activity, shadow,
  km_type, light_mask, sound_mask, assembly_light, assembly_dark, soul_tier,
  path, contract_debt); v3 добавляет ch, night перед агентами; v3.1 — class
  после km_type.

## Ошибки реконструкции, найденные при сверке (история правок)

1. km_type был idx%4 → канон: state%4 (тот же RNG-вызов, что и potential).
2. У pool в v3 не было верхнего кэпа и порядок пол/кап был слит в один max →
   канон: min(max(pool−6, 100k) + regen, 1M).
3. tt_v3 считался в фазе 2 → канон: фаза 4, формула Σ(l+d)//(2N)
   (не Σ((l+d)//2)//N — сумма после усечения отличается от усечения суммы).
4. Знамения: был множитель Чертогов (hearts('omen')) → канон: чистый
   omen_bump; бонус мага в МГ действует и на свет (не только на тьму).
5. S15: пары (t−1→t) → канон: (t, (t+1)%100).
6. Дайджест v3.1: class в конце хвоста → канон: сразу после km_type.
7. Класс: хранился сырой idx%10 → канон: маппинг {0:элита,1:жрец,2:маг,иначе
   народ} со значениями 0..3; доп. бит масок — жрецу и магу.
8. L6 (no_hearts): pool_regen считался 0 → канон: 10 (C_POOL_REGEN).

## Закон меры в пилоте

- Природы полей: M (Явь: potential, activity, shadow, pool, debt, contract_debt,
  omen_shadow_inc, drain_*), I (Навь: assembly_light/dark, omen_residue,
  thin_tension, omen_residue_gain/decay, soul_tier thresholds), V (мера:
  константы, делители, множители Чертогов/KM/классов), B (маски).
- Умножение требует хотя бы одну сторону V — смешение M×I запрещено.
- Деление — только на V; в выражениях делители всегда из конфига.
- Природа проверяется при загрузке пака; ошибка — пак не загружается.
- Типизация resonance реализована в шаге 2 (`resonance(a, b)`: I|V → V, M запрещён). Конвертер manifest (тождество M→I до юбилея) — шаг 3.

# Шаг 2: частотный слой v4 (оракул lab/oracle_p6.py)

```
lab/oracle_p6.py      — оракул v4: реестр частот, R[16][16], доминанты Прави,
                        канал меры, вертикаль (heart/crown), барабан, осадок,
                        Судья; сцены K0–K6; CLI
lab/oracle_p6_ref.py  — референс v3.1: дамп тиков 1/2500/5000/9999/10000
                        сцены M1 канона oracle_p5 (V31_REF); используется
                        деградационным тестом --degrade-check
configs/tick_v4.json  — конфиг v4: R16, доминанты, носители, вырождение
lab/golden_p6.sha256  — контрольная сумма эталона golden_p6.json
```

**Статус (19.12.2026): СВЕРЕНО.** Деградационный тест: вырождение v4 → v3.1
бит-в-бит на сцене M1 (тики 1/2500/5000/9999/10000) — условие правки 68 §10:
все частоты в полосе 1, R=100, доминанты 1, носители выключены → механика
сводится к канону v3.1. Содержательные проверки K1–K6 — OK. Сверка K0–K6 с
эталоном `golden_p6.json` — бит-в-бит (эталон не в репо; контрольная сумма в
`lab/golden_p6.sha256`).

Примечание о реконструкции: первый коммит оракула был обрезан (в репо попала
только первая часть); в текущем виде lab/oracle_p6.py — полный файл (899
строк), сверенный с локальной сборкой байт-в-бит, а референс
lab/oracle_p6_ref.py представлен dict-литералом V31_REF (сверен с дампом
оригинала бит-в-бит).

## Запуск шага 2

```bash
python3 lab/oracle_p6.py --degrade-check                          # вырождение v4 -> v3.1
python3 lab/oracle_p6.py --kcheck --all                           # проверки K1–K6
python3 lab/oracle_p6.py --all --check                            # сверка с golden_p6.json
python3 lab/oracle_p6.py --scene K2 --check --golden=/abs/path/golden_p6.json
python3 lab/oracle_p6.py --all --write-golden golden_p6.json      # заморозка (freeze-guard)
```

В `--golden` знак `=` обязателен (значение пути). Коды выхода: 1 — FAIL
(печатается первый расходящийся тик), 2 — эталон не найден или не уточнена
сцена, 3 — попытка перезаписать замороженный эталон.

Контрольная сумма эталона: `sha256sum lab/golden_p6.json` ==
`3448a41ad062bf3bddcf847536de3f20e2e205c29bb57c34714509b1aac91824`
(см. `lab/golden_p6.sha256`).

## Если хеши не сошлись

1. Сверить правило с фактическим оракулом (`lab/oracle_p3.py` … `oracle_p5.py`).
2. Прогон обоих до первого расхождения и сравнение полей — надёжнее догадок.
3. Не подгонять эталоны: расхождение — это правка формул пакa, не golden.

## Что дальше (по правке 68)

Шаг 2 выполнен: частотный слой v4 собран в оракуле lab/oracle_p6.py; вырождение
в v3.1 подтверждено (DEGRADE), сцены K0–K6 сверены с golden_p6.json. Следующий
шаг — шаг 3 (правка 69): П2-полный — агентный слой + оракул: реальные агенты с
вертикалью, носители как постоянный фон (broadcast), юбилей и долговое списание.
Затем — старт каркаса Rust-ядра.
