from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import string

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from bot.filters import FeatureEnabledFilter
from bot.keyboards import back_to_menu_keyboard
from bot.utils import escape_html, extract_command_args, split_message

router = Router(name="text_tools")
router.message.filter(FeatureEnabledFilter("feature_text_tools"))
router.callback_query.filter(FeatureEnabledFilter("feature_text_tools"))


def _get_text_input(message: Message) -> str:
    arg = extract_command_args(message.text)
    if arg:
        return arg
    if message.reply_to_message and message.reply_to_message.text:
        return message.reply_to_message.text
    return ""


@router.message(Command("texttools"))
async def cmd_text_tools(message: Message) -> None:
    await message.answer(
        "<b>Text Utilities</b>\n\n"
        "• <code>/count &lt;text&gt;</code> — Words, characters, lines\n"
        "• <code>/upper</code>, <code>/lower</code>, <code>/title</code> — Case transforms\n"
        "• <code>/b64encode &lt;text&gt;</code>, <code>/b64decode &lt;b64&gt;</code> — Base64\n"
        "• <code>/hash &lt;text&gt;</code> — MD5, SHA-1, SHA-256 hashes\n"
        "• <code>/jsonfmt &lt;json&gt;</code> — Pretty-print JSON\n"
        "• <code>/password [length]</code> — Cryptographic password generator\n"
        "• <code>/regex &lt;pattern&gt; | &lt;text&gt;</code> — Test regular expression"
    )


@router.callback_query(F.data == "tool:text")
async def cb_tool_text(callback: CallbackQuery) -> None:
    if callback.message:
        await callback.message.edit_text(
            "<b>Text Utilities</b>\n\n"
            "• <code>/count &lt;text&gt;</code> — Words, chars & lines\n"
            "• <code>/upper</code>, <code>/lower</code>, <code>/title</code>\n"
            "• <code>/b64encode</code>, <code>/b64decode</code>\n"
            "• <code>/hash &lt;text&gt;</code> — SHA-256 / SHA-1 / MD5\n"
            "• <code>/jsonfmt &lt;json&gt;</code>\n"
            "• <code>/password [len]</code>\n"
            "• <code>/regex &lt;pattern&gt; | &lt;text&gt;</code>",
            reply_markup=back_to_menu_keyboard("menu:tools"),
        )
    await callback.answer()


@router.message(Command("count"))
async def cmd_count(message: Message) -> None:
    text = _get_text_input(message)
    if not text:
        await message.answer("Provide text or reply to a message with /count.")
        return
    words = len(text.split())
    chars = len(text)
    chars_no_space = len(text.replace(" ", "").replace("\n", ""))
    lines = len(text.splitlines())
    await message.answer(
        f"<b>Text Statistics</b>\n\n"
        f"• <b>Words:</b> <code>{words}</code>\n"
        f"• <b>Characters:</b> <code>{chars}</code> (no spaces: <code>{chars_no_space}</code>)\n"
        f"• <b>Lines:</b> <code>{lines}</code>"
    )


@router.message(Command("upper", "lower", "title"))
async def cmd_case(message: Message) -> None:
    text = _get_text_input(message)
    if not text:
        await message.answer("Provide text or reply to a message.")
        return
    cmd = (message.text or "").split()[0].lstrip("/").lower()
    if cmd == "upper":
        out = text.upper()
    elif cmd == "lower":
        out = text.lower()
    else:
        out = text.title()
    for chunk in split_message(escape_html(out)):
        await message.answer(chunk)


@router.message(Command("b64encode"))
async def cmd_b64_encode(message: Message) -> None:
    text = _get_text_input(message)
    if not text:
        await message.answer("Usage: <code>/b64encode &lt;text&gt;</code>")
        return
    encoded = base64.b64encode(text.encode("utf-8")).decode("ascii")
    await message.answer(f"<code>{escape_html(encoded)}</code>")


@router.message(Command("b64decode"))
async def cmd_b64_decode(message: Message) -> None:
    text = _get_text_input(message)
    if not text:
        await message.answer("Usage: <code>/b64decode &lt;base64&gt;</code>")
        return
    try:
        decoded = base64.b64decode(text.encode("ascii"), validate=True).decode("utf-8", errors="replace")
        await message.answer(f"<code>{escape_html(decoded)}</code>")
    except Exception:
        await message.answer("Invalid Base64 input.")


@router.message(Command("hash"))
async def cmd_hash(message: Message) -> None:
    text = _get_text_input(message)
    if not text:
        await message.answer("Usage: <code>/hash &lt;text&gt;</code>")
        return
    data = text.encode("utf-8")
    await message.answer(
        "<b>Cryptographic Digests</b>\n\n"
        f"• <b>MD5:</b> <code>{hashlib.md5(data).hexdigest()}</code>\n"
        f"• <b>SHA-1:</b> <code>{hashlib.sha1(data).hexdigest()}</code>\n"
        f"• <b>SHA-256:</b> <code>{hashlib.sha256(data).hexdigest()}</code>"
    )


@router.message(Command("jsonfmt"))
async def cmd_json_fmt(message: Message) -> None:
    text = _get_text_input(message)
    if not text:
        await message.answer("Usage: <code>/jsonfmt {&quot;hello&quot;:&quot;world&quot;}</code>")
        return
    try:
        parsed = json.loads(text)
        pretty = json.dumps(parsed, indent=2, ensure_ascii=False)
        for chunk in split_message(f"<pre>{escape_html(pretty)}</pre>"):
            await message.answer(chunk)
    except Exception as exc:
        await message.answer(f"Invalid JSON: {escape_html(exc)}")


@router.message(Command("password", "genpass"))
async def cmd_password(message: Message) -> None:
    arg = extract_command_args(message.text)
    length = 16
    if arg.isdigit():
        length = max(8, min(64, int(arg)))
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*()-_=+"
    pwd = "".join(secrets.choice(alphabet) for _ in range(length))
    await message.answer(f"<b>Generated Password ({length} chars):</b>\n<code>{escape_html(pwd)}</code>")


@router.message(Command("regex"))
async def cmd_regex(message: Message) -> None:
    raw = extract_command_args(message.text)
    if "|" not in raw:
        await message.answer("Usage: <code>/regex \\d+ | Order 42 and 99</code>")
        return
    pattern, subject = [p.strip() for p in raw.split("|", 1)]
    if len(pattern) > 120 or len(subject) > 1500:
        await message.answer("Pattern or input text too long.")
        return
    try:
        matches = re.findall(pattern, subject)
        await message.answer(
            f"<b>Regex Matches ({len(matches)})</b>\n<code>{escape_html(matches[:20])}</code>"
        )
    except re.error as exc:
        await message.answer(f"Invalid regex: {escape_html(exc)}")
