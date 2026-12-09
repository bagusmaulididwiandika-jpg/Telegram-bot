from __future__ import annotations

import random

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.database import db
from bot.filters import FeatureEnabledFilter
from bot.keyboards import back_to_menu_keyboard
from bot.states import GameStates
from bot.utils import escape_html, safe_edit_or_send

router = Router(name="games")
router.message.filter(FeatureEnabledFilter("feature_games"))
router.callback_query.filter(FeatureEnabledFilter("feature_games"))

TRIVIA_BANK = [
    ("Which planet has the most moons in our solar system?", ["Saturn", "Jupiter", "Uranus", "Neptune"], 0),
    ("What does HTTP stand for?", ["HyperText Transfer Protocol", "High Transmission Text Port", "Host Transfer Tool", "Hyperlink Transport Type"], 0),
    ("Which language was created by Guido van Rossum?", ["Ruby", "Python", "Go", "Rust"], 1),
    ("What is the chemical symbol for Gold?", ["Gd", "Ag", "Au", "Go"], 2),
    ("Which port does HTTPS use by default?", ["80", "22", "443", "8080"], 2),
    ("In computing, how many bits are in one byte?", ["4", "8", "16", "32"], 1),
    ("Which ocean is the deepest on Earth?", ["Atlantic", "Indian", "Pacific", "Arctic"], 2),
    ("What year was the World Wide Web publicly introduced?", ["1983", "1991", "1998", "2001"], 1),
]


def _games_menu_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Trivia Quiz", callback_data="game:trivia")
    builder.button(text="Guess Number", callback_data="game:guess")
    builder.button(text="Rock Paper Scissors", callback_data="game:rps:menu")
    builder.button(text="Roll Dice", callback_data="game:dice")
    builder.button(text="Leaderboard", callback_data="game:leaderboard")
    builder.button(text="Main Menu", callback_data="menu:home")
    builder.adjust(2, 2, 2)
    return builder.as_markup()


def _rps_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Rock", callback_data="game:rps:rock")
    builder.button(text="Paper", callback_data="game:rps:paper")
    builder.button(text="Scissors", callback_data="game:rps:scissors")
    builder.button(text="Back to Games", callback_data="menu:games")
    builder.adjust(3, 1)
    return builder.as_markup()


@router.message(Command("games"))
async def cmd_games(message: Message) -> None:
    await message.answer(
        "<b>Mini Games Arena</b>\nPick a game or view the leaderboard:",
        reply_markup=_games_menu_keyboard(),
    )


