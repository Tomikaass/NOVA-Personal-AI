"""Safe validation and formatting for tool-backed arithmetic results."""
from __future__ import annotations

import ast
import operator
import re
from decimal import Decimal, InvalidOperation, localcontext

# Extract a simple arithmetic expression from a natural-language request.
_MATH_EXPRESSION_RE = re.compile(
    r"(?<![\w.])(?:\d+(?:\.\d+)?|\()"
    r"(?:\s*[+\-*/×÷]\s*(?:\d+(?:\.\d+)?|\())+\s*\)*"
)

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def normalize_expression(expression: str) -> str:
    """Normalize harmless whitespace and multiplication/division symbols."""
    return (
        re.sub(r"\s+", "", str(expression))
        .replace("×", "*")
        .replace("÷", "/")
    )


def extract_math_expression(text: str) -> str | None:
    """Return the longest arithmetic expression found in a user message."""
    matches = _MATH_EXPRESSION_RE.findall(str(text or ""))
    if not matches:
        return None
    return max(matches, key=len).strip().rstrip(".,;:")


def parse_calculator_result(value: object) -> Decimal:
    """Parse a calculator result as a finite Decimal number."""
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("Calculator grąžino ne skaitinį rezultatą.") from exc
    if not number.is_finite():
        raise ValueError("Calculator grąžino nebaigtinį skaičių.")
    return number


def evaluate_arithmetic_expression(expression: str) -> Decimal:
    """Evaluate a restricted arithmetic expression without using eval().

    Supported operations: +, -, *, /, //, %, **, unary +/- and parentheses.
    Only numeric literals are accepted. Exponents are bounded to avoid costly
    expressions; the AST is also size-limited.
    """
    normalized = normalize_expression(expression)
    try:
        tree = ast.parse(normalized, mode="eval")
    except SyntaxError as exc:
        raise ValueError("Matematinė išraiška netinkama nepriklausomai patikrai.") from exc

    nodes = list(ast.walk(tree))
    if len(nodes) > 64:
        raise ValueError("Matematinė išraiška per ilga nepriklausomai patikrai.")

    def visit(node: ast.AST) -> Decimal:
        if isinstance(node, ast.Expression):
            return visit(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return Decimal(str(node.value))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
            return _UNARY_OPS[type(node.op)](visit(node.operand))
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
            left = visit(node.left)
            right = visit(node.right)
            if isinstance(node.op, ast.Pow):
                if right != right.to_integral_value() or abs(right) > 100:
                    raise ValueError("Laipsnio rodiklis viršija nepriklausomos patikros ribas.")
            with localcontext() as context:
                context.prec = 50
                result = _BIN_OPS[type(node.op)](left, right)
            if not result.is_finite() or abs(result.adjusted()) > 1000:
                raise ValueError("Matematinės išraiškos rezultatas viršija patikros ribas.")
            return result
        raise ValueError("Išraiškoje yra nepalaikomas elementas.")

    try:
        return visit(tree)
    except (ArithmeticError, InvalidOperation, ZeroDivisionError) as exc:
        raise ValueError(f"Nepavyko nepriklausomai patikrinti išraiškos: {exc}") from exc


def format_number_lt(value: Decimal) -> str:
    """Format a Decimal with Lithuanian-style grouping and decimal separator."""
    if value == value.to_integral_value():
        return f"{int(value):,}".replace(",", " ")

    raw = format(value.normalize(), "f")
    if raw.startswith("-"):
        sign, raw = "-", raw[1:]
    else:
        sign = ""
    whole, _, fraction = raw.partition(".")
    whole = f"{int(whole):,}".replace(",", " ")
    return f"{sign}{whole},{fraction}" if fraction else f"{sign}{whole}"


def build_verified_calculator_answer(expression: str, result: object) -> str:
    """Build an answer only when trace result matches independent arithmetic."""
    tool_number = parse_calculator_result(result)
    expected_number = evaluate_arithmetic_expression(expression)
    if tool_number != expected_number:
        raise ValueError(
            "Calculator rezultatas nesutampa su nepriklausomu matematinės išraiškos patikrinimu."
        )
    display_expression = str(expression).strip().replace("*", "×").replace("/", "÷")
    return (
        "Calculator įrankis sėkmingai panaudotas ir jo rezultatas nepriklausomai patikrintas.\n"
        f"Išraiška: `{display_expression}`\n"
        f"Patvirtintas rezultatas: **{format_number_lt(tool_number)}**."
    )
