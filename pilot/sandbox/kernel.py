# -*- coding: utf-8 -*-
"""Универсальное ядро «песочницы» (правка 68, шаг 1 док-фазы; v1).

Онтология: entity / field / relation / rule / event / pack / scene.
Ядро знает только сущности, поля, связи, правила и эффекты. Никаких слов
«элита», «ВОЗ», «тонкий план» — это данные паков (JSON).

Состав:
  - DSL целых выражений (примитивы + - * / % сравнения and or not, min max
    clamp abs sign if fnv(seed,tick), константы пака cfg('K'), табличные
    лукапы pick('table', idx), ссылки world.X / agent.X / player.X /
    target.X / hunter.X / entity(id).X, агрегаты sum_agents / avg_agents / count_agents);
  - атомарные эффекты: set add sub mul div clamp create_relation
    remove_relation emit;
  - 8 фиксированных фаз тика (0 пре-тик, 1 Явь, 2 Навь, 3 мосты, 4 события,
    5 отношения, 6 нормализация, 7 производные, 8 дайджест); внутри фазы
    порядок (rule_id, entity_id) — имена правил кодируют порядок;
  - дайджест FNV-1a-64: режим legacy (профили v1/v2/v3/v31 из пака —
    сверка с lab/golden_p3/p4/p5 бит-в-бит) и режим kernel (kernel_version
    + packs_hash + tick + world_fields + entities + relations).

Запрещено в DSL: float, строки (кроме имён таблиц), массивы, циклы, I/O.
Дерево выражений не Тьюринг-полно; детерминизм гарантирует порядок
(phase, rule_id, entity_id).
"""

import json
import os

SCALE = 1_000_000
I64_MAX = (1 << 63) - 1
M64 = (1 << 64) - 1
FNV_OFF = 0xcbf29ce484222325
KERNEL_VERSION = "kernel-1"

RELATION_KINDS = ("vassalage", "patronage", "ownership", "membership",
                  "contract", "covenant", "enmity")


class KernelError(Exception):
    pass


DSLError = KernelError


# ------------------------------- RNG: xorshift64 -----------------------------

def xs_next(x):
    """Закон каркаса: последовательный xorshift64 (init-поток)."""
    x &= M64
    if x == 0:
        x = 1
    x ^= (x << 13) & M64
    x ^= x >> 7
    x ^= (x << 17) & M64
    return x & M64


def div_euclid(a, b):
    """Деление Евклида: остаток >= 0. Эквивалент Rust i64::div_euclid."""
    q, r = divmod(a, abs(b))
    return q if b > 0 else -q


def fnv1a64_feed(h, data):
    """Питание FNV-1a-64: h ^= байт; h *= 0x100000001b3 (mod 2^64)."""
    for b in data:
        h ^= b
        h = (h * 0x100000001b3) & M64
    return h


def feed_i64(h, v):
    return fnv1a64_feed(h, int(v).to_bytes(8, "little", signed=True))


def feed_str(h, s):
    return fnv1a64_feed(h, s.encode("utf-8"))


# ---------------------------- токенизация -----------------------------------

_TOKEN_RE = None


def _token_re():
    global _TOKEN_RE
    import re
    if _TOKEN_RE is None:
        _TOKEN_RE = re.compile(
            r"(?:(?P<num>\d+)(?P<nat>\#[MIVB])?"
            r"|(?P<str>'[^']*')"
            r"|(?P<name>[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)"
            r"|(?P<op>==|!=|<=|>=|&&|\|\||[-+*/%()<>!|&,]))")
    return _TOKEN_RE


def tokenize(src):
    toks, i, n = [], 0, len(src)
    re_tok = _token_re()
    while i < n:
        if src[i].isspace():
            i += 1
            continue
        m = re_tok.match(src, i)
        if not m:
            raise KernelError("не могу разобрать фрагмент: %r" % src[i:i + 24])
        if m.group("num") is not None:
            nat = (m.group("nat") or "#V")[1]
            toks.append(("num", int(m.group("num")), nat))
        elif m.group("str") is not None:
            toks.append(("name", m.group("str")[1:-1], None))
        elif m.group("name") is not None:
            toks.append(("name", m.group("name"), None))
        else:
            o = m.group("op")
            toks.append(("op", {"&&": "and", "||": "or", "!": "not"}.get(o, o), None))
        i = m.end()
    toks.append(("end", "", None))
    return toks


# ------------------------------ парсер --------------------------------------

