from typing import Optional
import discord
from discord import app_commands
from discord.ext import commands

from api_client import BackendError, api_client


class AdminCog(commands.GroupCog, name="admin"):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    browser_group = app_commands.Group(name="browser", description="Admin browser controls")
    user_group = app_commands.Group(name="user", description="Admin user inspection")
    system_group = app_commands.Group(name="system", description="Admin system status")

    @browser_group.command(name="list", description="List all user browser instances")
    async def browser_list(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            items = await api_client.request(
                "GET", "/admin/browsers", str(interaction.user.id), interaction.user.name
            )
            if not items:
                await interaction.followup.send("No browser instances registered.", ephemeral=True)
                return
            lines = [
                f"`{b['browser_id']}` | User `{b['discord_user_id']}` | **{b['state']}** | Crashes: {b['crash_count']}"
                for b in items[:25]
            ]
            embed = discord.Embed(
                title=f"All Browsers ({len(items)})",
                description="\n".join(lines),
                color=discord.Color.gold(),
            )
            await interaction.followup.send(embed=embed, ephemeral=True)
        except BackendError as exc:
            await interaction.followup.send(f"Admin error: {exc.detail}", ephemeral=True)

    @browser_group.command(name="inspect", description="Inspect a browser instance's health and resource usage")
    async def browser_inspect(self, interaction: discord.Interaction, browser_id: str):
        await interaction.response.defer(ephemeral=True)
        try:
            d = await api_client.request(
                "GET", f"/admin/browsers/{browser_id}/inspect", str(interaction.user.id), interaction.user.name
            )
            m = d["metrics"]
            embed = discord.Embed(title=f"Admin Inspect — {d['browser_id']}", color=discord.Color.gold())
            embed.add_field(name="Owner", value=f"`{d['discord_user_id']}`", inline=True)
            embed.add_field(name="State", value=d["state"], inline=True)
            embed.add_field(name="CPU / RAM", value=f"{m['cpu_percent']}% / {m['ram_mb']} MB", inline=True)
            embed.add_field(name="Crashes", value=str(d["crash_count"]), inline=True)
            await interaction.followup.send(embed=embed, ephemeral=True)
        except BackendError as exc:
            await interaction.followup.send(f"Admin error: {exc.detail}", ephemeral=True)

    @browser_group.command(name="stop", description="Force-stop a user's browser instance")
    async def browser_stop(self, interaction: discord.Interaction, browser_id: str):
        await interaction.response.defer(ephemeral=True)
        try:
            res = await api_client.request(
                "POST", f"/admin/browsers/{browser_id}/stop", str(interaction.user.id), interaction.user.name
            )
            await interaction.followup.send(f"Stopped `{res['browser_id']}` (state: `{res['state']}`).", ephemeral=True)
        except BackendError as exc:
            await interaction.followup.send(f"Admin error: {exc.detail}", ephemeral=True)

    @browser_group.command(name="restart", description="Restart a user's browser instance")
    async def browser_restart(self, interaction: discord.Interaction, browser_id: str):
        await interaction.response.defer(ephemeral=True)
        try:
            res = await api_client.request(
                "POST", f"/admin/browsers/{browser_id}/restart", str(interaction.user.id), interaction.user.name, timeout=60.0
            )
            await interaction.followup.send(f"Restarted `{res['browser_id']}` (state: `{res['state']}`).", ephemeral=True)
        except BackendError as exc:
            await interaction.followup.send(f"Admin error: {exc.detail}", ephemeral=True)

    @browser_group.command(name="limits", description="Update resource limits for a Discord user")
    async def browser_limits(
        self,
        interaction: discord.Interaction,
        discord_user_id: str,
        max_ram_mb: Optional[int] = None,
        max_cpu_cores: Optional[float] = None,
        max_tabs: Optional[int] = None,
        max_storage_mb: Optional[int] = None,
    ):
        await interaction.response.defer(ephemeral=True)
        payload = {
            k: v
            for k, v in {
                "max_ram_mb": max_ram_mb,
                "max_cpu_cores": max_cpu_cores,
                "max_tabs": max_tabs,
                "max_storage_mb": max_storage_mb,
            }.items()
            if v is not None
        }
        try:
            await api_client.request(
                "PATCH",
                f"/admin/users/{discord_user_id}/limits",
                str(interaction.user.id),
                interaction.user.name,
                json=payload,
            )
            await interaction.followup.send(f"Updated limits for `{discord_user_id}`: {payload}", ephemeral=True)
        except BackendError as exc:
            await interaction.followup.send(f"Admin error: {exc.detail}", ephemeral=True)

    @browser_group.command(name="maintenance", description="Toggle maintenance mode or max active browsers")
    async def browser_maintenance(
        self,
        interaction: discord.Interaction,
        enabled: bool,
        reason: Optional[str] = None,
        max_active_browsers: Optional[int] = None,
    ):
        await interaction.response.defer(ephemeral=True)
        try:
            res = await api_client.request(
                "POST",
                "/admin/system/maintenance",
                str(interaction.user.id),
                interaction.user.name,
                json={
                    "maintenance_mode": enabled,
                    "reason": reason,
                    "max_active_browsers": max_active_browsers,
                },
            )
            await interaction.followup.send(
                f"Maintenance mode: `{res['maintenance_mode']}` | Max active browsers: `{res['max_active_browsers']}`",
                ephemeral=True,
            )
        except BackendError as exc:
            await interaction.followup.send(f"Admin error: {exc.detail}", ephemeral=True)

    @user_group.command(name="inspect", description="Inspect a user's limits and browser assignment")
    async def user_inspect(self, interaction: discord.Interaction, discord_user_id: str):
        await interaction.response.defer(ephemeral=True)
        try:
            u = await api_client.request(
                "GET", f"/admin/users/{discord_user_id}/inspect", str(interaction.user.id), interaction.user.name
            )
            await interaction.followup.send(
                f"User `{u['username']}` (`{u['discord_id']}`) | Browser: `{u['browser_id']}` ({u['browser_state']}) | Limits: `{u['limits']}`",
                ephemeral=True,
            )
        except BackendError as exc:
            await interaction.followup.send(f"Admin error: {exc.detail}", ephemeral=True)

    @system_group.command(name="status", description="View overall Railway platform capacity and health")
    async def system_status(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            s = await api_client.request(
                "GET", "/admin/system/status", str(interaction.user.id), interaction.user.name
            )
            embed = discord.Embed(title="Platform System Status", color=discord.Color.gold())
            embed.add_field(
                name="Active Browsers",
                value=f"{s['online_browsers']} / {s['max_active_browsers']} (Total: {s['total_browsers']})",
                inline=True,
            )
            embed.add_field(name="Maintenance", value=str(s["maintenance_mode"]), inline=True)
            embed.add_field(name="Volume Free", value=f"{s['volume_free_gb']} GB", inline=True)
            await interaction.followup.send(embed=embed, ephemeral=True)
        except BackendError as exc:
            await interaction.followup.send(f"Admin error: {exc.detail}", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(AdminCog(bot))