@router.callback_query(F.data == "menu:games")
async def cb_menu_games(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    if callback.message:
        await safe_edit_or_send(
            callback.message,
            "🎮 <b>Arena Mini Games</b>\nPilih game atau lihat papan peringkat:",
            reply_markup=_games_menu_keyboard(),
        )
    await callback.answer()


@router.message(Command("trivia"))
async def cmd_trivia(message: Message) -> None:
    await _send_trivia(message)


@router.callback_query(F.data == "game:trivia")
async def cb_trivia(callback: CallbackQuery) -> None:
    if callback.message:
        await _send_trivia(callback.message, edit=True)
    await callback.answer()


async def _send_trivia(target: Message, edit: bool = False) -> None:
    q_idx = random.randrange(len(TRIVIA_BANK))
    question, options, _ = TRIVIA_BANK[q_idx]
    builder = InlineKeyboardBuilder()
    for i, opt in enumerate(options):
        builder.button(text=opt, callback_data=f"game:ans:{q_idx}:{i}")
    builder.button(text="Back to Games", callback_data="menu:games")
    builder.adjust(2, 2, 1)
    text = f"<b>Trivia Challenge</b>\n\n{escape_html(question)}"
    if edit:
        await target.edit_text(text, reply_markup=builder.as_markup())
    else:
        await target.answer(text, reply_markup=builder.as_markup())


@router.callback_query(F.data.startswith("game:ans:"))
async def cb_trivia_answer(callback: CallbackQuery) -> None:
    parts = (callback.data or "").split(":")
    q_idx = int(parts[2])
    choice = int(parts[3])
    question, options, correct_idx = TRIVIA_BANK[q_idx]
    won = choice == correct_idx
    await db.games.record_result(callback.from_user.id, "trivia", won=won, score=10 if won else 0)
    verdict = "Correct! (+10 pts)" if won else f"Wrong! Correct answer: <b>{escape_html(options[correct_idx])}</b>"

    builder = InlineKeyboardBuilder()
    builder.button(text="Next Question", callback_data="game:trivia")
    builder.button(text="Games Menu", callback_data="menu:games")
    builder.adjust(2)
    if callback.message:
        await callback.message.edit_text(
            f"<b>Trivia Challenge</b>\n\n{escape_html(question)}\n\n{verdict}",
            reply_markup=builder.as_markup(),
        )
    await callback.answer("Correct!" if won else "Try the next one!")


@router.message(Command("guess"))
async def cmd_guess(message: Message, state: FSMContext) -> None:
    secret = random.randint(1, 100)
    await state.set_state(GameStates.guess_number)
    await state.update_data(secret=secret, attempts=0)
    await message.answer(
        "<b>Guess the Number (1-100)</b>\nI picked a number between 1 and 100. Send your guess!"
    )


@router.callback_query(F.data == "game:guess")
async def cb_guess(callback: CallbackQuery, state: FSMContext) -> None:
    secret = random.randint(1, 100)
    await state.set_state(GameStates.guess_number)
    await state.update_data(secret=secret, attempts=0)
    if callback.message:
        await callback.message.edit_text(
            "<b>Guess the Number (1-100)</b>\nSend a number between 1 and 100 (or /cancel):",
            reply_markup=back_to_menu_keyboard("menu:games"),
        )
    await callback.answer()


@router.message(GameStates.guess_number)
async def state_guess_number(message: Message, state: FSMContext) -> None:
    if not message.text or not message.from_user:
        return
    if not message.text.strip().isdigit():
        await message.answer("Please enter a valid number from 1 to 100 (or /cancel).")
        return
    guess = int(message.text.strip())
    data = await state.get_data()
    secret = int(data["secret"])
    attempts = int(data.get("attempts", 0)) + 1
    await state.update_data(attempts=attempts)

    if guess < secret:
        await message.answer(f"Higher! (Attempt #{attempts})")
    elif guess > secret:
        await message.answer(f"Lower! (Attempt #{attempts})")
    else:
        await state.clear()
        score = max(10, 110 - attempts * 10)
        await db.games.record_result(message.from_user.id, "guess", won=True, score=score)
        await message.answer(
            f"You guessed <b>{secret}</b> in <b>{attempts}</b> attempt(s)! Score: <code>{score}</code>",
            reply_markup=_games_menu_keyboard(),
        )


@router.message(Command("rps"))
async def cmd_rps(message: Message) -> None:
    await message.answer("<b>Rock, Paper, Scissors</b>\nChoose your move:", reply_markup=_rps_keyboard())


@router.callback_query(F.data.startswith("game:rps:"))
async def cb_rps(callback: CallbackQuery) -> None:
    move = (callback.data or "").split(":")[-1]
    if move == "menu":
        if callback.message:
            await callback.message.edit_text(
                "<b>Rock, Paper, Scissors</b>\nChoose your move:",
                reply_markup=_rps_keyboard(),
            )
        await callback.answer()
        return

    bot_move = random.choice(["rock", "paper", "scissors"])
    wins = {("rock", "scissors"), ("paper", "rock"), ("scissors", "paper")}
    if move == bot_move:
        outcome = "It's a tie!"
        await db.games.record_result(callback.from_user.id, "rps", won=False, score=1)
    elif (move, bot_move) in wins:
        outcome = "You win!"
        await db.games.record_result(callback.from_user.id, "rps", won=True, score=5)
    else:
        outcome = "Bot wins!"
        await db.games.record_result(callback.from_user.id, "rps", won=False, score=0)

    if callback.message:
        await callback.message.edit_text(
            f"<b>Rock, Paper, Scissors</b>\n\n"
            f"You chose: <b>{move.title()}</b>\n"
            f"Bot chose: <b>{bot_move.title()}</b>\n\n"
            f"<b>{outcome}</b>",
            reply_markup=_rps_keyboard(),
        )
    await callback.answer()


@router.message(Command("dice"))
async def cmd_dice(message: Message) -> None:
    sent = await message.answer_dice(emoji="🎲")
    if message.from_user and sent.dice:
        val = sent.dice.value
        await db.games.record_result(message.from_user.id, "dice", won=(val == 6), score=val)


@router.callback_query(F.data == "game:dice")
async def cb_dice(callback: CallbackQuery) -> None:
    if callback.message:
        sent = await callback.message.answer_dice(emoji="🎲")
        if sent.dice:
            val = sent.dice.value
            await db.games.record_result(callback.from_user.id, "dice", won=(val == 6), score=val)
    await callback.answer()


@router.message(Command("leaderboard"))
async def cmd_leaderboard(message: Message) -> None:
    await message.answer(await _format_leaderboard(), reply_markup=back_to_menu_keyboard("menu:games"))


@router.callback_query(F.data == "game:leaderboard")
async def cb_leaderboard(callback: CallbackQuery) -> None:
    if callback.message:
        await callback.message.edit_text(
            await _format_leaderboard(), reply_markup=back_to_menu_keyboard("menu:games")
        )
    await callback.answer()


async def _format_leaderboard() -> str:
    rows = await db.games.leaderboard(limit=10)
    if not rows:
        return "<b>Leaderboard</b>\n\nNo games played yet!"
    lines = ["<b>Games Leaderboard</b>\n"]
    for idx, (score, user) in enumerate(rows, start=1):
        label = f"@{user.username}" if user.username else (user.first_name or str(user.id))
        lines.append(
            f"{idx}. <b>{escape_html(label)}</b> — {escape_html(score.game_name)} | "
            f"Wins: <code>{score.wins}</code> | Best: <code>{score.high_score}</code>"
        )
    return "\n".join(lines)
