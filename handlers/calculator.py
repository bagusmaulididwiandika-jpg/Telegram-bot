from __future__ import annotations

import ast
import math
import operator
import re

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from bot.filters import FeatureEnabledFilter
from bot.keyboards import back_to_menu_keyboard
from bot.utils import escape_html, extract_command_args

router = Router(name="calculator")
router.message.filter(FeatureEnabledFilter("feature_calculator"))
router.callback_query.filter(FeatureEnabledFilter("feature_calculator"))

SAFE_FUNCS = {
    "abs": abs,
    "round": round,
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "log": math.log10,
    "ln": math.log,
    "ceil": math.ceil,
    "floor": math.floor,
    "pow": pow,
    "min": min,
    "max": max,
}
SAFE_CONSTS = {"pi": math.pi, "e": math.e, "tau": math.tau}
SAFE_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
SAFE_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def safe_eval_math(expr: str) -> float | int:
    """Safely evaluate math expressions using a strict Python AST whitelist."""
    cleaned = expr.strip().replace("^", "**")
    if len(cleaned) > 200:
        raise ValueError("Expression is too long (max 200 characters).")
    tree = ast.parse(cleaned, mode="eval")

    def _eval(node: ast.AST) -> float | int:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.Name):
            if node.id in SAFE_CONSTS:
                return SAFE_CONSTS[node.id]
            raise ValueError(f"Unknown symbol: {node.id}")
        if isinstance(node, ast.UnaryOp) and type(node.op) in SAFE_UNARY_OPS:
            return SAFE_UNARY_OPS[type(node.op)](_eval(node.operand))
        if isinstance(node, ast.BinOp) and type(node.op) in SAFE_BIN_OPS:
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 1000:
                raise ValueError("Exponent is too large.")
            return SAFE_BIN_OPS[type(node.op)](left, right)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            fn = SAFE_FUNCS.get(node.func.id)
            if fn is None or node.keywords:
                raise ValueError(f"Unsupported function: {node.func.id}")
            args = [_eval(a) for a in node.args]
            return fn(*args)
        raise ValueError("Unsupported syntax in expression.")

    return _eval(tree)


UNIT_FACTORS_TO_BASE: dict[str, tuple[str, float]] = {
    # Length (base: meter)
    "m": ("length", 1.0),
    "km": ("length", 1000.0),
    "cm": ("length", 0.01),
    "mm": ("length", 0.001),
    "mi": ("length", 1609.344),
    "yd": ("length", 0.9144),
    "ft": ("length", 0.3048),
    "in": ("length", 0.0254),
    # Weight (base: kg)
    "kg": ("weight", 1.0),
    "g": ("weight", 0.001),
    "mg": ("weight", 0.000001),
    "lb": ("weight", 0.45359237),
    "oz": ("weight", 0.0283495231),
    # Data (base: byte)
    "b": ("data", 1.0),
    "kb": ("data", 1024.0),
    "mb": ("data", 1024.0**2),
    "gb": ("data", 1024.0**3),
    "tb": ("data", 1024.0**4),
}


def convert_unit(value: float, src: str, dst: str) -> float:
    s, d = src.lower(), dst.lower()
    if s in {"c", "f", "k"} and d in {"c", "f", "k"}:
        c = value if s == "c" else ((value - 32) * 5 / 9 if s == "f" else value - 273.15)
        if d == "c":
            return c
        if d == "f":
            return c * 9 / 5 + 32
        return c + 273.15

    if s not in UNIT_FACTORS_TO_BASE or d not in UNIT_FACTORS_TO_BASE:
        raise ValueError(f"Unsupported unit pair: {src} -> {dst}")
    cat_s, fac_s = UNIT_FACTORS_TO_BASE[s]
    cat_d, fac_d = UNIT_FACTORS_TO_BASE[d]
    if cat_s != cat_d:
        raise ValueError(f"Cannot convert {cat_s} ({src}) to {cat_d} ({dst}).")
    return value * fac_s / fac_d


@router.callback_query(F.data == "tool:calculator")
async def cb_tool_calculator(callback: CallbackQuery) -> None:
    if callback.message:
        await callback.message.edit_text(
            "<b>Safe Calculator & Unit Converter</b>\n\n"
            "• <code>/calc (12 + 8) * sqrt(16) / 2</code>\n"
            "• <code>/calc sin(pi / 2) + 2^10</code>\n"
            "• <code>/unit 10 km to mi</code>\n"
            "• <code>/unit 100 f to c</code>\n"
            "• <code>/unit 2.5 gb to mb</code>",
            reply_markup=back_to_menu_keyboard("menu:tools"),
        )
    await callback.answer()


@router.message(Command("calc", "math"))
async def cmd_calc(message: Message) -> None:
    expr = extract_command_args(message.text)
    if not expr:
        await message.answer("Usage: <code>/calc (5 + 3) * sqrt(9)</code>")
        return
    try:
        result = safe_eval_math(expr)
        await message.answer(
            f"<b>Calculation</b>\n<code>{escape_html(expr)}</code> = <b><code>{result}</code></b>"
        )
    except Exception as exc:
        await message.answer(f"Calculation error: {escape_html(exc)}")


@router.message(Command("unit"))
async def cmd_unit(message: Message) -> None:
    raw = extract_command_args(message.text)
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*([a-zA-Z]+)\s+(?:to|in)\s+([a-zA-Z]+)", raw.strip(), re.I)
    if not m:
        await message.answer("Usage: <code>/unit 10 km to mi</code> or <code>/unit 100 f to c</code>")
        return
    val, src, dst = float(m.group(1)), m.group(2), m.group(3)
    try:
        out = convert_unit(val, src, dst)
        await message.answer(f"<code>{val} {escape_html(src)}</code> = <b><code>{out:.4g} {escape_html(dst)}</code></b>")
    except Exception as exc:
        await message.answer(escape_html(exc))