class Parser:
    def __init__(self, toks):
        self.t = toks
        self.i = 0

    def peek(self):
        return self.t[self.i]

    def next(self):
        tk = self.t[self.i]
        self.i += 1
        return tk

    def expect(self, kind, val=None):
        tk = self.next()
        if tk[0] != kind or (val is not None and tk[1] != val):
            raise KernelError("ожидалось %r, получено %r" % (val or kind, (tk[1], tk[2])))
        return tk

    def parse(self):
        e = self.p_or()
        self.expect("end")
        return e

    def p_or(self):
        e = self.p_and()
        while self._kw("or", "||"):
            e = ("or", e, self.p_and())
        return e

    def p_and(self):
        e = self.p_not()
        while self._kw("and", "&&"):
            e = ("and", e, self.p_not())
        return e

    def _kw(self, w, sym):
        tk = self.peek()
        if (tk[0] == "name" and tk[1] == w) or (tk[0] == "op" and tk[1] in (sym, w)):
            self.next()
            return True
        return False

    def p_not(self):
        tk = self.peek()
        if (tk[0] == "name" and tk[1] == "not") or (tk[0] == "op" and tk[1] == "not"):
            self.next()
            return ("not", self.p_not())
        return self.p_cmp()

    def p_cmp(self):
        e = self.p_add()
        tk = self.peek()
        if tk[0] == "op" and tk[1] in ("==", "!=", "<", "<=", ">", ">="):
            self.next()
            e = ("cmp", tk[1], e, self.p_add())
        return e

    def p_add(self):
        e = self.p_mul()
        while self.peek()[0] == "op" and self.peek()[1] in ("+", "-"):
            op = self.next()[1]
            e = ("op", op, e, self.p_mul())
        return e

    def p_mul(self):
        e = self.p_unary()
        while self.peek()[0] == "op" and self.peek()[1] in ("*", "/", "%", "&", "|"):
            op = self.next()[1]
            e = ("op", op, e, self.p_unary())
        return e

    def p_unary(self):
        if self.peek()[0] == "op" and self.peek()[1] == "-":
            self.next()
            return ("neg", self.p_unary())
        return self.p_primary()

    def p_primary(self):
        tk = self.next()
        if tk[0] == "num":
            return ("num", tk[1], tk[2])
        if tk[0] == "op" and tk[1] == "(":
            e = self.p_or()
            self.expect("op", ")")
            return e
        if tk[0] == "name":
            path = tk[1]
            if path == "entity" and self.peek()[0] == "op" and self.peek()[1] == "(":
                # entity(id).field — доступ к сущности по идентификатору
                self.next()
                id_expr = self.p_or()
                self.expect("op", ")")
                self.expect("op", ".")
                fld = self.next()
                if fld[0] != "name":
                    raise KernelError("entity(id).ожидается имя поля")
                return ("eref", id_expr, fld[1])
            if self.peek()[0] == "op" and self.peek()[1] == "(":
                self.next()
                args = []
                if not (self.peek()[0] == "op" and self.peek()[1] == ")"):
                    args.append(self.p_or())
                    while self.peek()[0] == "op" and self.peek()[1] == ",":
                        self.next()
                        args.append(self.p_or())
                self.expect("op", ")")
                return ("call", path, args)
            return ("ref", path)
        raise KernelError("неожиданный токен %r" % (tk,))


_EXPR_CACHE = {}


def parse_expr(src):
    """Парсинг с кэшем: AST строится один раз на загрузке пака."""
    ast = _EXPR_CACHE.get(src)
    if ast is None:
        ast = Parser(tokenize(src)).parse()
        _EXPR_CACHE[src] = ast
    return ast


# --------------------------- вычисление -------------------------------------

_CMP = {
    "==": lambda a, b: a == b, "!=": lambda a, b: a != b,
    "<": lambda a, b: a < b, "<=": lambda a, b: a <= b,
    ">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
}


def eval_node(nd, ctx):
    k = nd[0]
    if k == "num":
        return nd[1]
    if k == "ref":
        return _ref(nd[1], ctx)
    if k == "eref":
        return _eref(nd, ctx)
    if k == "neg":
        return -eval_node(nd[1], ctx)
    if k == "not":
        return int(eval_node(nd[1], ctx) == 0)
    if k == "or":
        return int((eval_node(nd[1], ctx) != 0) or (eval_node(nd[2], ctx) != 0))
    if k == "and":
        return int((eval_node(nd[1], ctx) != 0) and (eval_node(nd[2], ctx) != 0))
    if k == "cmp":
        return int(_CMP[nd[1]](eval_node(nd[2], ctx), eval_node(nd[3], ctx)))
    if k == "op":
        s, a, b = nd[1], eval_node(nd[2], ctx), eval_node(nd[3], ctx)
        if s == "+":
            return a + b
        if s == "-":
            return a - b
        if s == "*":
            return a * b
        if s == "/":
            return div_euclid(a, b)
        if s == "%":
            return a - div_euclid(a, b) * b
        if s == "&":
            return a & b
        if s == "|":
            return a | b
        raise KernelError("неизвестная операция %r" % s)
    if k == "call":
        return _call(nd[1], nd[2], ctx)
    raise KernelError("неизвестный узел %r" % (k,))


def _eref(nd, ctx):
    """entity(id).field — сущность по идентификатору (агенты: id == индекс)."""
    eid = eval_node(nd[1], ctx)
    ent = ctx["entity_by_id"].get(eid)
    if ent is None:
        raise KernelError("сущность не найдена: entity(%d).%s" % (eid, nd[2]))
    if nd[2] not in ent:
        raise KernelError("поле не найдено: entity(%d).%s" % (eid, nd[2]))
    return ent[nd[2]]


