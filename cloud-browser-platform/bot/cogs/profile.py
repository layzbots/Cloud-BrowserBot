import discord
from discord import app_commands
from discord.ext import commands

from api_client import BackendError, api_client
from views import ConfirmActionView


class ProfileCog(commands.GroupCog, name="profile"):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="info", description="View your persistent browser profile details")
    async def info(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            p = await api_client.request(
                "GET", "/profile/info", str(interaction.user.id), interaction.user.name
            )
            used_mb = round(p["storage_used_bytes"] / (1024 * 1024), 2)
            limit_mb = round(p["storage_limit_bytes"] / (1024 * 1024), 2)
            embed = discord.Embed(title=f"Profile — {p['browser_id']}", color=discord.Color.teal())
            embed.add_field(name="Profile ID", value=f"`{p['profile_id']}`", inline=True)
            embed.add_field(name="Health", value=p["profile_health"], inline=True)
            embed.add_field(name="Storage", value=f"{used_mb} / {limit_mb} MB", inline=True)
            embed.add_field(name="Extensions", value=str(p["extension_count"]), inline=True)
            embed.add_field(name="Backups", value=str(p["backup_count"]), inline=True)
            await interaction.followup.send(embed=embed, ephemeral=True)
        except BackendError as exc:
            await interaction.followup.send(f"Error: {exc.detail}", ephemeral=True)

    @app_commands.command(name="storage", description="Inspect detailed profile storage breakdown")
    async def storage(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            s = await api_client.request(
                "GET", "/profile/storage", str(interaction.user.id), interaction.user.name
            )
            mb = lambda b: round(b / (1024 * 1024), 2)
            embed = discord.Embed(title="Profile Storage Breakdown", color=discord.Color.teal())
            embed.add_field(name="Profile Data", value=f"{mb(s['profile_bytes'])} MB", inline=True)
            embed.add_field(name="Extensions", value=f"{mb(s['extensions_bytes'])} MB", inline=True)
            embed.add_field(name="Backups", value=f"{mb(s['backups_bytes'])} MB", inline=True)
            embed.add_field(name="Total Used", value=f"{mb(s['total_bytes'])} / {mb(s['limit_bytes'])} MB", inline=False)
            await interaction.followup.send(embed=embed, ephemeral=True)
        except BackendError as exc:
            await interaction.followup.send(f"Error: {exc.detail}", ephemeral=True)

    @app_commands.command(name="backup", description="Create a compressed, verified backup of your browser profile")
    async def backup(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            b = await api_client.request(
                "POST", "/profile/backup", str(interaction.user.id), interaction.user.name, timeout=90.0
            )
            size_mb = round(b["size_bytes"] / (1024 * 1024), 2)
            await interaction.followup.send(
                f"Backup `{b['id']}` created (`{size_mb} MB`, SHA-256 `{b['sha256'][:12]}...`).",
                ephemeral=True,
            )
        except BackendError as exc:
            await interaction.followup.send(f"Backup failed: {exc.detail}", ephemeral=True)

    @app_commands.command(name="restore", description="Restore your browser profile from a backup ID")
    async def restore(self, interaction: discord.Interaction, backup_id: str):
        async def _do_restore(btn_interaction: discord.Interaction):
            await btn_interaction.response.edit_message(content="Restoring profile (creating recovery point first)...", view=None)
            try:
                res = await api_client.request(
                    "POST",
                    "/profile/restore",
                    str(btn_interaction.user.id),
                    btn_interaction.user.name,
                    json={"backup_id": backup_id},
                    timeout=90.0,
                )
                await btn_interaction.edit_original_response(
                    content=f"Profile restored from `{res['restored_backup_id']}` (recovery point: `{res['recovery_point_id']}`)."
                )
            except BackendError as exc:
                await btn_interaction.edit_original_response(content=f"Restore failed: {exc.detail}")

        await interaction.response.send_message(
            f"Restore profile from `{backup_id}`? A recovery point of your current profile will be saved first.",
            view=ConfirmActionView(interaction.user.id, _do_restore),
            ephemeral=True,
        )

    @app_commands.command(name="reset", description="Reset your browser profile (clears cookies, sessions, history)")
    async def reset(self, interaction: discord.Interaction):
        async def _do_reset(btn_interaction: discord.Interaction):
            await btn_interaction.response.edit_message(content="Resetting browser profile...", view=None)
            try:
                res = await api_client.request(
                    "POST",
                    "/profile/reset",
                    str(btn_interaction.user.id),
                    btn_interaction.user.name,
                    json={"confirm": True},
                )
                await btn_interaction.edit_original_response(
                    content=f"Profile for `{res['browser_id']}` has been reset."
                )
            except BackendError as exc:
                await btn_interaction.edit_original_response(content=f"Reset failed: {exc.detail}")

        await interaction.response.send_message(
            "⚠️ **Warning**: This will permanently delete your cookies, login sessions, history, and bookmarks. Confirm?",
            view=ConfirmActionView(interaction.user.id, _do_reset),
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ProfileCog(bot))
