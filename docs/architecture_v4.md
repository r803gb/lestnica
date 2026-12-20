# Архитектура частотного слоя v4 (шаг 2, правка 68)

Документ фиксирует механику частотного слоя v4 в том виде, в каком она
реализована в `lab/oracle_p6.py` и `configs/tick_v4.json`. Все правила P1–P11 —
утверждённый дизайн правки 68; формулы — сверенные с эталоном (сцены K0–K6).

## 1. Место слоя

Шаг 2 заменяет «вырожденную частоту» пилота (шаг 1: все сигналы — знамение
с omen_bump) на реальный частотный слой: реестр частот 16 полос, R-таблица
резонанса, доминанты Прави, канал меры, полоса приёма, вертикаль, барабан,
осадок, Судья. Вырожденная механика v3.1 сохраняется как предельный случай
(§16) — это условие преемственности правки 68.

## 2. Космокон

Космокон — источник всех частотных таблиц. В оракуле два варианта:

- `_k_cosmo` — рабочий: R-таблица (§3), доминанты (§5), field_freq, km_freq,
  heart_freq, пороги приёма, параметры вертикали/осадка/власти (§7–§13),
  6 носителей (§4);
- `_degenerate_cosmo` — вырожденный: R=100 во всех ячейках, доминанты 1/1,
  все field_freq = 1, km_freq = [1,1,1,1], носителей нет (carriers: []),
  judge_mode = 0.

Ключи космокона (рабочий, канон `configs/tick_v4.json`):

| ключ | значение |
|---|---|
| n_freq | 16 |
| resonance | R-таблица 16×16 (§3) |
| dominant_day / dominant_night | [1]×16 / [2]×16 |
| field_freq | light:1, potential:1, memory:1, activity:0, shadow:2, dark:2, pool_regen:2, omen:2 |
| km_freq | [0,1,2,0] (МТ→0, R→1, МГ→2, У→0) |
| heart_freq | 1 (частота Чертогов — используется в шаге 3) |
| accept_min_res | 50 |
| heart_open_min / crown_open_min | 1 / 1 |
| heart_init / crown_init | 1 000 000 / 1 000 000 |
| residue_decay / possession_decay | 300 / 200 |
| power_possession_gain | 300 000 |
| judge_slot_init / judge_mode | 1 / 1 |
| carriers | 6 шт. (§4) |

## 3. R-таблица

R[f][dom] — lookup процентов (I9): резонанс полосы f с доминантой dom.
Канон: диагональ R[i][i] = 130; a == 0 или b == 0 → 100; чёт/нечёт не
совпадают (a%2 != b%2) → 60; R[1][2] = R[2][1] = 30; остальные → 110.
R=100 — тождество (переход в вырождение, §16).

## 4. Сигналы и носители

Полосы: 0..15, частотный номер бита 1<<b. Носители — постоянный источник
сигналов (broadcast); в шаге 2 носители как фон НЕ активны (это шаг 3), они
участвуют только через события `omen`/`seduce` — события указывают полосу
(частоту) и амплитуду сигнала.

Регистр носителей в конфиге (для шага 3): id 0..2 — полюс +1, классы
народ/элита/жрец, freq 1, амплитуды 500 000 / 400 000 / 300 000;
id 3..5 — полюс −1, freq 2, те же классы и амплитуды.

## 5. Доминанты Прави

dominant_day = [1]×16, dominant_night = [2]×16: днём резонанс считается с
доминантой 1, ночью — с 2. Доминанта входит в lookup R[f][dom] (§6).

## 6. Канал меры

Мера сигнала: eff = amplitude * res // 100, где res = R[f][dom] (f — полоса
сигнала, dom — доминанта фазы суток). Приём требует res >= accept_min_res
(= 50). bump знамения — чистый (без множителя Чертогов), как в каноне v3.1.

## 7. Полоса приёма и вертикаль

P1. Полоса приёма: open_mask = light_mask | sound_mask; сигнал полосы b
открыт, если open_mask & (1<<b). Канон v3.1: знамение — бит 1 (значение 2);
МТ слеп (маски 0 — сигнал не принят).

P5. Вертикаль: агент несёт якоря heart (сердце) и crown (венец), init = 1M
(SCALE), порог открытости — 1. connection вычисляется так: 0 — «серый»
(judge_slot == 0), 1 — обычная связь, 2 — «одержим» (possession > 0).

## 8. Барабан

P8. drum_mask |= bit принятого сигнала; drum_light += eff (свет, полюс +1)
или drum_dark += eff (тьма, полюс −1); содержимое барабана НЕ затухает (I15).
Барабан копит принятое по маскам и мерам за всё время наблюдения.

## 9. Мера приёма