def _ref(path, ctx):
    if path == "SCALE":
        return SCALE
    if path == "n_agents":
        return ctx["n"]
    if path == "agent_idx":
        return ctx["idx"]
    if path == "tick":
        return ctx["world"]["tick"]
    if path == "rng":
        # Значение xorshift-потока init-фазы (одно на агента).
        return ctx["rng"]
    parts = path.split(".")
    head = parts[0]
    if head in ("agent", "player", "self", "target", "hunter"):
        d = ctx.get(head if head != "player" and head != "self" else "agent")
        if d is None:
            raise KernelError("нет контекста сущности для %r" % path)
        if len(parts) != 2 or parts[1] not in d:
            raise KernelError("поле не найдено: %r" % path)
        return d[parts[1]]
    if head == "world":
        if len(parts) != 2 or parts[1] not in ctx["world"]:
            raise KernelError("поле мира не найдено: %r" % path)
        return ctx["world"][parts[1]]
    raise KernelError("неизвестная ссылка: %r" % path)


def _call(name, args, ctx):
    if name == "if":
        return eval_node(args[1], ctx) if eval_node(args[0], ctx) != 0 else eval_node(args[2], ctx)
    if name == "min":
        return min(eval_node(args[0], ctx), eval_node(args[1], ctx))
    if name == "max":
        return max(eval_node(args[0], ctx), eval_node(args[1], ctx))
    if name == "clamp":
        x = eval_node(args[0], ctx)
        lo, hi = eval_node(args[1], ctx), eval_node(args[2], ctx)
        return lo if x < lo else (hi if x > hi else x)
    if name == "abs":
        return abs(eval_node(args[0], ctx))
    if name == "sign":
        v = eval_node(args[0], ctx)
        return (v > 0) - (v < 0)
    if name == "fnv":
        return _fnv_seed(args, ctx)
    if name == "manifest":
        # Конвертер M -> I (замысел -> проявление). Тождество; реальная
        # механика частотного слоя — шаг 2 правки 68 (resonance).
        return eval_node(args[0], ctx)
    if name == "resonance":
        a = eval_node(args[0], ctx)
        b = eval_node(args[1], ctx)
        cfg = ctx.get("cfg") or {}
        cosmo = cfg.get("cosmo")
        if cosmo is None:
            return 100
        rt = cosmo["resonance"]
        if not (0 <= a < len(rt) and 0 <= b < len(rt[0])):
            raise KernelError("resonance: частоты вне диапазона R-таблицы (%r, %r)" % (a, b))
        return rt[a][b]
    if name == "pick":
        # Универсальный лукап табличной константы пака: pick('имя', индекс)
        key = args[0]
        if key[0] != "ref":
            raise KernelError("pick() ожидает имя таблицы")
        tbl = ctx["tables"].get(key[1])
        if tbl is None:
            raise KernelError("таблица не найдена: %r" % key[1])
        idx = eval_node(args[1], ctx)
        if not (0 <= idx < len(tbl)):
            raise KernelError("pick: индекс вне диапазона %s(%r)" % (key[1], idx))
        return tbl[idx]
    if name in ("cfg", "hearts", "km", "cls"):
        key = args[0]
        if key[0] != "ref":
            raise KernelError("%s() ожидает имя" % name)
        if name == "cfg":
            tbl = ctx["cfg"]
            if key[1] not in tbl:
                raise KernelError("нет константы %s(%r)" % (name, key[1]))
            return tbl[key[1]]
        # Совместимые лукапы пилота шага 1; данные — в паке (tables).
        tables = ctx["tables"]
        if name == "hearts":
            tbl = tables.get("hearts_" + key[1])
        elif name == "km":
            tbl = tables.get("km_" + key[1] + "_mult")
        else:
            tbl = tables.get("cls_" + key[1])
        if tbl is None:
            raise KernelError("нет значения %s(%r)" % (name, key[1]))
        if name == "hearts":
            idx = ctx["world"].get("ch", 0)
        else:
            head = ctx.get("agent")
            if head is None:
                raise KernelError("%s(%r) вне контекста агента" % (name, key[1]))
            idx = head.get("km_type", 0) if name == "km" else head.get("class", 0)
        if not (0 <= idx < len(tbl)):
            raise KernelError("индекс вне диапазона %s(%r)=%d" % (name, key[1], idx))
        return tbl[idx]
    if name in ("sum_agents", "avg_agents", "count_agents"):
        return ctx["agg"](name, args[0], ctx)
    raise KernelError("неизвестная функция %r" % name)


def _fnv_seed(args, ctx):
    """fnv(seed, x): FNV-1a-64 от 8 байт x little-endian с инициализацией seed."""
    seed = eval_node(args[0], ctx) & M64
    x = eval_node(args[1], ctx)
    h = seed
    for b in int(x).to_bytes(8, "little", signed=True):
        h ^= b
        h = (h * 0x100000001b3) & M64
    return h


def eval_expr(src, ctx):
    return eval_node(parse_expr(src), ctx)


# --------------------- закон меры (проверка природы) ------------------------

