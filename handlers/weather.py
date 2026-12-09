from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.filters import FeatureEnabledFilter
from bot.keyboards import back_to_menu_keyboard
from bot.states import WeatherStates
from bot.utils import escape_html, extract_command_args, safe_edit_or_send
from services.weather_service import WeatherReport, weather_service

router = Router(name="weather")
router.message.filter(FeatureEnabledFilter("feature_weather"))
router.callback_query.filter(FeatureEnabledFilter("feature_weather"))


def _weather_keyboard(city_query: str, active_tab: str) -> InlineKeyboardMarkup:
    safe_city = city_query.strip()[:35]
    builder = InlineKeyboardBuilder()
    builder.button(
        text="• Current •" if active_tab == "now" else "Current",
        callback_data=f"wx:now:{safe_city}",
    )
    builder.button(
        text="• 24h Forecast •" if active_tab == "24h" else "24h Forecast",
        callback_data=f"wx:24h:{safe_city}",
    )
    builder.button(
        text="• 7-Day Forecast •" if active_tab == "7d" else "7-Day Forecast",
        callback_data=f"wx:7d:{safe_city}",
    )
    builder.button(text="Main Menu", callback_data="menu:home")
    builder.adjust(3, 1)
    return builder.as_markup()


def _format_now(report: WeatherReport) -> str:
    cur = report.current
    sunrise = str(cur.get("sunrise") or "").split("T")[-1]
    sunset = str(cur.get("sunset") or "").split("T")[-1]
    return (
        f"<b>Weather — {escape_html(report.city_label)}</b>\n"
        f"<i>Timezone: {escape_html(report.timezone)}</i>\n\n"
        f"• <b>Condition:</b> {escape_html(cur.get('condition'))}\n"
        f"• <b>Temperature:</b> <code>{cur.get('temp')}°C</code> (feels like <code>{cur.get('feels_like')}°C</code>)\n"
        f"• <b>Humidity:</b> <code>{cur.get('humidity')}%</code>\n"
        f"• <b>Wind Speed:</b> <code>{cur.get('wind_speed')} km/h</code>\n"
        f"• <b>Rain Probability:</b> <code>{cur.get('rain_prob')}%</code>\n"
        f"• <b>Sunrise / Sunset:</b> <code>{escape_html(sunrise)}</code> / <code>{escape_html(sunset)}</code>"
    )


def _format_24h(report: WeatherReport) -> str:
    lines = [f"<b>24-Hour Forecast — {escape_html(report.city_label)}</b>\n"]
    for item in report.hourly_24h[::3]:
        hour = str(item["time"]).split("T")[-1]
        cond = weather_service.describe_code(item.get("code"))
        lines.append(
            f"• <code>{hour}</code> | <b>{item['temp']}°C</b> | Rain: {item['rain_prob']}% | {escape_html(cond)}"
        )
    return "\n".join(lines)


def _format_7d(report: WeatherReport) -> str:
    lines = [f"<b>7-Day Forecast — {escape_html(report.city_label)}</b>\n"]
    for day in report.daily_7d:
        cond = weather_service.describe_code(day.get("code"))
        lines.append(
            f"• <code>{day['date']}</code> | <b>{day['t_min']}°C .. {day['t_max']}°C</b> | "
            f"Rain: {day['rain_prob']}% | Wind: {day['wind_max']} km/h | {escape_html(cond)}"
        )
    return "\n".join(lines)


@router.message(Command("weather"))
async def cmd_weather(message: Message, state: FSMContext) -> None:
    city = extract_command_args(message.text)
    if not city:
        await state.set_state(WeatherStates.waiting_for_city)
        await message.answer(
            "Enter a city name (e.g., <code>London</code>, <code>Tokyo</code>, <code>New York</code>):",
            reply_markup=back_to_menu_keyboard("menu:home"),
        )
        return
    report, err = await weather_service.get_weather_by_city(city)
    if not report:
        await message.answer(escape_html(err))
        return
    await message.answer(_format_now(report), reply_markup=_weather_keyboard(city, "now"))


@router.callback_query(F.data == "menu:weather")
async def cb_menu_weather(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(WeatherStates.waiting_for_city)
    if callback.message:
        await safe_edit_or_send(
            callback.message,
            "🌦 <b>Prakiraan Cuaca</b>\n\nKirim nama kota untuk melihat kondisi saat ini, prakiraan 24 jam, dan 7 hari ke depan:",
            reply_markup=back_to_menu_keyboard("menu:home"),
        )
    await callback.answer()


@router.message(WeatherStates.waiting_for_city)
async def state_weather_city(message: Message, state: FSMContext) -> None:
    if not message.text:
        return
    city = message.text.strip()
    await state.clear()
    report, err = await weather_service.get_weather_by_city(city)
    if not report:
        await message.answer(escape_html(err))
        return
    await message.answer(_format_now(report), reply_markup=_weather_keyboard(city, "now"))


@router.callback_query(F.data.startswith("wx:"))
async def cb_weather_tab(callback: CallbackQuery) -> None:
    parts = (callback.data or "").split(":", 2)
    if len(parts) != 3:
        await callback.answer()
        return
    _, tab, city = parts
    report, err = await weather_service.get_weather_by_city(city)
    if not report:
        await callback.answer(err[:180], show_alert=True)
        return
    if tab == "24h":
        text = _format_24h(report)
    elif tab == "7d":
        text = _format_7d(report)
    else:
        text = _format_now(report)
        tab = "now"
    if callback.message:
        try:
            await callback.message.edit_text(text, reply_markup=_weather_keyboard(city, tab))
        except Exception:
            pass
    await callback.answer()
