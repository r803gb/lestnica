# Схема конфига тика «Лестница» — `configs/tick.json`

Версия формата: **v2** (2026-12-18).
Правило: значения — целые, кроме явно помеченных `float` (только в конфиге, в ядро попадают как целые через отдельную правку).
Поля `_comment_*` — это комментарии. Парсеры (`crates/core/src/config.rs`, `lab/oracle_p3.py`) их игнорируют.

---

## 1. Время и календарь (правки 63/67)

| Поле | Тип | Дефолт | Назначение | Влияние |
|---|---|---|---|---|
| `tick_minutes` | int | 15 | Длительность тика | 96 тиков/сутки; правка 63 |
| `ticks_per_day` | int | 96 | Тиков в сутках | Не меняется без правки |
| `generation_days` | int | 4 | Поколение, дни | Калибровка P2 |
| `night_days` | int | 2 | Ночь, дни | Знамения — только в ночи |
| `morning_days` | int | 2 | Утро, дни | 33–50% в зависимости от раскладки |

## 2. Кризисы и макроцикл

| Поле | Тип | Дефолт | Назначение |
|---|---|---|---|
| `crisis_per_macrocycle` | int | 1 | 1 кризис на макроцикл |
| `crisis_jitter` | float | 0.15 | Джиттер ±15% |
| `crisis_night_class_share` | float | 0.85 | 85% — ночной класс |
| `spontaneous_share` | float | 0.15 | 15% — стихийный |

## 3. Носитель и сброс

| Поле | Тип | Дефолт | Назначение |
|---|---|---|---|
| `carrier_timer_days` | [float;2] | [3.5, 5.5] | Таймер смены носителя |
| `reset_p_per_macrocycle` | float | 0.2 | Вероятность сброса |

## 4. П2: порог сходимости

| Поле | Тип | Дефолт | Назначение |
|---|---|---|---|
| `divergence_threshold` | float | 0.02 | M_cr < 2% при шаге ≤ 1 дня |

## 5. `v2_thin` — полная космология Минина (S6–S15)

### 5.1. Агент

| Поле | Тип | Дефолт | Формула / влияние |
|---|---|---|---|
| `activity_cap` | int | 1_000_000 | `activity = min(activity + 5, cap)` |
| `shadow_div` | int | 20 | `shadow += activity / div` |
| `assembly_dark_rate` | int | 10_000_000 | `dark += (shadow * rate / SCALE) * mult[km] / 100` |
| `assembly_light_div` | int | 1000 | `light += (potential / div) * mult[km] / 100` |
| `km_dark_mult` | [int;4] | [50,80,130,100] | Проценты по КМ: МТ / Р / МГ / У |
| `km_light_mult` | [int;4] | [100,130,100,100] | Проценты по КМ |
| `assembly_init_light` | [int;4] | [200k,500k,300k,400k] | Старт light по КМ |
| `assembly_init_dark` | [int;4] | [100k,200k,400k,300k] | Старт dark по КМ |
| `km_light_mask` | [int;4] | [1,3,15,15] | Битовые маски восприятия (свет) |
| `km_sound_mask` | [int;4] | [1,1,7,15] | Битовые маски (звук) |
| `soul_tier_low` | int | 700_000 | Порог tier=1 |
| `soul_tier_high` | int | 900_000 | Порог tier=2 |

### 5.2. Знамения (`omen`)

| Поле | Тип | Дефолт | Формула / влияние |
|---|---|---|---|
| `omen_residue_gain` | int | 50_000 | `+gain` при событии, `min(..., SCALE)` |
| `omen_residue_decay` | int | 500 | `−decay` каждый тик, `max(..., 0)` |
| `omen_bump` | int | 1_000 | Прибавка к assembly (R/MG/U) |
| `omen_shadow_inc` | int | 500 | Прибавка к shadow (только MG) |
| `omen_mask_light` | int | 2 | Бит знамения (свет) |
| `omen_mask_sound` | int | 2 | Бит знамения (звук) |

### 5.3. Слив (`drain`)

| Поле | Тип | Дефолт | Формула |
|---|---|---|---|
| `drain_loss` | int | 200_000 | `loss = min(target.potential, drain_loss)` |
| `drain_gain_rate` | int | 700_000 | `gain = loss * rate / SCALE` (70%) |
| `contract_debt_inc` | int | 50_000 | `target.contract_debt += inc` |
| `drain_shadow_inc` | int | 5_000 | `target.shadow += inc` |

---

## 6. Кто читает

| Константа | Rust v1 (`tick.rs`) | Rust v2 (`thin.rs`) | Python (`oracle_p3.py`) |
|---|---|---|---|
| v1-константы (`FORGET`, `GROWTH`, …) | ✅ | ✅ (legacy) | ✅ (legacy) |
| `v2_thin` | — | ✅ | ✅ |
| Поля `_comment_*` | — | — | — |

