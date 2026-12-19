# -*- coding: utf-8 -*-
"""Ограниченный DSL выражений для паков «Лестницы» (правка 68, пилот minin).

Дизайн — вариант E из обсуждения ядра: ядро = evaluator + атомарные эффекты +
фазы + дайджест + законы меры; формулы живут в паках.

Примитивы (только i64):
  арифметика:  +  -  *  /  %
  деление:     floor (div_euclid-семантика; делители формул положительны)
  сравнения:   == != < <= > >=   ->  1/0
  логика:      and or not
  функции:     min(a,b) max(a,b) clamp(x,lo,hi) abs(x) sign(x) if(c,a,b)
               fnv(seed, tick)
  таблицы:     cfg('key')  hearts('field')  km('field')  cls('param')
  агрегаты:    sum_agents(expr)  avg_agents(expr)   (по агентам 0..N-1)
  ссылки:      agent.X world.X target.X hunter.X | n_agents agent_idx SCALE tick

Запрещено: float, строки, массивы, циклы, I/O. Дерево выражений —
не Тьюринг-полное; детерминизм гарантирован порядком (phase, order, idx).

Закон меры (правка 68): отдельный проход check_natures() при загрузке пака.
Природы: M (материя/Явь), I (информация/Навь), V (мера/константа), B (маска).
Пилотные правила мягкие: умножение требует хотя бы одну сторону V (смешение
M*I запрещено); деление — только на V; сложение допускает V к любой природе,
но не M+I. Конвертеры шага 2: manifest — тождество M->I до юбилея (шаг 3); resonance(a, b) — lookup R-таблицы частотного слоя (I|V, I|V -> V; аргумент M запрещён законом меры).

Литералы: 5, 150000#M, 0#I, 2#B; без суффикса — V.
"""

import re

SCALE = 1000000
I64_MAX = (1 << 63) - 1
M64 = (1 << 64) - 1


class DSLError(Exception):
    pass


def div_euclid(a, b):
    """Деление Евклида: остаток >= 0. Эквивалент Rust i64::div_euclid."""
    q, r = divmod(a, abs(b))
    return q if b > 0 else -q


# ---------------------------- токенизация -----------------------------------

_TOKEN_RE = re.compile(
    r"(?:(?P<num>\d+)(?P<nat>\#[MIVB])?"
    r"|(?P<str>'[^']*')"
    r"|(?P<name>[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)"
    r"|(?P<op>==|!=|<=|>=|&&|\|\||[-+*/%()<>!,]))")


def tokenize(src):
    toks, i, n = [], 0, len(src)
    while i < n:
        if src[i].isspace():
            i += 1
            continue
        m = _TOKEN_RE.match(src, i)
        if not m:
            raise DSLError("не могу разобрать фрагмент: %r" % src[i:i + 24])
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
            raise DSLError("ожидалось %r, получено %r" % (val or kind, (tk[1], tk[2])))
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
        if (tk[0] == "name" and tk[1] == w) or (tk[0] == "op" and tk[1] == sym):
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
        while self.peek()[0] == "op" and self.peek()[1] in ("*", "/", "%"):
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
        raise DSLError("неожиданный токен %r" % (tk,))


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
        raise DSLError("неизвестная операция %r" % s)
    if k == "call":
        return _call(nd[1], nd[2], ctx)
    raise DSLError("неизвестный узел %r" % (k,))