class NatureEnv:
    """Природы полей/констант/таблиц для проверки пака на загрузке.

    M — материя (Явь), I — информация (Навь), V — мера (константа/число),
    B — маска (битовые операции).
    """

    def __init__(self, fields, cfg_nature, tables_nature):
        self.fields = fields          # {"agent.potential": "M", ...}
        self.cfg_nature = cfg_nature  # {"FORGET": "V", ...}
        self.tables_nature = tables_nature  # {"km_dark_mult": "V", ...}

    def ref(self, path):
        if path in ("SCALE", "n_agents", "agent_idx", "tick", "rng"):
            return "V"
        nat = self.fields.get(path)
        if nat is None:
            raise KernelError("поле не в реестре: %r" % path)
        return nat

    def cfg(self, key):
        if key not in self.cfg_nature:
            raise KernelError("константа не описана в реестре мер: %r" % key)
        return self.cfg_nature[key]

    def table(self, key):
        if key not in self.tables_nature:
            raise KernelError("таблица не описана в реестре мер: %r" % key)
        return self.tables_nature[key]


def _compat(a, b, what):
    if a == b:
        return a
    if a == "V":
        return b
    if b == "V":
        return a
    raise KernelError("смешение природ %s/%s в %s — нужен конвертер ядра" % (a, b, what))


def nature_of(nd, env):
    k = nd[0]
    if k == "num":
        return nd[2] or "V"
    if k == "ref":
        return env.ref(nd[1])
    if k == "eref":
        raise KernelError("entity(id) не описан в реестре мер — доступ по id запрещён на загрузке")
    if k == "neg":
        return nature_of(nd[1], env)
    if k in ("not", "or", "and"):
        return "V"
    if k == "cmp":
        _compat(nature_of(nd[2], env), nature_of(nd[3], env), "сравнении")
        return "V"
    if k == "op":
        s = nd[1]
        n1, n2 = nature_of(nd[2], env), nature_of(nd[3], env)
        if s in ("&", "|"):
            if n1 != "B" or n2 != "B":
                raise KernelError("битовые операции только для масок B (%s/%s)" % (n1, n2))
            return "B"
        if s in ("+", "-"):
            return _compat(n1, n2, "сложении")
        if s == "*":
            if n1 == "V":
                return n2
            if n2 == "V":
                return n1
            raise KernelError("умножение %s*%s запрещено — множитель должен быть V" % (n1, n2))
        if s in ("/", "%"):
            if n2 != "V":
                raise KernelError("делить можно только на меру V (получено %s)" % n2)
            return n1
        raise KernelError("неизвестная операция %r" % s)
    if k == "call":
        name, args = nd[1], nd[2]
        if name in ("sum_agents", "avg_agents"):
            return nature_of(args[0], env)
        if name == "count_agents":
            npr = nature_of(args[0], env)
            if npr != "V":
                raise KernelError("count_agents: предикат должен быть природы V (получено %s)" % npr)
            return "I"
        if name == "cfg":
            return env.cfg(args[0][1])
        if name == "pick":
            ntbl = env.table(args[0][1])
            nidx = nature_of(args[1], env)
            if nidx != "V":
                raise KernelError("pick: индекс должен быть V (получено %s)" % nidx)
            return ntbl
        if name in ("hearts", "km", "cls", "fnv", "sign"):
            if name == "hearts" and args[0][1] == "pool_regen":
                return "M"
            return "V"
        if name == "manifest":
            nx = nature_of(args[0], env)
            if nx != "M":
                raise KernelError("manifest ожидает природу M (получено %s)" % nx)
            return "I"
        if name == "if":
            return _compat(nature_of(args[1], env), nature_of(args[2], env), "ветках if")
        if name in ("min", "max"):
            n = "V"
            for a in args:
                n = _compat(n, nature_of(a, env), name)
            return n
        if name == "clamp":
            nx = nature_of(args[0], env)
            nb = nature_of(args[1], env)
            _compat(nx, nb, "clamp")
            return nx
        if name == "abs":
            return nature_of(args[0], env)
        if name == "resonance":
            na = nature_of(args[0], env)
            nb = nature_of(args[1], env)
            for nx in (na, nb):
                if nx not in ("V", "I"):
                    raise KernelError("resonance ожидает I или V (получено %s)" % nx)
            return "V"
        raise KernelError("неизвестная функция %r" % name)
    raise KernelError("неизвестный узел %r" % (k,))


def check_natures(ast, env):
    return nature_of(ast, env)


# ------------------------------ загрузка пака --------------------------------

