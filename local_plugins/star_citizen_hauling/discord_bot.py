# Copyright (C) 2026 EMCS (Gremlin Ex (GEX) contributions)
#
# Written for Gremlin Ex by Muchimi
# Some portions are derived from the original 2019 Joystick Gremlin by Lionel Ott and other contributors.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.

"""Post hauling PNGs from the local GEX page to a channel chosen in Discord."""

import argparse
import asyncio
import os
import sys
from getpass import getpass
from hmac import compare_digest
from io import BytesIO
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

_MANAGED_CONSOLE = __name__ == "__main__" and os.name == "nt" and "--minimized-console" in sys.argv[1:]
_SW_SHOWMINNOACTIVE = 7
_SW_RESTORE = 9


def _set_console_window(show):
    if not _MANAGED_CONSOLE:
        return
    from ctypes import windll, wintypes

    get_console_window = windll.kernel32.GetConsoleWindow
    get_console_window.restype = wintypes.HWND
    hwnd = get_console_window()
    if hwnd:
        show_window = windll.user32.ShowWindowAsync
        show_window.argtypes = (wintypes.HWND, wintypes.INT)
        show_window(hwnd, show)


def _pause_on_exit_error():
    if _MANAGED_CONSOLE and sys.stdin is not None and sys.stdin.isatty():
        try:
            input("Press Enter to close the bot console...")
        except (EOFError, KeyboardInterrupt):
            pass


def _console_exception_hook(exc_type, exception, traceback):
    _set_console_window(_SW_RESTORE)
    sys.__excepthook__(exc_type, exception, traceback)
    _pause_on_exit_error()


def _report_console_error(message):
    _set_console_window(_SW_RESTORE)
    print(message, file=sys.stderr, flush=True)


if _MANAGED_CONSOLE:
    # Install before optional bot dependencies are imported.
    sys.excepthook = _console_exception_hook
    _set_console_window(_SW_SHOWMINNOACTIVE)

import discord
from aiohttp import web
from discord import app_commands

HOST, PORT = "127.0.0.1", 8766
MAX_PNG_BYTES = 20_000_000
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def local_origin(value):
    try:
        url = urlsplit(value)
        if (url.scheme in ("http", "https") and url.hostname in ("127.0.0.1", "localhost", "::1")
                and not (url.username or url.password or url.path or url.query or url.fragment)):
            url.port  # Validate the port.  # noqa: B018
            return value
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("Use the local catalog origin, for example http://127.0.0.1:8080")