def _ref(path, ctx):
    if path == "SCALE":
        return SCALE
    if path == "n_agents":
        return ctx["n"]
    if path == "agent_idx":
        return ctx["idx"]
    if path == "tick":
        return ctx["world"]["tick"]
    parts = path.split(".")
    head = parts[0]
    if head in ("agent", "target", "hunter"):
        d = ctx.get(head if head != "agent" else "agent")
        if d is None:
            raise DSLError("нет контекста сущности для %r" % path)
        if len(parts) != 2 or parts[1] not in d:
            raise DSLError("поле не найдено: %r" % path)
        return d[parts[1]]
    if head == "world":
        if len(parts) != 2 or parts[1] not in ctx["world"]:
            raise DSLError("поле мира не найдено: %r" % path)
        return ctx["world"][parts[1]]
    raise DSLError("неизвестная ссылка: %r" % path)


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
        # Конвертер M -> I (замысел -> проявление). В пилоте — тождество;
        # в шаге 2 получит реальную механику частотного слоя.
        return eval_node(args[0], ctx)
    if name == "resonance":
        a = eval_node(args[0], ctx)
        b = eval_node(args[1], ctx)
        cosmo = ctx["cfg"].get("cosmo") if isinstance(ctx["cfg"], dict) else None
        if cosmo is None:
            return 100
        rt = cosmo["resonance"]
        if not (0 <= a < len(rt) and 0 <= b < len(rt[0])):
            raise DSLError("resonance: частоты вне диапазона R-таблицы (%r, %r)" % (a, b))
        return rt[a][b]
    if name in ("cfg", "hearts", "km", "cls"):
        key = args[0]
        if key[0] != "ref":
            raise DSLError("%s() ожидает имя" % name)
        if name == "cfg":
            tbl = ctx["cfg"]
        elif name == "hearts":
            tbl = ctx["heart"]
        elif name == "km":
            tbl = ctx["kmtab"]
        else:
            tbl = ctx["cls"]
        if key[1] not in tbl:
            raise DSLError("нет значения %s(%r)" % (name, key[1]))
        return tbl[key[1]]
    if name in ("sum_agents", "avg_agents"):
        return ctx["agg"](name, args[0], ctx)
    raise DSLError("неизвестная функция %r" % name)


def _fnv_seed(args, ctx):
    """fnv(seed, x): FNV-1a-64 от 8 байт x little-endian с инициализацией seed."""
    seed = eval_node(args[0], ctx) & M64
    x = eval_node(args[1], ctx)
    h = seed
    for b in int(x).to_bytes(8, "little", signed=True):
        h ^= b
        h = (h * 0x100000001b3) & M64
    return h


def fnv1a64_feed(h, data):
    """Питание FNV-1a-64: h ^= байт; h *= 0x100000001b3 (mod 2^64)."""
    for b in data:
        h ^= b
        h = (h * 0x100000001b3) & M64
    return h


def eval_expr(src, ctx):
    return eval_node(parse_expr(src), ctx)


# --------------------- закон меры (проверка природы) ------------------------

class NatureEnv:
    """Природы полей/констант для проверки пака на загрузке."""

    def __init__(self, fields, cfg_nature):
        self.fields = fields          # {"agent.potential": "M", ...}
        self.cfg_nature = cfg_nature  # {"FORGET": "V", ...}

    def ref(self, path):
        if path in ("SCALE", "n_agents", "agent_idx", "tick"):
            return "V"
        nat = self.fields.get(path)
        if nat is None:
            raise DSLError("поле не в реестре: %r" % path)
        return nat

    def cfg(self, key):
        if key not in self.cfg_nature:
            raise DSLError("константа не описана в реестре мер: %r" % key)
        return self.cfg_nature[key]


def _compat(a, b, what):
    if a == b:
        return a
    if a == "V":
        return b
    if b == "V":
        return a
    raise DSLError("смешение природ %s/%s в %s — нужен конвертер ядра" % (a, b, what))


def nature_of(nd, env):
    k = nd[0]
    if k == "num":
        return nd[2] or "V"
    if k == "ref":
        return env.ref(nd[1])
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
                raise DSLError("битовые операции только для масок B (%s/%s)" % (n1, n2))
            return "B"
        if s in ("+", "-"):
            return _compat(n1, n2, "сложении")
        if s in ("*",):
            if n1 == "V":
                return n2
            if n2 == "V":
                return n1
            raise DSLError("умножение %s*%s запрещено — множитель должен быть V" % (n1, n2))
        if s in ("/", "%"):
            if n2 != "V":
                raise DSLError("делить можно только на меру V (получено %s)" % n2)
            return n1
        raise DSLError("неизвестная операция %r" % s)
    if k == "call":
        name, args = nd[1], nd[2]
        if name in ("sum_agents", "avg_agents"):
            return nature_of(args[0], env)
        if name == "cfg":
            return env.cfg(args[0][1])
        if name in ("hearts", "km", "cls", "fnv", "sign"):
            if name == "hearts" and args[0][1] == "pool_regen":
                return "M"
            return "V"
        if name == "manifest":
            nx = nature_of(args[0], env)
            if nx != "M":
                raise DSLError("manifest ожидает природу M (получено %s)" % nx)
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
                    raise DSLError("resonance ожидает I или V (получено %s)" % nx)
            return "V"
        raise DSLError("неизвестная функция %r" % name)
    raise DSLError("неизвестный узел %r" % (k,))


def check_natures(ast, env):
    return nature_of(ast, env)
