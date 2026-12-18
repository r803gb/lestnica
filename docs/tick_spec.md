# Спецификация тика ядра «Лестница» — v1 (базовая)
Документ для `docs/tick_spec.md` в репозитории. Основание: правки 63, 65, 67 (сводная).
Предназначение: готовое задание для реализации Rust-ядра (недели 3-4) и протокол сверки с оракулом.

## 1. Инварианты (нарушение = баг)
1. Детерминизм: одинаковый сид и конфиг -> побитово одинаковая траектория и дайджесты.
2. Целочисленная арифметика, fixed point, SCALE = 10^6. Никаких float ни в ядре, ни в оракуле.
3. Все значения неотрицательные; деление — floor. Отрицательных промежуточных значений быть не должно.
4. Порядок полей фиксирован и не меняется без одновременного изменения эталона (по правке).
5. Константы — только из configs/tick.json; в ядре констант времени нет.

## 2. Состояние (v1)
- world: tick (u64), pool (i64, ресурс мира E), debt (i64), memory (i64, M_cr).
- agent (порядок по индексу, возрастанию): potential (i64), activity (i64), shadow (i64).
- Начальные значения: pool=900_000, debt=1_000_000, memory=900_000;
  agent: potential = 800_000 + (state % 200_000), activity=0, shadow=0,
  где state — xorshift64 от seed (0 заменяется на 1), обновляется перед каждым агентом по индексу.

## 3. RNG: xorshift64
x ^= x << 13; x ^= x >> 7; x ^= x << 17; (потеря старших битов — по умолчанию в u64).
Эталон Python: та же последовательность с маской 2^64-1. Сверка: первый агент S1 совпадает.

## 4. Порядок обновления за тик (v1 — совпадает с текущей реализацией)
Тик t (t = 1..T):
1. Событие: сцена содержит event(t)? — класс события вычисляется заранее, до апдейтов.
2. Обновление агентов по индексам 0..N-1, для каждого агента в порядке полей:
   a. potential := potential - potential * FORGET / SCALE + ACTIVITY_BASE
   b. activity := activity + ACTIVITY_BASE
   c. shadow := shadow + (GROWTH * FORGET) / SCALE / N   (N = число агентов)
3. Мировые агрегаты, в порядке:
   a. excess := GROWTH
   b. pool := pool - excess * DRAIN / SCALE * N ; если pool < 100_000 -> pool := 100_000
   c. memory := memory - memory * FORGET / SCALE + 1
4. Применение события (§6).
5. Вычислить дайджест состояния (§5), записать в траекторию сцены.

Константы v1: FORGET=20, GROWTH=30, DRAIN=2, ACTIVITY_BASE=5, SCALE=10^6.
(Плейсхолдеры каркаса; содержательные формулы правок 63/67 приходят на неделях 3-4 —
порядок и дисциплина остаются, константы заменяются конфигом.)

## 5. Дайджест: FNV-1a 64
h0 = 0xcbf29ce484222325; для каждого байта: h ^= b; h *= 0x100000001b3 (mod 2^64).
Байты little-endian i64/u64. Порядок: tick, pool, debt, memory, затем по агентам:
potential, activity, shadow. Результат: %016x.

## 6. События v1
- crisis: pool := 600_000; memory := min(memory + 150_000, SCALE);
  для каждого агента: potential := min(potential + 150_000 / N, SCALE); shadow := shadow / 2 (floor).
- circulation: debt := debt / 2 (floor); memory := min(memory + 100_000, SCALE).

## 7. Протокол оракула (lab/oracle_p2.py)
- Сцены: S1 { } (спокойная), S2 {50: crisis}, S3 {40: circulation},
  S4 {30: crisis, 60: circulation} (каскад), S5 {20: crisis, 80: crisis} (двойной удар).
- Параметры: seed=42, N=100 агентов, T=100 тиков.
- Заморозка: python3 lab/oracle_p2.py --write — ДОБАВЛЯЕТ только отсутствующие сцены;
  существующие сцены проверяются до записи: расхождение — ошибка, запись запрещена (exit 3).
- Сверка: python3 lab/oracle_p2.py -> ORACLE OK / FAIL (первый расходящийся тик).

## 8. Приёмочные критерии (недели 3-4)
1. Rust-ядро: digest(tick) == digest Python-оракула для всех сцен, все тики, ubuntu и windows.
2. cargo test --locked зелёный в CI обоих раннеров; golden.txt совпадает.
3. Медианная дивергенция M_cr (Python-эталон vs тик-уровень) < 2% — константа divergence_threshold в tick.json.
4. Правки эталонов — только через правки концепта (правка 65, регламент).

## 9. Константы конфига (правки 63/67, configs/tick.json)
tick_minutes=15; ticks_per_day=96; generation_days=4; night_days=2; morning_days=2;
crisis_per_macrocycle=1; crisis_jitter=0.15; crisis_night_class_share=0.85;
spontaneous_share=0.15; carrier_timer_days=[3.5,5.5]; reset_p_per_macrocycle=0.2;
divergence_threshold=0.02.
