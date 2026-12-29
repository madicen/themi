"""IN20b: Discord as a channel module. With it, each person talks to Themi in a direct message
with the household's own Discord bot, and one channel of their server can be the group.

Themi opens the connection, so it needs no public address. The channel is
`themi.channels.discord`.
"""

from __future__ import annotations

from pathlib import Path

from themi.migration import ownership as own
from themi.modules import Module, ModuleContext, ModuleSetup, Outside, icons
from themi.modules.base import ModuleError
from themi.modules.groups import TALKING
from themi.modules.settings import ModuleSettings, env_field
from themi.storage.secrets import Secret

NAME = "discord"
# What the bot asks for in the server: see channels, react, write, show long messages, send
# files, read what was said while Themi was away.
PERMISSIONS = 1 << 10 | 1 << 6 | 1 << 11 | 1 << 14 | 1 << 15 | 1 << 16
INVITE = (
    "https://discord.com/oauth2/authorize?client_id={app}&scope=bot+applications.commands"
    "&permissions={permissions}"
)


class DiscordSettings(ModuleSettings):
    bot_token: Secret | None = env_field(
        "DISCORD_BOT_TOKEN",
        secret=True,
        ask="Discord bot token",
        help="discord.com/developers/applications: your app, Bot, Reset Token",
    )


class DiscordModule(Module):
    """People's chats with Themi, in Discord."""

    name = NAME
    title = "Discord"
    group = TALKING
    icon = icons.CHAT
    summary = "Each person chats with Themi in Discord, and your server can have a group with it."
    outside = Outside("Discord")
    cost = "Free"
    kind = "channel"
    settings = DiscordSettings
    migrations = Path(__file__).parent / "discord_schema"
    ownership = own.tables(
        {
            "discord_chats": own.local(),
            "discord_messages": own.member(choice=own.HISTORY),
        }
    )
    website = "Each person sends Themi their code in a direct message, from /family."

    def __init__(self, bot_token: Secret | None = None, *, base_url: str | None = None) -> None:
        self.bot_token = bot_token
        self.base_url = base_url  # the fake's, in tests

    @classmethod
    def build(cls, setup: ModuleSetup) -> Module | None:
        return cls(setup.read(DiscordSettings).bot_token)

    async def check(self) -> str | None:
        from themi.channels.discord_api import DISCORD_API, DiscordApi, DiscordError

        if self.bot_token is None:
            return "Discord needs its bot token."
        api = DiscordApi(self.bot_token, base_url=self.base_url or DISCORD_API)
        try:
            app = await api.call("GET", "/applications/@me")
            servers = await api.call("GET", "/users/@me/guilds")
        except DiscordError as exc:
            if exc.status == 401:
                return "Discord doesn't know that token. Make a new one with Reset Token."
            return f"Discord said no ({exc.status} {exc.message})."
        finally:
            await api.close()
        if not servers:
            link = INVITE.format(app=app["id"], permissions=PERMISSIONS)
            return f"the token is right, but Themi isn't in a server yet. Add it here: {link}"
        self.found = f"in the server {' and '.join(str(s['name']) for s in servers)}"
        return None

    def install(self, ctx: ModuleContext) -> None:
        if NAME in ctx.services.channels:
            return  # the channel was given by the app already (tests)
        if self.bot_token is None:
            raise ModuleError("discord needs DISCORD_BOT_TOKEN (see its guide)")
        from themi.channels.discord import DiscordChannel
        from themi.channels.discord_api import DISCORD_API
        from themi.channels.outbox import Priority

        services = ctx.services
        channel = DiscordChannel.from_token(
            services.store, self.bot_token, base_url=self.base_url or DISCORD_API
        )

        async def tell_admins(about: str, words: str) -> None:
            for member in services.store.list_members():
                if member.is_admin:
                    await services.outbox.send(
                        member,
                        words,
                        priority=Priority.NORMAL,
                        kind="system",
                        dedupe_key=f"discord:{about}",
                    )

        def stopped(words: str) -> None:
            if services.start_report is not None:
                services.start_report.note(NAME, "failed", "channel", words)

        channel.tell_admins = tell_admins
        channel.stopped_for_good = stopped
        ctx.provide(channel)
        ctx.channel(NAME, channel)