**Правило:** добавление новой v2-константы — это правка формата. Меняем `configs/tick.json` + `config.rs` (Default + parse) + `thin.rs` (использование) + `oracle_p3.py`. Без сверки `ORACLE OK` / `RUST P3 OK` бит-в-бит — не коммитим.

## 7. `v3_macrocycle` — макроцикл и 16 Чертогов

### 7.1. Временная сетка

| Поле | Тип | Дефолт | Назначение |
|---|---|---|---|
| `ticks_per_macrocycle` | int | 10000 | Длина макроцикла |
| `day_ticks` | int | 5000 | Длина дня Сварога |
| `heart_ticks` | int | 625 | Длина одного Чертога |
| `crisis_tick` | int | 5000 | Тик кризиса (граница день→ночь) |
| `epoch_tick` | int | 10000 | Тик epoch (граница ночь→день) |
| `omen_first_tick` | int | 5001 | Первое знамение в ночи |
| `omen_step` | int | 500 | Шаг знамений |

### 7.2. Множители Чертогов (по 16 значений, целые проценты)

| Поле | Дефолт | Смысл |
|---|---|---|
| `hearts_light` | [120,100,100,130,90,100,100,80, 90,100,100,70,100,100,90,80] | Множитель light_gain |
| `hearts_dark` | [90,100,80,100,130,110,100,120, 130,110,100,110,100,110,130,110] | Множитель dark_gain |
| `hearts_shadow` | [100,100,100,100,130,110,100,110, 130,120,100,110,110,100,100,120] | Множитель shadow_delta |
| `hearts_potential` | [110,130,100,100,100,100,110,100, 100,100,120,100,100,115,100,110] | Множитель potential прироста |
| `hearts_activity` | [100,110,115,100,100,100,100,100, 100,120,100,100,100,115,100,100] | Множитель activity |
| `hearts_pool_regen` | [10,20,10,10,5,5,15,5, 5,5,20,5,5,10,5,5] | Абсолютная добавка/тик к pool |
| `hearts_memory` | [100,100,110,110,100,120,100,100, 100,100,100,100,100,100,100,120] | Множитель memory-прироста |
| `hearts_omen` | [100,100,100,110,100,100,100,120, 100,100,100,100,120,100,110,130] | Множитель omen-реакции |

### 7.3. Константы калибровки B1

| Поле | Дефолт | Смысл |
|---|---|---|
| `shadow_div` | 60 | Делитель для shadow_inc |
| `shadow_decay_div` | 1000 | Делитель для shadow_decay |
| `assembly_dark_rate` | 300 | Темп роста dark |
| `assembly_light_div` | 10000 | Делитель light_gain |
| `assembly_decay_div` | 10000 | Делитель распада assembly |
| `pool_regen` | 10 | Базовая регенерация pool/тик |
| `crisis_dark_div` | 2 | Во сколько раз кризис сбрасывает dark |

## 8. `npc_classes` — NPC-классы (v3.1)

| Поле | Тип | Дефолт | Смысл |
|---|---|---|---|
| `elite_activity_mult` | int | 130 | Множитель activity для элиты (%) |
| `priest_light_mult` | int | 130 | Множитель light_gain для жрецов (%) |
| `mage_dark_mult` | int | 130 | Множитель dark_gain для магов (%) |
| `mage_shadow_decay_mult` | int | 130 | Множитель shadow_decay для магов (%) |
| `priest_memory_bonus_pct` | int | 50 | % к memory-прибавке при omen у жрецов |
| `mage_omen_bump_pct` | int | 50 | % к omen_bump у магов |
| `priest_mage_extra_light_mask` | int | 2 | Доп. бит в light_mask для жрецов и магов |
| `priest_mage_extra_sound_mask` | int | 2 | Доп. бит в sound_mask для жрецов и магов |

Класс определяется детерминированно от индекса агента: `idx % 10` → 0=элита, 1=жрец, 2=маг, иначе=народ (10/10/10/70).
## lab/calib/calib_v3_n1000.py — калибровочный инструмент

Не эталон, не в CI. Используется для проверки устойчивости средних
при N=1000/2000 и сравнения v3 vs v3.1. Запуск:
  python3 lab/calib/calib_v3_n1000.py            # N=1000, оба варианта
  python3 lab/calib/calib_v3_n1000.py 2000       # N=2000
  python3 lab/calib/calib_v3_n1000.py 1000 v3    # только v3
  python3 lab/calib/calib_v3_n1000.py 1000 v31   # только v3.1