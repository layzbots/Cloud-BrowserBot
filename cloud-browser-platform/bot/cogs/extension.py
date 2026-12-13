import discord
from discord import app_commands
from discord.ext import commands

from api_client import BackendError, api_client


class ExtensionCog(commands.GroupCog, name="extension"):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def _handle_upload(self, interaction: discord.Interaction, package: discord.Attachment):
        await interaction.response.defer(ephemeral=True, thinking=True)
        if not package.filename.lower().endswith(".zip"):
            await interaction.followup.send("Only `.zip` extension packages are supported.", ephemeral=True)
            return
        try:
            raw_bytes = await package.read()
            res = await api_client.request(
                "POST",
                "/extensions/upload",
                str(interaction.user.id),
                interaction.user.name,
                files={"file": (package.filename, raw_bytes, "application/zip")},
                timeout=60.0,
            )
            msg = (
                f"Installed **{res['name']}** `v{res['version']}` (MV{res['manifest_version']})\n"
                f"Extension ID: `{res['id']}` | Compatibility: `{res['compatibility_state']}`"
            )
            if res.get("restart_required"):
                msg += "\n\n⚠️ Your browser is currently running. Run `/browser restart` to load this extension into Chromium."
            await interaction.followup.send(msg, ephemeral=True)
        except BackendError as exc:
            await interaction.followup.send(f"Extension upload rejected: {exc.detail}", ephemeral=True)

    @app_commands.command(name="upload", description="Upload and validate a Chrome extension (.zip)")
    async def upload(self, interaction: discord.Interaction, package: discord.Attachment):
        await self._handle_upload(interaction, package)

    @app_commands.command(name="install", description="Install a Chrome extension from an attached .zip package")
    async def install(self, interaction: discord.Interaction, package: discord.Attachment):
        await self._handle_upload(interaction, package)

    @app_commands.command(name="list", description="List installed extensions in your browser profile")
    async def list_exts(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            exts = await api_client.request(
                "GET", "/extensions", str(interaction.user.id), interaction.user.name
            )
            if not exts:
                await interaction.followup.send("No extensions installed.", ephemeral=True)
                return
            lines = [
                f"{'✅' if e['enabled'] else '⏸️'} **{e['name']}** `v{e['version']}` (MV{e['manifest_version']}) — `{e['id']}`"
                for e in exts
            ]
            embed = discord.Embed(
                title=f"Extensions ({len(exts)})",
                description="\n".join(lines),
                color=discord.Color.blurple(),
            )
            await interaction.followup.send(embed=embed, ephemeral=True)
        except BackendError as exc:
            await interaction.followup.send(f"Error: {exc.detail}", ephemeral=True)

    @app_commands.command(name="enable", description="Enable an installed extension")
    async def enable(self, interaction: discord.Interaction, extension_id: str):
        await interaction.response.defer(ephemeral=True)
        try:
            res = await api_client.request(
                "POST", f"/extensions/{extension_id}/enable", str(interaction.user.id), interaction.user.name
            )
            note = " Run `/browser restart` to apply." if res.get("restart_required") else ""
            await interaction.followup.send(f"Enabled **{res['name']}**.{note}", ephemeral=True)
        except BackendError as exc:
            await interaction.followup.send(f"Error: {exc.detail}", ephemeral=True)

    @app_commands.command(name="disable", description="Disable an installed extension")
    async def disable(self, interaction: discord.Interaction, extension_id: str):
        await interaction.response.defer(ephemeral=True)
        try:
            res = await api_client.request(
                "POST", f"/extensions/{extension_id}/disable", str(interaction.user.id), interaction.user.name
            )
            note = " Run `/browser restart` to apply." if res.get("restart_required") else ""
            await interaction.followup.send(f"Disabled **{res['name']}**.{note}", ephemeral=True)
        except BackendError as exc:
            await interaction.followup.send(f"Error: {exc.detail}", ephemeral=True)

    @app_commands.command(name="remove", description="Remove an extension from your profile")
    async def remove(self, interaction: discord.Interaction, extension_id: str):
        await interaction.response.defer(ephemeral=True)
        try:
            res = await api_client.request(
                "DELETE", f"/extensions/{extension_id}", str(interaction.user.id), interaction.user.name
            )
            note = " Run `/browser restart` to unload it from the active session." if res.get("restart_required") else ""
            await interaction.followup.send(f"Removed extension `{extension_id}`.{note}", ephemeral=True)
        except BackendError as exc:
            await interaction.followup.send(f"Error: {exc.detail}", ephemeral=True)

    @app_commands.command(name="info", description="Show detailed extension metadata and permissions")
    async def info(self, interaction: discord.Interaction, extension_id: str):
        await interaction.response.defer(ephemeral=True)
        try:
            e = await api_client.request(
                "GET", f"/extensions/{extension_id}/info", str(interaction.user.id), interaction.user.name
            )
            embed = discord.Embed(title=e["name"], color=discord.Color.blurple())
            embed.add_field(name="ID", value=f"`{e['id']}`", inline=True)
            embed.add_field(name="Version", value=e["version"], inline=True)
            embed.add_field(name="Manifest", value=f"MV{e['manifest_version']}", inline=True)
            embed.add_field(name="State", value="Enabled" if e["enabled"] else "Disabled", inline=True)
            embed.add_field(name="Compatibility", value=e["compatibility_state"], inline=True)
            perms = ", ".join(e.get("permissions") or []) or "None"
            embed.add_field(name="Permissions", value=perms[:1000], inline=False)
            await interaction.followup.send(embed=embed, ephemeral=True)
        except BackendError as exc:
            await interaction.followup.send(f"Error: {exc.detail}", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ExtensionCog(bot))