def load_pack(path):
    """Загрузка пака с валидацией на загрузке (ошибка формулы → пак не грузится).

    Правила сортируются по (phase, rule_id): имена правил кодируют порядок
    исполнения внутри фазы (a0x — Явь, n0x — Навь, b0x — мосты, e0x — события,
    r0x — отношения, c0x — нормализация, d0x — производные).
    """
    with open(path, "r", encoding="utf-8") as f:
        pack = json.load(f)
    env = NatureEnv(pack.get("nature_env", {}).get("fields", {}),
                    pack.get("nature_env", {}).get("cfg_nature", {}),
                    pack.get("nature_env", {}).get("tables_nature", {}))
    rules = pack.get("rules", [])
    rules.sort(key=lambda r: (r["phase"], r["id"]))
    for rule in rules:
        for eff in rule.get("do", []):
            eff["_ast"] = parse_expr(eff["expr"])
            # Оверлей не проверяется против своего реестра: его поля
            # (базового пака) есть только в слиянии — проверка в merge_loaded.
            if not pack.get("overlay"):
                check_natures(eff["_ast"], env)
            if "clamp" in eff:
                eff["_lo_ast"] = parse_expr(eff["clamp"][0])
                eff["_hi_ast"] = parse_expr(eff["clamp"][1])
                if not pack.get("overlay"):
                    check_natures(eff["_lo_ast"], env)
                    check_natures(eff["_hi_ast"], env)
        if "when" in rule:
            rule["_when_ast"] = parse_expr(rule["when"])
            if not pack.get("overlay"):
                check_natures(rule["_when_ast"], env)
    # init-выражения: мир и шаблон агента (закон меры действует и тут)
    for _k, src in pack.get("world_init", {}).items():
        if isinstance(src, str):
            check_natures(parse_expr(src), env)
    tmpl = pack.get("agent_template", {})
    for _k, v in tmpl.items():
        if isinstance(v, str):
            check_natures(parse_expr(v), env)
    return pack


def packs_hash(pack_ids):
    """FNV-1a-64 по отсортированному списку имён паков через ','.

    digest_kernel кормит packs_hash СТРОКОЙ (feed_str), а не i64 —
    хэш >= 2^63 иначе переполнит i64 (см. lesson в docs/kernel.md).
    """
    h = FNV_OFF
    return "%016x" % fnv1a64_feed(h, ",".join(sorted(pack_ids)).encode("utf-8"))


def build_cfg(pack, profile):
    """Константы и таблицы профиля: базовые — из пака, переопределения — из профиля.

    В профиле различаются "consts" и "tables"; таблицы копируются, чтобы
    scenes/tables_override не меняли пак-глобальные списки."""
    consts = dict(pack.get("constants", {}))
    tables = dict(pack.get("tables", {}))
    profs = pack.get("profiles", {})
    if profile not in profs:
        raise KernelError("профиль не найден в паке: %r" % profile)
    prof = profs[profile]
    consts.update(prof.get("consts", prof))
    for name, tbl in prof.get("tables", {}).items():
        tables[name] = list(tbl)
    return consts, tables


# --------------------------------- движок -----------------------------------

AGG_RATE = 0  # не используется; агрегаты — замыкание в контексте


