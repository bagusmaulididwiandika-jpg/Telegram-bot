from __future__ import annotations

from aiogram.fsm.state import State, StatesGroup


class DownloadStates(StatesGroup):
    waiting_for_url = State()


class WeatherStates(StatesGroup):
    waiting_for_city = State()
    waiting_for_reminder_time = State()
    waiting_for_reminder_city = State()


class PrayerStates(StatesGroup):
    waiting_for_city = State()
    waiting_for_city_on = State()


class StickerStates(StatesGroup):
    waiting_for_input = State()


class AIStates(StatesGroup):
    chatting = State()
    waiting_for_summarize = State()
    waiting_for_rewrite = State()
    waiting_for_explain = State()


class ReminderStates(StatesGroup):
    waiting_for_message = State()
    waiting_for_schedule_type = State()
    waiting_for_datetime = State()
    waiting_for_edit_text = State()


class NoteStates(StatesGroup):
    waiting_for_title = State()
    waiting_for_content = State()
    waiting_for_search = State()


class ScraperStates(StatesGroup):
    waiting_for_url = State()
    waiting_for_search_query = State()


class TranslatorStates(StatesGroup):
    waiting_for_text = State()


class QRStates(StatesGroup):
    waiting_for_text = State()
    waiting_for_image = State()


class ShortenerStates(StatesGroup):
    waiting_for_url = State()


class ConverterStates(StatesGroup):
    waiting_for_file = State()


class ChannelStates(StatesGroup):
    waiting_for_channel_id = State()
    waiting_for_content = State()
    waiting_for_schedule_time = State()


class GameStates(StatesGroup):
    guess_number = State()
    trivia = State()


class AdminStates(StatesGroup):
    waiting_for_broadcast = State()
    waiting_for_ban_id = State()
    waiting_for_unban_id = State()
    waiting_for_restore_db = State()
    waiting_for_booru_tags = State()


class ProfileStates(StatesGroup):
    waiting_for_timezone = State()
    waiting_for_language = State()
    waiting_for_ai_model = State()