def upload_app(bot, origin, pairing_key):
    """Keep uploads on loopback and require both the configured origin and pairing key."""
    key = pairing_key.encode("ascii")
    send_lock = asyncio.Lock()

    @web.middleware
    async def authorize(request, handler):
        if request.host != f"{HOST}:{PORT}" or request.headers.get("Origin") != origin:
            return web.json_response({"error": "The hauling page origin is not allowed."}, status=403)
        cors = {"Access-Control-Allow-Origin": origin, "Cache-Control": "no-store", "Vary": "Origin"}
        if request.method == "OPTIONS":
            return web.Response(status=204, headers={
                **cors, "Access-Control-Allow-Methods": "GET, POST",
                "Access-Control-Allow-Headers": "Content-Type, X-Hauling-Key",
                "Access-Control-Allow-Private-Network": "true",
            })
        pairing = request.method == "GET" and request.path == "/pair"
        if not pairing and not compare_digest(request.headers.get("X-Hauling-Key", "").encode("utf-8"), key):
            return web.json_response({"error": "Reconnect to the local Discord bot and try again."}, status=401, headers=cors)
        try:
            response = await handler(request)
        except web.HTTPRequestEntityTooLarge:
            response = web.json_response({"error": "PNG exceeds the bot's upload limit."}, status=413)
        response.headers.update(cors)
        return response

    async def pair(_request):
        ready = bot.is_ready()
        channel = bot.destination if ready else None
        return web.json_response({"key": pairing_key, "ready": ready, "channel": channel.name if channel else None})

    async def destination(_request):
        channel = bot.destination
        if not bot.is_ready():
            return web.json_response({"error": "The local bot is connecting to Discord."}, status=503)
        if channel is None:
            return web.json_response({"error": "Run /hauling_here in the Discord channel first."}, status=409)
        return web.json_response({
            "id": str(channel.id), "name": channel.name,
            "max_bytes": min(MAX_PNG_BYTES, channel.guild.filesize_limit),
        })

    async def upload(request):
        try:
            part, total = (int(request.query[name]) for name in ("part", "total"))
            if not 1 <= part <= total:
                raise ValueError
        except (KeyError, ValueError):
            return web.json_response({"error": "Invalid image part number."}, status=400)
        if request.content_type != "image/png":
            return web.json_response({"error": "Expected a PNG image."}, status=415)
        png = await request.read()
        if len(png) < 33 or not png.startswith(PNG_SIGNATURE) or png[12:16] != b"IHDR":
            return web.json_response({"error": "Invalid PNG image."}, status=400)
        async with send_lock:
            channel = bot.destination
            if not bot.is_ready() or channel is None or str(channel.id) != request.query.get("channel"):
                return web.json_response({"error": "The Discord destination changed. Enable uploads again to use it."}, status=409)
            if len(png) > min(MAX_PNG_BYTES, channel.guild.filesize_limit):
                return web.json_response({"error": "PNG exceeds this Discord server's upload limit."}, status=413)
            caption = "Star Citizen hauling plan" if total == 1 else f"Star Citizen hauling plan ({part}/{total})"
            filename = "hauling-plan.png" if total == 1 else f"hauling-plan-{part}-of-{total}.png"
            with BytesIO(png) as stream:
                attachment = discord.File(stream, filename=filename)
                try:
                    message = await channel.send(caption, file=attachment, allowed_mentions=discord.AllowedMentions.none())
                except discord.Forbidden as error:
                    _report_console_error(f"Discord denied the hauling upload: {error}")
                    return web.json_response({"error": "Give the bot permission to send messages and attach files."}, status=403)
                except discord.HTTPException as error:
                    _report_console_error(f"Discord could not accept the hauling upload: {error}")
                    return web.json_response({"error": "Discord could not accept the image."}, status=502)
                finally:
                    attachment.close()
        return web.json_response({"message": message.jump_url})

    app = web.Application(middlewares=[authorize], client_max_size=MAX_PNG_BYTES + 1)
    app.router.add_route("OPTIONS", "/{path:.*}", destination)
    app.router.add_get("/pair", pair, allow_head=False)
    app.router.add_get("/destination", destination)
    app.router.add_post("/upload", upload)
    return app