class Engine:
    """Детерминированное ядро: онтология + DSL + эффекты + 8 фаз + дайджест.

    Ядро не знает слов «элита», «ВОЗ», «тонкий план» — только сущности, поля,
    связи, правила и эффекты. Вся предметная механика — в паках.
    """

    def __init__(self, packs, scene, seed=None):
        if not packs:
            raise KernelError("пак не передан")
        if len(packs) == 1:
            self.pack = packs[0]
        else:
            self.pack = merge_loaded(packs)
        self.pack_ids = [p.get("pack_id", "?") for p in packs]
        self.profile = scene.get("profile", "v2")
        self.cfg, self.tables = build_cfg(self.pack, self.profile)
        for key, val in (scene.get("consts_override") or {}).items():
            self.cfg[key] = val
        for tbl, vals in (scene.get("tables_override") or {}).items():
            self.tables[tbl] = list(vals)
        self.rules = self.pack["rules"]
        self.n = scene.get("n_agents", 100)
        self.seed = scene.get("seed", 42) if seed is None else seed
        self.ticks = scene.get("ticks", 100)
        self.events_by_tick = {}
        for ev in scene.get("events", []):
            self.events_by_tick.setdefault(ev["tick"], []).append(ev)
        self.relations = []
        self.emitted = []
        self._init_entities()

    # ------------------------- init: Правь-закон каркаса -------------------

    def _init_entities(self):
        pack = self.pack
        self.entity_by_id = {}
        world = {}
        ctx = self._base_ctx(world, None, None, None)
        for fname, src in pack.get("world_init", {}).items():
            if isinstance(src, list):
                world[fname] = list(src)
            else:
                world[fname] = eval_expr(src, ctx)
        world["tick"] = 0
        world["ch"] = 0
        world["night"] = 0
        self.world = world
        tmpl = pack.get("agent_template", {})
        self.agents = []
        state = self.seed or 1
        for idx in range(self.n):
            a = {}
            ctx = self._base_ctx(world, None, idx, None)
            ctx["rng"] = xs_next(state)
            state = ctx["rng"]
            ctx_agent = dict(a)
            for fname, src in tmpl.items():
                if isinstance(src, list):
                    ctx_agent[fname] = list(src)
                else:
                    ctx2 = self._base_ctx(world, ctx_agent, idx, None)
                    ctx2["rng"] = ctx["rng"]
                    ctx_agent[fname] = eval_expr(src, ctx2)
            self.agents.append(ctx_agent)
        self.entity_by_id = {idx: self.agents[idx] for idx in range(self.n)}

    def _base_ctx(self, world, agent, idx, extra):
        return {
            "world": world,
            "agent": agent,
            "idx": idx,
            "n": self.n,
            "target": None, "hunter": None,
            "cfg": self.cfg,
            "tables": self.tables,
            "entity_by_id": self.entity_by_id,
            "agg": self._agg,
            "rng": 0,
        }

    def _agg(self, name, nd, ctx):
        if name == "count_agents":
            cnt = 0
            for idx, a in enumerate(self.agents):
                c2 = dict(ctx)
                c2["agent"] = a
                c2["idx"] = idx
                c2["target"] = None
                c2["hunter"] = None
                if eval_node(nd, c2) != 0:
                    cnt += 1
            return cnt
        total = 0
        for idx, a in enumerate(self.agents):
            c2 = dict(ctx)
            c2["agent"] = a
            c2["idx"] = idx
            c2["target"] = None
            c2["hunter"] = None
            total += eval_node(nd, c2)
        if name == "avg_agents":
            return div_euclid(total, self.n)
        return total

    # ------------------------------ фазы тика ------------------------------

    def tick(self, tick):
        """8 фаз: 0 пре-тик, 1 Явь, 2 Навь, 3 мосты, 4 события, 5 отношения,
        6 нормализация, 7 производные, 8 дайджест (вызывается отдельно)."""
        # --- фаза 0: пре-тик (закон макроцикла: Сварожий круг) ---
        tpm = self.cfg.get("ticks_per_macrocycle", 0)
        day = self.cfg.get("day_ticks", 0)
        ht = self.cfg.get("heart_ticks", 0)
        if self.cfg.get("flag_v3", 0):
            self.world["ch"] = ((tick - 1) % tpm) // ht
            self.world["night"] = 1 if ((tick - 1) % tpm) >= day else 0
        else:
            self.world["ch"] = 0
            self.world["night"] = 0
        self.world["tick"] = tick
        self._run_rules(0, tick, None, None)
        events = self.events_by_tick.get(tick, [])

        # --- фазы 1-2: Явь, Навь ---
        self._run_rules(1, tick, None, None)
        self._check_invariant_agents()
        self._run_rules(2, tick, None, None)

        # --- фаза 3: мосты ---
        self._run_rules(3, tick, None, None)
        self._check_invariant_world()

        # --- фаза 4: события (порядок: безсобытийные правила, затем события
        # сцены в порядке объявления, внутри — (rule_id, entity_id)) ---
        self._run_rules(4, tick, None, None)
        for ev in events:
            etype = ev["type"]
            self._run_rules(4, tick, etype, ev)

        # --- фаза 5: отношения (вассалитет/легитимность/capture/collapse) ---
        self._run_rules(5, tick, None, None)

        # --- фаза 6: нормализация (клампы уже в эффектах; здесь — закон меры
        # приоритетов Прави: сумма = SCALE) ---
        self._normalize_priorities()

        # --- фаза 7: производные ---
        self._run_rules(7, tick, None, None)

    def _normalize_priorities(self):
        for a in self.agents:
            pr = a.get("priority")
            if isinstance(pr, list) and sum(pr) != SCALE:
                raise KernelError("закон Прави: сумма приоритетов != SCALE (сумма %d)" % sum(pr))

    def _run_rules(self, phase, tick, etype, ev):
        for rule in self.rules:
            if rule["phase"] != phase:
                continue
            rev = rule.get("event")
            if etype is None:
                if rev is not None:
                    continue
            else:
                if rev != etype:
                    continue
            if rule.get("kind", "world") == "world":
                ctx = self._base_ctx(self.world, None, None, ev)
                if ev:
                    for key in ("target", "hunter"):
                        if key in ev:
                            ctx[key] = self.agents[ev[key]] if 0 <= ev[key] < self.n else None
                when = rule.get("_when_ast")
                if when is not None and eval_node(when, ctx) == 0:
                    continue
                self._apply(rule["do"], ctx, etype)
            else:
                when = rule.get("_when_ast")
                ctx = self._base_ctx(self.world, None, None, ev)
                if ev:
                    for key in ("target", "hunter"):
                        if key in ev:
                            ctx[key] = self.agents[ev[key]] if 0 <= ev[key] < self.n else None
                for idx in range(self.n):
                    ctx["agent"] = self.agents[idx]
                    ctx["idx"] = idx
                    if when is not None and eval_node(when, ctx) == 0:
                        continue
                    self._apply(rule["do"], ctx, etype)

    def _check_invariant_agents(self):
        for a in self.agents:
            for k, v in a.items():
                if isinstance(v, int) and v < 0:
                    raise KernelError("I3: агент %r: поле %r < 0 (%d)" % (self.agents.index(a), k, v))

    def _check_invariant_world(self):
        for k, v in self.world.items():
            if isinstance(v, int) and v < 0:
                raise KernelError("I3: мир: поле %r < 0 (%d)" % (k, v))

    # ------------------------------ эффекты --------------------------------

    def _apply(self, effects, ctx, etype):
        for eff in effects:
            op = eff["op"]
            if op in ("set", "add", "sub", "mul", "div"):
                self._apply_field(eff, op, ctx)
            elif op == "clamp":
                d, name = self._target(eff["target"], ctx)
                if d is None:
                    raise KernelError("цель эффекта %r вне контекста" % eff["target"])
                lo = eval_expr(eff["lo"], ctx)
                hi = eval_expr(eff["hi"], ctx)
                d[name] = lo if d[name] < lo else (hi if d[name] > hi else d[name])
            elif op == "create_relation":
                self._create_relation(eff, ctx)
            elif op == "remove_relation":
                self._remove_relation(eff, ctx)
            elif op == "emit":
                data = {k: eval_expr(v, ctx) for k, v in eff.get("data", {}).items()}
                self.emitted.append({"tick": self.world["tick"], "name": eff.get("name", ""), "data": data})
            else:
                raise KernelError("неизвестный эффект %r" % op)

    def _target(self, ref, ctx):
        head, _, field = ref.partition(".")
        if head in ("agent", "player", "self"):
            return ctx["agent"], field
        if head == "world":
            return self.world, field
        if head in ("target", "hunter"):
            return ctx.get(head), field
        raise KernelError("неизвестная цель эффекта %r" % ref)

    def _apply_field(self, eff, op, ctx):
        d, name = self._target(eff["target"], ctx)
        if d is None:
            raise KernelError("цель эффекта %r вне контекста (правило %r)" % (eff["target"], eff.get("id", "?")))
        val = eval_node(eff["_ast"], ctx)
        if op == "set":
            d[name] = val
        elif op == "add":
            d[name] += val
        elif op == "sub":
            d[name] -= val
        elif op == "mul":
            d[name] *= val
        elif op == "div":
            d[name] = div_euclid(d[name], val)
        if "clamp" in eff:
            lo = eval_node(eff["_lo_ast"], ctx)
            hi = eval_node(eff["_hi_ast"], ctx)
            if d[name] < lo:
                d[name] = lo
            elif d[name] > hi:
                d[name] = hi
        if isinstance(d[name], int) and d[name] > I64_MAX:
            raise KernelError("переполнение i64 в %r (эффект %r)" % (eff["target"], op))

    def _ref_of(self, ref, ctx):
        head, _, field = ref.partition(".")
        if head in ("agent", "player", "self"):
            return ctx["agent"], field
        if head == "world":
            return self.world, field
        if head in ("target", "hunter"):
            return ctx.get(head), field
        raise KernelError("неизвестная ссылка %r" % ref)

    def _entity_id_of(self, ref, ctx):
        head = ref.partition(".")[0]
        if head in ("agent", "player", "self"):
            return ctx["idx"]
        if head == "world":
            return 0
        raise KernelError("create_relation: неверный from_ref %r" % ref)

    def _create_relation(self, eff, ctx):
        from_id = self._entity_id_of(eff.get("from_ref", "agent"), ctx)
        dst = eval_expr(eff["to"], ctx)
        kind = eff["kind"]
        if kind not in RELATION_KINDS:
            raise KernelError("неизвестный вид связи %r" % kind)
        for rel in self.relations:
            if rel["from"] == from_id and rel["to"] == dst and rel["kind"] == kind:
                return  # идемпотентно
        self.relations.append({"from": from_id, "to": dst, "kind": kind,
                               "value": eval_expr(eff.get("value", "0"), ctx)})

    def _remove_relation(self, eff, ctx):
        from_id = self._entity_id_of(eff.get("from_ref", "agent"), ctx)
        dst = eval_expr(eff["to"], ctx)
        kind = eff["kind"]
        for i, rel in enumerate(self.relations):
            if rel["from"] == from_id and rel["to"] == dst and rel["kind"] == kind:
                del self.relations[i]
                return

    # ------------------------------ дайджест --------------------------------

    def digest_legacy(self):
        """Режим legacy: сверка со старыми эталонами (lab/golden_p3/p4/p5).

        Поля и порядок — из профиля дайджеста пака (digest_legacy).
        """
        prof = self.pack.get("digest_legacy", {}).get(self.profile)
        if prof is None:
            raise KernelError("нет профиля дайджеста legacy: %r" % self.profile)
        h = FNV_OFF
        w = self.world
        for fname in prof["world"]:
            if fname not in w:
                raise KernelError("в профиле дайджеста поле мира %r не найдено" % fname)
            h = feed_i64(h, w[fname])
        for a in self.agents:
            for fname in prof["agent"]:
                if fname not in a:
                    raise KernelError("в профиле дайджеста поле агента %r не найдено" % fname)
                h = feed_i64(h, a[fname])
        return "%016x" % h

    def digest_kernel(self):
        """Режим kernel: kernel_version + packs_hash + tick + world_fields +
        entities (sorted by type_id, entity_id) + relations (sorted)."""
        h = FNV_OFF
        h = feed_str(h, KERNEL_VERSION)
        h = feed_str(h, packs_hash(self.pack_ids))
        h = feed_i64(h, self.world["tick"])
        w = self.world
        for fname in sorted(w.keys()):
            h = feed_str(h, "world." + fname)
            h = self._feed_value(h, w[fname])
        ents = [("world", 0, w)] + [("agent", idx, self.agents[idx]) for idx in range(self.n)]
        ents.sort(key=lambda e: (self.pack.get("types", {}).get(e[0], 1), e[1]))
        for tname, eid, fields in ents:
            h = feed_str(h, tname)
            h = feed_i64(h, eid)
            for fname in sorted(fields.keys()):
                h = feed_str(h, fname)
                h = self._feed_value(h, fields[fname])
        for rel in sorted(self.relations, key=lambda r: (r["from"], r["to"], r["kind"])):
            h = feed_i64(h, rel["from"])
            h = feed_i64(h, rel["to"])
            h = feed_str(h, rel["kind"])
            h = self._feed_value(h, rel["value"])
        return "%016x" % h

    def _feed_value(self, h, v):
        if isinstance(v, list):
            for item in v:
                h = self._feed_value(h, item)
            return h
        return feed_i64(h, v)

    # ------------------------------- сцены ---------------------------------

    def run(self, digest_every=None, digest_mode="legacy", digest_ticks=None):
        """digest_ticks — явный список тиков для дайджеста (kernel-режим).
        Если задан — дайджест считается только на этих тиках."""
        out = []
        for tick in range(1, self.ticks + 1):
            self.tick(tick)
            if digest_ticks is not None:
                if tick in digest_ticks:
                    out.append(self.digest_kernel())
            elif digest_every is None or tick % digest_every == 0 or tick == self.ticks:
                if digest_mode == "kernel":
                    out.append(self.digest_kernel())
                else:
                    out.append(self.digest_legacy())
        return out


