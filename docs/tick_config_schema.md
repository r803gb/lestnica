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