class HaulingBot(discord.Client):
    def __init__(self, guild_id, owner_id, state_dir):
        super().__init__(intents=discord.Intents(guilds=True))
        self.destination = None
        self.guild = discord.Object(id=guild_id)
        self.owner_id = owner_id
        self._state_dir = state_dir
        self.tree = app_commands.CommandTree(self)
        self.tree.command(name="hauling_here", description="Send hauling plans to this channel", guild=self.guild)(
            self.hauling_here,
        )

    async def setup_hook(self):
        await self.tree.sync(guild=self.guild)

    async def on_ready(self):
        if self.destination is None:
            await self._restore_destination()
        if self.destination is None:
            print(f"Discord bot connected as {self.user}. Run /hauling_here in your destination channel.", flush=True)
        else:
            print(f"Discord bot connected as {self.user}. Hauling plans go to #{self.destination.name}.", flush=True)

    async def on_error(self, event_method, *args, **kwargs):
        _set_console_window(_SW_RESTORE)
        await super().on_error(event_method, *args, **kwargs)

    def _destination_path(self):
        return self._state_dir / f"discord-destination-{self.application_id}-{self.guild.id}-{self.owner_id}.txt"

    def _save_destination(self, channel):
        path = self._destination_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=path.parent) as directory:
            staged = Path(directory) / path.name
            staged.write_text(str(channel.id), encoding="ascii")
            staged.replace(path)

    async def _restore_destination(self):
        try:
            channel_id = int(self._destination_path().read_text(encoding="ascii"))
        except FileNotFoundError:
            return
        except (OSError, ValueError) as error:
            _report_console_error(f"Could not read the saved hauling channel: {error}")
            return
        if not 0 < channel_id < 2**64:
            _report_console_error("The saved hauling channel ID is invalid.")
            return
        try:
            channel = self.get_channel(channel_id) or await self.fetch_channel(channel_id)
            if isinstance(channel, (discord.TextChannel, discord.Thread)) and channel.guild.id == self.guild.id:
                member = channel.guild.me
                if member is not None and self._can_upload(channel, channel.permissions_for(member)):
                    if self.destination is None:
                        self.destination = channel
                    return
        except (discord.HTTPException, discord.ClientException) as error:
            _report_console_error(f"Could not open the saved hauling channel: {error}")
            return
        _report_console_error("The saved hauling channel is unavailable or the bot lacks permission to post there.")

    @staticmethod
    def _can_upload(channel, permissions):
        can_send = permissions.send_messages_in_threads if isinstance(channel, discord.Thread) else permissions.send_messages
        return permissions.view_channel and permissions.attach_files and can_send

    async def hauling_here(self, interaction: discord.Interaction):
        channel = interaction.channel
        if interaction.user.id != self.owner_id or interaction.guild_id != self.guild.id:
            message = "Only the configured bot owner can choose the hauling channel."
        elif not isinstance(channel, (discord.TextChannel, discord.Thread)):
            message = "Choose a server text channel or thread."
        elif not self._can_upload(channel, interaction.app_permissions):
            message = "Give the bot permission to view the channel, send messages, and attach files."
        else:
            self.destination = channel
            try:
                self._save_destination(channel)
            except OSError as error:
                _report_console_error(f"Could not save the hauling channel: {error}")
                message = f"Hauling plans will go to {channel.mention} for this session. The bot could not save the channel."
            else:
                message = f"Hauling plans will go to {channel.mention}. The bot will remember this channel after restarting."
        await interaction.response.send_message(message, ephemeral=True)


async def run(args, token):
    key = token_urlsafe(24)
    bot = HaulingBot(args.guild_id, args.owner_id, args.state_dir)
    runner = web.AppRunner(upload_app(bot, args.origin, key), access_log=None)
    async with bot:
        await runner.setup()
        try:
            await web.TCPSite(runner, HOST, PORT).start()
            print(f"Hauling catalog: {args.origin}/sc-hauling/", flush=True)
            await bot.start(token)
        finally:
            await runner.cleanup()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--guild-id", type=int, required=True, help="Discord server ID")
    parser.add_argument("--owner-id", type=int, required=True, help="Your Discord user ID")
    parser.add_argument("--origin", type=local_origin, required=True, help="Local GEX page origin with its port")
    parser.add_argument("--state-dir", type=Path, default=Path.home() / "Joystick Gremlin Ex" / "sc-hauling",
                        help="GEX user-data directory for the saved hauling channel")
    parser.add_argument("--minimized-console", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        token = os.environ.get("HAULING_DISCORD_BOT_TOKEN", "").strip()
        if not token:
            _set_console_window(_SW_RESTORE)
            token = getpass("Discord bot token: ").strip()
            if not token:
                parser.error("A Discord bot token is required.")
            _set_console_window(_SW_SHOWMINNOACTIVE)
        asyncio.run(run(args, token))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    try:
        main()
    except SystemExit as error:
        if error.code:
            _set_console_window(_SW_RESTORE)
            _pause_on_exit_error()
        raise
