from __future__ import annotations

from sqladmin import Admin, ModelView

from database.models import (
    BotSetting,
    ChannelSchedule,
    DownloadLog,
    GameScore,
    GitHubSubscription,
    GroupConfig,
    GroupWarning,
    MonitoredSite,
    Note,
    Reminder,
    RSSSubscription,
    ShortUrl,
    User,
)


class UserAdmin(ModelView, model=User):
    name = "User"
    name_plural = "Users"
    icon = "fa-solid fa-users"
    column_list = [User.id, User.username, User.first_name, User.is_admin, User.is_banned, User.commands_count, User.downloads_count, User.last_active]
    column_searchable_list = [User.username, User.first_name]
    column_sortable_list = [User.id, User.commands_count, User.downloads_count, User.last_active]


class BotSettingAdmin(ModelView, model=BotSetting):
    name = "Setting"
    name_plural = "Bot Settings"
    icon = "fa-solid fa-sliders"
    column_list = [BotSetting.key, BotSetting.value, BotSetting.updated_at]
    column_searchable_list = [BotSetting.key]


class GitHubSubscriptionAdmin(ModelView, model=GitHubSubscription):
    name = "GitHub Sub"
    name_plural = "GitHub Subscriptions"
    icon = "fa-brands fa-github"
    column_list = [GitHubSubscription.id, GitHubSubscription.user_id, GitHubSubscription.language, GitHubSubscription.is_active, GitHubSubscription.last_sent_date]


class ReminderAdmin(ModelView, model=Reminder):
    name = "Reminder"
    name_plural = "Reminders"
    icon = "fa-solid fa-bell"
    column_list = [Reminder.id, Reminder.user_id, Reminder.schedule_type, Reminder.run_at, Reminder.is_active]


class NoteAdmin(ModelView, model=Note):
    name = "Note"
    name_plural = "Notes"
    icon = "fa-solid fa-note-sticky"
    column_list = [Note.id, Note.user_id, Note.title, Note.tags, Note.updated_at]


class RSSSubscriptionAdmin(ModelView, model=RSSSubscription):
    name = "RSS Feed"
    name_plural = "RSS Subscriptions"
    icon = "fa-solid fa-rss"
    column_list = [RSSSubscription.id, RSSSubscription.user_id, RSSSubscription.title, RSSSubscription.is_active]


class MonitoredSiteAdmin(ModelView, model=MonitoredSite):
    name = "Monitored Site"
    name_plural = "Monitored Sites"
    icon = "fa-solid fa-eye"
    column_list = [MonitoredSite.id, MonitoredSite.name, MonitoredSite.url, MonitoredSite.last_status, MonitoredSite.is_active]


class GroupConfigAdmin(ModelView, model=GroupConfig):
    name = "Group Config"
    name_plural = "Group Configs"
    icon = "fa-solid fa-people-group"
    column_list = [GroupConfig.chat_id, GroupConfig.title, GroupConfig.welcome_enabled, GroupConfig.anti_spam_enabled, GroupConfig.max_warns]


class GroupWarningAdmin(ModelView, model=GroupWarning):
    name = "Group Warning"
    name_plural = "Group Warnings"
    icon = "fa-solid fa-triangle-exclamation"
    column_list = [GroupWarning.id, GroupWarning.chat_id, GroupWarning.user_id, GroupWarning.reason, GroupWarning.created_at]


class ChannelScheduleAdmin(ModelView, model=ChannelSchedule):
    name = "Channel Post"
    name_plural = "Channel Schedules"
    icon = "fa-solid fa-paper-plane"
    column_list = [ChannelSchedule.id, ChannelSchedule.channel_id, ChannelSchedule.schedule_at, ChannelSchedule.is_sent]


class ShortUrlAdmin(ModelView, model=ShortUrl):
    name = "Short URL"
    name_plural = "Short URLs"
    icon = "fa-solid fa-link"
    column_list = [ShortUrl.id, ShortUrl.code, ShortUrl.original_url, ShortUrl.clicks]


class DownloadLogAdmin(ModelView, model=DownloadLog):
    name = "Download Log"
    name_plural = "Download Logs"
    icon = "fa-solid fa-download"
    column_list = [DownloadLog.id, DownloadLog.user_id, DownloadLog.platform, DownloadLog.format_type, DownloadLog.status, DownloadLog.created_at]


class GameScoreAdmin(ModelView, model=GameScore):
    name = "Game Score"
    name_plural = "Game Scores"
    icon = "fa-solid fa-gamepad"
    column_list = [GameScore.id, GameScore.user_id, GameScore.game_name, GameScore.wins, GameScore.plays, GameScore.high_score]


def register_sqladmin_views(admin: Admin) -> None:
    for view in (
        UserAdmin,
        BotSettingAdmin,
        GitHubSubscriptionAdmin,
        ReminderAdmin,
        NoteAdmin,
        RSSSubscriptionAdmin,
        MonitoredSiteAdmin,
        GroupConfigAdmin,
        GroupWarningAdmin,
        ChannelScheduleAdmin,
        ShortUrlAdmin,
        DownloadLogAdmin,
        GameScoreAdmin,
    ):
        admin.add_view(view)