P3. eff = amplitude * res // 100 (см. §6). Резонанс ниже порога → сигнал
отвергнут: он не попадает в барабан (§8) и обрабатывается по §10.

## 10. Ночная конвертация света

P6. Отвергнутый сигнал (res < 50) распределяется по вертикали и времени
суток:

- ночью, полоса открыта и heart >= 1 → world.memory += eff (потолок SCALE):
  свет, не принятый в узком смысле, идёт в общую память;
- ночью, полоса открыта, heart < 1 → shadow += eff; assembly_dark =
  min(dark+eff, SCALE) (перелив в тень и тьму);
- полоса закрыта (любое время) → agent.residue += eff;
- днём отвергнутый свет → residue += eff.

## 11. Осадок

P9. agent.residue затухает на residue_decay (300) за тик, possession — на
possession_decay (200) за тик (с полом 0). world.omen_residue: +50 000 на
каждое событие знамения (ДО per-agent-обработки), затухание в фазе 2:
omen_residue = max(omen_residue − 500 * R[2][dom] // 100, 0) — канал меры
через R-таблицу по полосе 2 и текущей доминанте.

## 12. Судья

P10. Кризис применяется только к агентам с judge_slot != 0 (серые, connection
0, — пропускаются: они получают только potential bump, shadow //= 2,
dark //= 2 — общий механизм, не персональный суд). На рубеже эпох
(ev_epoch): world.memory = min(world.memory + world.omen_residue // 2,
SCALE) и world.omen_residue = 0 — осадок мира конвертируется в память эпохи.

## 13. Власть

P11. ev_power: только при connection == 1 — possession =
min(possession + 300 000, SCALE). Одержимость даёт власть; серые (connection
0) и «одержим до события» (connection 2) не получают прироста.

Circulation (долговое списание) из v4 УДАЛЕНА: это юбилей, шаг 3.

## 14. События

- `crisis` (v4): CRISIS_POOL = 600 000 (pool), CRISIS_INJECT = 150 000
  (bump = 150 000 // N на агента, только для judge_slot != 0; серым —
  potential bump + shadow//2 + dark//2), shadow //= 2, dark //= 2.
- `epoch`: epoch += 1; конвертация осадка мира в память (§12).
- `omen`: полоса f = params.freq (иначе 1), амплитуда = params.amplitude
  (иначе cfg.omen_bump); eff = ampl * res // 100; приём (§6); при отказе —
  ночная конвертация (§10); при приёме — барабан (§8) и классовые реакции:
  R — memory += eff + eff*priest_pct//100 (жрец), light += eff;
  МГ — dark += eff + eff*mage_pct//100 (маг), light += eff +
  eff*mage_pct//100 (на свет ТОЖЕ), shadow += 500 (omen_shadow_inc);
  У — light += eff//2, dark += eff//2; МТ — ничего.
- `seduce`: полоса 2, амплитуда 400 000 (SEDUCE_AMPL); res; eff;
  res < 50 → residue += ampl (весь сигнал — отвергнутый); полоса закрыта →
  пропуск; приём → барабан: drum_mask |= bit; ночью drum_dark += eff,
  днём drum_light += eff.
- `drain` (P7): если target.heart >= 1: loss = min(target.potential, 200 000);
  target.potential −= loss; hunter.potential = min(hunter + loss*700 000 //
  SCALE, SCALE); target.contract_debt += 50 000; target.shadow += 5 000;
  иначе loss = 0, побочных нет.
- `power`: §13.
- `patch`: a.update(params.fields) — манипуляция полей агента/мира.

## 15. Сцены K0–K6

- K0 (DEGRADE): n=100, 10 000 тиков, M1_EVENTS {5000: crisis, 5001/5501/…
  (шаг 500) omen, 10000: epoch} — вырожденный космокон.
- K1: n=3, 10 000 тиков, без событий — фоновая динамика, сборка барабана:
  на 10 000 assembly_dark == SCALE, assembly_light < SCALE.
- K2 (seduce): n=1, 6000 тиков, seduce на 20 и 5200; агент 0: km 3, маски 15.
  На 20: residue == 400 000, барабан пуст; на 6000: drum_dark == 520 000,
  drum_mask & 4, residue == 0.
- K3 (drain/heart): n=2, 400 тиков: drain (hunter 0 → target 1) на 100,
  patch heart=0 агенту 1 на 200, drain на 300. losses = [200 000, 0],
  contract_debt == 50 000 на тике 300, улов = 140 000.
- K4 (ночная конвертация): n=2, 5200 тиков, omen (freq 1, ampl 1 000 000)
  на 5100; агент 0: heart=0, km 3, маски 15. eff = 300 000;
  dark/shadow >= 225 000 (eff*3//4); память: pred = min(m0 − m0*20//SCALE +
  eff, SCALE), дельта = 179 710.
- K5 (power): n=2, 300 тиков, power на 100/150/200 (target 0/1/0);
  агент 1: judge_slot=0. p0 == 300 000, p1 == 0, повторный power не растит.
- K6 (эпоха/осадок): n=2, 6000 тиков: crisis на 5000, patch residue 100 000
  агенту 0 на 5999, epoch на 6000; агенты 800 000 potential, km 0, класс 0,
  маски 15, assembly 400 000/300 000; агент 1: judge_slot=0. На 4000/4999
  агенты идентичны (12 полей v3.1), на 5050 различны; на 6000 residue
  слотового == 0, world memory дельта > 40 000 (≈49 983).

## 16. Вырождение и деградационный тест

Условие правки 68 §10: при вырожденном космоконе (все частоты 1, R = 100,
доминанты 1, носители выключены) механика v4 сводится к канону v3.1 бит-в-бит.
Тест: `python3 lab/oracle_p6.py --degrade-check` — сцена M1, дамп тиков
1/2500/5000/9999/10000 сверяется с V31_REF из `lab/oracle_p6_ref.py`
(дампы канонического oracle_p5, сверены с lab/golden_p5.json бит-в-бит).
Статус: DEGRADE OK.

## 17. Дайджест v4

digest_v4: фиды tick, pool, debt, memory, epoch, omen_residue, thin_tension,
ch, night + по агенту AGENT_FIELDS_V4 (20 полей): 12 полей v3.1
(potential, activity, shadow, km_type, light_mask, sound_mask,
assembly_light, assembly_dark, soul_tier, path, contract_debt, class) +
(heart, crown, possession, residue, drum_mask, drum_light, drum_dark,
judge_slot). Каждое поле — 8 байт little-endian; общий хеш — FNV-1a-64,
seed FNV0 = 0xcbf29ce484222325.

## 18. Инварианты и закон меры

- Все поля — i64; деление — только на положительные константы (div_euclid);
  верхний кэп SCALE = 1 000 000 (потолок 1M).
- Приросты памяти/тьмы/света — только через min(..., SCALE); decay перед
  приростом (кроме omen_residue: gain до per-agent, decay в фазе 2).
- Природы (закон меры): M — matter-поля (potential, activity, shadow,
  assembly_dark, pool, debt, contract_debt, residue, possession, drum_*),
  I — info-поля (assembly_light, world.memory, omen_residue, thin_tension),
  V — меры (амплитуды, проценты, decay-константы), B — маски. Мера приёма
  инициируется только через резонанс R (lookup процентов), без умножения
  M×I.
- Детерминизм: один RNG-вызов на инициализацию; seed = 42 по умолчанию.

## 19. DSL: resonance

`resonance(a, b)` в lab/dsl_eval.py: lookup R-таблицы космокона
(ctx.cfg.cosmo.resonance); если космокон не задан (v2/v3 паки) —
возвращает 100 (тождество). Аргументы — I или V; M запрещён законом меры.
Резонанс вне диапазона R — ошибка загрузки пака.

## 20. CLI oracle_p6.py

```
--scene K2            — запустить сцену K2
--all                 — все сцены K0–K6
--check               — сверка с эталоном (нужен --golden)
--golden=PATH         — путь к golden_p6.json (знак = обязателен)
--write-golden PATH   — запись эталона (без --all/--scene → exit 2;
                        если файл существует → freeze-guard, exit 3)
--degrade-check       — деградационный тест против oracle_p6_ref.V31_REF
--kcheck              — содержательные проверки: K0 → check_degrade,
                        остальные → check_scene
--dump-tick N         — дамп состояния на тике
--seed 42  --n N      — seed и размер (перекрыть из сцены)
```

Коды выхода: 1 — FAIL (печатается первый расходящийся тик), 2 — эталон не
найден / не уточнена сцена, 3 — попытка перезаписать замороженный эталон.

## 21. Связь с шагом 3

Шаг 3 (правка 69) — П2-полный: агентный слой + оракул — реальные агенты с
вертикалью (§7), носители как постоянный фон (broadcast, §4), юбилей и
долговое списание (вместо circulation, §13). Затем — Rust-ядро.

## 22. Состав файлов

```
lab/oracle_p6.py      — оракул v4 (§1–§15, §17–§20)
lab/oracle_p6_ref.py  — референс v3.1 (V31_REF) для деградационного теста
configs/tick_v4.json  — конфиг v4 (§2–§4)
lab/golden_p6.sha256  — контрольная сумма эталона
lab/dsl_eval.py       — конвертер resonance (§19)
```
