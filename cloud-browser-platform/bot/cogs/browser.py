from typing import Optional
import discord
from discord import app_commands
from discord.ext import commands

from api_client import BackendError, api_client
from views import BrowserControlView, ConfirmActionView, build_browser_status_embed


class BrowserCog(commands.GroupCog, name="browser"):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="start", description="Create or start your 24/7 cloud browser")
    async def start(self, interaction: discord.Interaction):
        await interaction.response.defer(thinking=True)
        try:
            data = await api_client.request(
                "POST", "/browsers/start", str(interaction.user.id), interaction.user.name, timeout=60.0
            )
            embed = build_browser_status_embed(data, title="Your browser is ready!")
            await interaction.followup.send(
                embed=embed, view=BrowserControlView(interaction.user.id)
            )
        except BackendError as exc:
            await interaction.followup.send(f"Failed to start browser: {exc.detail}")

    @app_commands.command(name="stop", description="Safely stop your cloud browser while preserving your profile")
    async def stop(self, interaction: discord.Interaction):
        async def _do_stop(btn_interaction: discord.Interaction):
            await btn_interaction.response.edit_message(content="Stopping browser safely...", view=None)
            try:
                data = await api_client.request(
                    "POST", "/browsers/stop", str(btn_interaction.user.id), btn_interaction.user.name
                )
                await btn_interaction.edit_original_response(
                    content=None, embed=build_browser_status_embed(data, title="Browser Stopped")
                )
            except BackendError as exc:
                await btn_interaction.edit_original_response(content=f"Stop failed: {exc.detail}")

        await interaction.response.send_message(
            "Are you sure you want to stop your cloud browser? Your persistent profile, cookies, and extensions will be preserved.",
            view=ConfirmActionView(interaction.user.id, _do_stop),
            ephemeral=True,
        )

    @app_commands.command(name="restart", description="Restart your cloud browser and restore open tabs")
    async def restart(self, interaction: discord.Interaction):
        await interaction.response.defer(thinking=True)
        try:
            data = await api_client.request(
                "POST", "/browsers/restart", str(interaction.user.id), interaction.user.name, timeout=60.0
            )
            await interaction.followup.send(
                embed=build_browser_status_embed(data, title="Browser Restarted"),
                view=BrowserControlView(interaction.user.id),
            )
        except BackendError as exc:
            await interaction.followup.send(f"Restart failed: {exc.detail}")

    @app_commands.command(name="open", description="Generate a private, authenticated link to your cloud browser")
    async def open_link(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            res = await api_client.request(
                "POST", "/browsers/open", str(interaction.user.id), interaction.user.name
            )
            embed = discord.Embed(
                title="Private Browser Access",
                description=(
                    f"**[Open Cloud Browser]({res['access_url']})**\n\n"
                    f"Browser ID: `{res['browser_id']}`\n"
                    f"Expires: `{res['expires_at']}`\n"
                    "Keep this link private. You can revoke active links in the web dashboard."
                ),
                color=discord.Color.green(),
            )
            await interaction.followup.send(embed=embed, ephemeral=True)
        except BackendError as exc:
            await interaction.followup.send(f"Could not generate access link: {exc.detail}", ephemeral=True)

    @app_commands.command(name="status", description="Check your cloud browser status and health")
    async def status(self, interaction: discord.Interaction):
        await interaction.response.defer(thinking=True)
        try:
            data = await api_client.request(
                "GET", "/browsers/status", str(interaction.user.id), interaction.user.name
            )
            await interaction.followup.send(
                embed=build_browser_status_embed(data),
                view=BrowserControlView(interaction.user.id),
            )
        except BackendError as exc:
            await interaction.followup.send(f"Error fetching status: {exc.detail}")

    @app_commands.command(name="tabs", description="List all open tabs in your cloud browser")
    async def tabs(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            tabs = await api_client.request(
                "GET", "/tabs", str(interaction.user.id), interaction.user.name
            )
            if not tabs:
                await interaction.followup.send("No open tabs.", ephemeral=True)
                return
            lines = [
                f"{'🟢' if t['active'] else '⚪'} `{t['tab_id']}` — **{t['title'][:45]}**\n  {t['url'][:90]}"
                for t in tabs
            ]
            embed = discord.Embed(
                title=f"Open Tabs ({len(tabs)})",
                description="\n".join(lines[:20]),
                color=discord.Color.blurple(),
            )
            await interaction.followup.send(embed=embed, ephemeral=True)
        except BackendError as exc:
            await interaction.followup.send(f"Error: {exc.detail}", ephemeral=True)

    @app_commands.command(name="new-tab", description="Open a new tab in your cloud browser")
    @app_commands.describe(url="Optional URL to open")
    async def new_tab(self, interaction: discord.Interaction, url: Optional[str] = None):
        await interaction.response.defer(ephemeral=True)
        try:
            tab = await api_client.request(
                "POST", "/tabs/new", str(interaction.user.id), interaction.user.name, json={"url": url}
            )
            await interaction.followup.send(
                f"Opened tab `{tab['tab_id']}`: **{tab['title']}** ({tab['url']})", ephemeral=True
            )
        except BackendError as exc:
            await interaction.followup.send(f"Failed to open tab: {exc.detail}", ephemeral=True)

    @app_commands.command(name="close-tab", description="Close a specific browser tab")
    @app_commands.describe(tab_id="The Tab ID from /browser tabs")
    async def close_tab(self, interaction: discord.Interaction, tab_id: str):
        await interaction.response.defer(ephemeral=True)
        try:
            await api_client.request(
                "POST", f"/tabs/{tab_id}/close", str(interaction.user.id), interaction.user.name
            )
            await interaction.followup.send(f"Closed tab `{tab_id}`.", ephemeral=True)
        except BackendError as exc:
            await interaction.followup.send(f"Failed to close tab: {exc.detail}", ephemeral=True)

    @app_commands.command(name="switch-tab", description="Switch active focus to a specific tab")
    @app_commands.describe(tab_id="The Tab ID from /browser tabs")
    async def switch_tab(self, interaction: discord.Interaction, tab_id: str):
        await interaction.response.defer(ephemeral=True)
        try:
            tab = await api_client.request(
                "POST", f"/tabs/{tab_id}/switch", str(interaction.user.id), interaction.user.name
            )
            await interaction.followup.send(
                f"Switched to tab `{tab['tab_id']}`: **{tab['title']}** ({tab['url']})", ephemeral=True
            )
        except BackendError as exc:
            await interaction.followup.send(f"Failed to switch tab: {exc.detail}", ephemeral=True)

    @app_commands.command(name="navigate", description="Navigate the active or specified tab to a URL")
    @app_commands.describe(url="Destination URL", tab_id="Optional Tab ID", new_tab="Open in a new tab")
    async def navigate(
        self,
        interaction: discord.Interaction,
        url: str,
        tab_id: Optional[str] = None,
        new_tab: bool = False,
    ):
        await interaction.response.defer(ephemeral=True)
        try:
            tab = await api_client.request(
                "POST",
                "/tabs/navigate",
                str(interaction.user.id),
                interaction.user.name,
                json={"url": url, "tab_id": tab_id, "new_tab": new_tab},
            )
            await interaction.followup.send(
                f"Navigated `{tab['tab_id']}` to **{tab['title']}** ({tab['url']})", ephemeral=True
            )
        except BackendError as exc:
            await interaction.followup.send(f"Navigation failed: {exc.detail}", ephemeral=True)

    @app_commands.command(name="logs", description="View recent browser event logs")
    @app_commands.describe(level="Filter by level: INFO, WARNING, ERROR, CRITICAL")
    async def logs(self, interaction: discord.Interaction, level: Optional[str] = None):
        await interaction.response.defer(ephemeral=True)
        try:
            params = {"limit": 15}
            if level:
                params["level"] = level.upper()
            logs = await api_client.request(
                "GET", "/browsers/logs", str(interaction.user.id), interaction.user.name, params=params
            )
            if not logs:
                await interaction.followup.send("No logs found for that filter.", ephemeral=True)
                return
            lines = [f"`{l['level']}` **{l['event_type']}** — {l['message'][:90]}" for l in logs]
            embed = discord.Embed(
                title="Recent Browser Logs",
                description="\n".join(lines),
                color=discord.Color.dark_teal(),
            )
            await interaction.followup.send(embed=embed, ephemeral=True)
        except BackendError as exc:
            await interaction.followup.send(f"Error: {exc.detail}", ephemeral=True)

    @app_commands.command(name="resources", description="Inspect real-time CPU, RAM, and storage usage")
    async def resources(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            m = await api_client.request(
                "GET", "/browsers/resources", str(interaction.user.id), interaction.user.name
            )
            embed = discord.Embed(title=f"Resources — {m['browser_id']}", color=discord.Color.blue())
            embed.add_field(name="CPU", value=f"{m['cpu_percent']}%", inline=True)
            embed.add_field(name="RAM", value=f"{m['ram_mb']} / {m['ram_limit_mb']} MB", inline=True)
            embed.add_field(name="Processes", value=str(m["process_count"]), inline=True)
            embed.add_field(name="Profile Storage", value=f"{m['profile_storage_mb']} MB", inline=True)
            embed.add_field(name="Extension Storage", value=f"{m['extension_storage_mb']} MB", inline=True)
            embed.add_field(name="Volume Usage", value=f"{m['volume_used_percent']}%", inline=True)
            embed.add_field(name="Open Tabs", value=str(m["open_tabs"]), inline=True)
            embed.add_field(name="Active Viewers", value=str(m["active_connections"]), inline=True)
            await interaction.followup.send(embed=embed, ephemeral=True)
        except BackendError as exc:
            await interaction.followup.send(f"Error: {exc.detail}", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(BrowserCog(bot))
