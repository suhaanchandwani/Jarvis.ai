"""Exact arithmetic so Jarvis does not guess 17×23."""
import ast
import math
import operator
import re

_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}

_FUNCS = {
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "log": math.log,
    "log10": math.log10,
    "ln": math.log,
    "exp": math.exp,
    "abs": abs,
    "round": round,
    "floor": math.floor,
    "ceil": math.ceil,
    "pi": math.pi,
    "e": math.e,
}

_WORDS = (
    (r"\bsquare root of\b", " sqrt "),
    (r"\bsqrt\b", " sqrt "),
    (r"\bto the power of\b", " ** "),
    (r"\braised to\b", " ** "),
    (r"\bsquared\b", " ** 2 "),
    (r"\bcubed\b", " ** 3 "),
    (r"\btimes\b", " * "),
    (r"\bmultiplied by\b", " * "),
    (r"\bdivided by\b", " / "),
    (r"\bover\b", " / "),
    (r"\bplus\b", " + "),
    (r"\bminus\b", " - "),
    (r"\badd\b", " + "),
    (r"\bsubtract\b", " - "),
    (r"\bpercent of\b", " / 100 * "),
    (r"\bper cent of\b", " / 100 * "),
    (r"% of\b", " / 100 * "),
    (r"×", "*"),
    (r"÷", "/"),
    (r"(?<=\d)\s*[xX]\s*(?=\d)", "*"),
)


def _rewrite(text: str) -> str:
    t = (text or "").lower()
    t = re.sub(r"[,$]", "", t)
    t = re.sub(r"\b(what(?:'s| is)|what's|calculate|compute|solve|work out|equals?|equal to)\b", " ", t)
    for pat, rep in _WORDS:
        t = re.sub(pat, rep, t)
    t = t.replace("^", "**")
    t = re.sub(r"(\d)\s*\(\s*", r"\1*(", t)
    for fn in ("sqrt", "sin", "cos", "tan", "log10", "log", "ln", "exp", "abs", "floor", "ceil"):
        t = re.sub(rf"\b{fn}\s*\(?\s*([0-9.]+)\s*\)?", rf"{fn}(\1)", t)
    t = re.sub(r"[^0-9a-zE+\-*/().%\s]", " ", t)
    t = t.replace("%", " / 100 ")
    return re.sub(r"\s+", "", t)


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.Num):  # py3.9
        return node.n
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.left), _eval(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        fn = _FUNCS.get(node.func.id)
        if not fn or not callable(fn):
            raise ValueError("bad func")
        return fn(*(_eval(a) for a in node.args))
    if isinstance(node, ast.Name) and node.id in _FUNCS and not callable(_FUNCS[node.id]):
        return _FUNCS[node.id]
    raise ValueError("unsupported")


def _fmt(n) -> str:
    if isinstance(n, float):
        if abs(n - round(n)) < 1e-9:
            n = int(round(n))
        else:
            n = round(n, 8)
            s = f"{n:.8f}".rstrip("0").rstrip(".")
            return s
    return str(n)


def calculate(expression: str = "") -> str:
    """Evaluate a sum or formula. Returns the exact result as text."""
    expr = _rewrite(expression)
    if not expr:
        return ""
    try:
        tree = ast.parse(expr, mode="eval")
        val = _eval(tree)
    except Exception:
        return ""
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
            return ""
        return _fmt(val)
    return ""