def merge_loaded(packs):
    """Слияние загруженных паков. Приоритет — у последнего в списке:
    константы, таблицы и профили обновляются в порядке списка; правила
    конкатенируются и сортируются по (phase, rule_id).

    Принципы слияния (см. docs/packs/authoring.md):
    - init (world_init, agent_template) — только закон базового (первого)
      пака; оверлей с init — ошибка;
    - types: оверлей может добавлять новые типы; конфликт id — ошибка;
    - digest_legacy: обновляется поимённо (профиль дайджеста — свойство
      базового пака; оверлей не должен его переопределять).
    """
    if len(packs) == 1:
        return packs
    base = packs[0]
    if base.get("overlay"):
        raise KernelError("базовый пак не может быть оверлеем: %r" % base.get("pack_id"))
    merged = {
        "pack_id": "+".join(p.get("pack_id", "?") for p in packs),
        "types": dict(base.get("types", {})),
        "constants": dict(base.get("constants", {})),
        "tables": {k: list(v) for k, v in base.get("tables", {}).items()},
        "profiles": {},
        "world_init": base.get("world_init", {}),
        "agent_template": base.get("agent_template", {}),
        "digest_legacy": dict(base.get("digest_legacy", {})),
        "nature_env": {"fields": {}, "cfg_nature": {}, "tables_nature": {}},
        "rules": [],
    }
    for p in packs:
        if p.get("overlay") and (p.get("world_init") or p.get("agent_template")):
            raise KernelError("оверлей %r не может определять world_init/agent_template"
                              % p.get("pack_id"))
        merged["constants"].update(p.get("constants", {}))
        merged["tables"].update({k: list(v) for k, v in p.get("tables", {}).items()})
        for pk, pv in p.get("profiles", {}).items():
            merged["profiles"][pk] = ({**merged["profiles"][pk], **pv}
                                      if pk in merged["profiles"] else dict(pv))
        for sec in ("fields", "cfg_nature", "tables_nature"):
            merged["nature_env"][sec].update(p.get("nature_env", {}).get(sec, {}))
        for tn, tid in p.get("types", {}).items():
            if tn in merged["types"] and merged["types"][tn] != tid:
                raise KernelError("конфликт типов %r: %s vs %s"
                                  % (tn, merged["types"][tn], tid))
            merged["types"][tn] = tid
        merged["digest_legacy"].update(p.get("digest_legacy", {}))
        merged["rules"].extend(p["rules"])
    merged["rules"].sort(key=lambda r: (r["phase"], r["id"]))
    # Повторная проверка закона мер против слитого реестра: правила
    # оверлея ссылаются на поля базового пака (и наоборот — допустимо).
    env = NatureEnv(merged["nature_env"]["fields"],
                    merged["nature_env"]["cfg_nature"],
                    merged["nature_env"]["tables_nature"])
    for rule in merged["rules"]:
        for eff in rule.get("do", []):
            check_natures(eff["_ast"], env)
            if "_lo_ast" in eff:
                check_natures(eff["_lo_ast"], env)
                check_natures(eff["_hi_ast"], env)
        if "_when_ast" in rule:
            check_natures(rule["_when_ast"], env)
    return merged


def merge_packs(paths):
    """Слияние паков по путям (удобство CLI). Один пак в списке — норма."""
    packs = [load_pack(p) for p in paths]
    return merge_loaded(packs)
