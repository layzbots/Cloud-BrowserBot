import discord
from api_client import BackendError, api_client


def format_uptime(seconds: int) -> str:
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def build_browser_status_embed(data: dict, title: str = "Cloud Browser Status") -> discord.Embed:
    state = data.get("state", "UNKNOWN")
    color = discord.Color.green() if state == "ONLINE" else (
        discord.Color.red() if state == "ERROR" else discord.Color.blurple()
    )
    embed = discord.Embed(title=title, color=color)
    embed.add_field(name="Browser ID", value=f"`{data.get('browser_id', 'N/A')}`", inline=True)
    embed.add_field(name="State", value=f"**{state}**", inline=True)
    embed.add_field(name="Uptime", value=f"`{format_uptime(data.get('uptime_seconds', 0))}`", inline=True)
    embed.add_field(name="Open Tabs", value=str(data.get("open_tabs_count", 0)), inline=True)
    embed.add_field(name="Extensions", value=str(data.get("extensions_count", 0)), inline=True)
    embed.add_field(
        name="Health",
        value=f"Chromium: {'OK' if data.get('chromium_healthy') else 'Down'} | Gateway: {'OK' if data.get('remote_access_healthy') else 'Down'}",
        inline=True,
    )
    if data.get("last_error"):
        embed.add_field(name="Last Error", value=f"```{data['last_error'][:500]}```", inline=False)
    embed.set_footer(text="24/7 Cloud Browser Platform • Persistent Profile Active")
    return embed


class BrowserControlView(discord.ui.View):
    def __init__(self, owner_id: int) -> None:
        super().__init__(timeout=300)
        self.owner_id = owner_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                "Only the browser owner can use these controls.", ephemeral=True
            )
            return False
        return True

    @discord.ui.button(label="Open Browser", style=discord.ButtonStyle.primary, emoji="🌐")
    async def open_browser(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer(ephemeral=True)
        try:
            res = await api_client.request(
                "POST", "/browsers/open", str(interaction.user.id), interaction.user.name
            )
            embed = discord.Embed(
                title="Private Browser Access",
                description=(
                    f"Your authenticated session link for `{res['browser_id']}`:\n"
                    f"**[Open Cloud Browser]({res['access_url']})**\n\n"
                    f"Expires: `{res['expires_at']}`\n"
                    "Do not share this link. You can revoke it anytime in Dashboard Settings."
                ),
                color=discord.Color.green(),
            )
            await interaction.followup.send(embed=embed, ephemeral=True)
        except BackendError as exc:
            await interaction.followup.send(f"Error: {exc.detail}", ephemeral=True)

    @discord.ui.button(label="Restart", style=discord.ButtonStyle.secondary, emoji="🔄")
    async def restart_browser(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer(ephemeral=True)
        try:
            res = await api_client.request(
                "POST", "/browsers/restart", str(interaction.user.id), interaction.user.name, timeout=60.0
            )
            await interaction.followup.send(
                embed=build_browser_status_embed(res, title="Browser Restarted"), ephemeral=True
            )
        except BackendError as exc:
            await interaction.followup.send(f"Restart failed: {exc.detail}", ephemeral=True)

    @discord.ui.button(label="Manage Tabs", style=discord.ButtonStyle.secondary, emoji="📑")
    async def manage_tabs(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer(ephemeral=True)
        try:
            tabs = await api_client.request(
                "GET", "/tabs", str(interaction.user.id), interaction.user.name
            )
            if not tabs:
                await interaction.followup.send("No open tabs found.", ephemeral=True)
                return
            lines = [
                f"{'🟢' if t['active'] else '⚪'} `{t['tab_id']}` — **{t['title'][:40]}**\n   {t['url'][:80]}"
                for t in tabs
            ]
            embed = discord.Embed(
                title=f"Open Tabs ({len(tabs)})",
                description="\n".join(lines[:15]),
                color=discord.Color.blurple(),
            )
            await interaction.followup.send(embed=embed, ephemeral=True)
        except BackendError as exc:
            await interaction.followup.send(f"Error: {exc.detail}", ephemeral=True)

    @discord.ui.button(label="Extensions", style=discord.ButtonStyle.secondary, emoji="🧩")
    async def list_extensions(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer(ephemeral=True)
        try:
            exts = await api_client.request(
                "GET", "/extensions", str(interaction.user.id), interaction.user.name
            )
            if not exts:
                await interaction.followup.send(
                    "No extensions installed. Use `/extension upload` with a `.zip` package.", ephemeral=True
                )
                return
            lines = [
                f"{'✅' if e['enabled'] else '⏸️'} **{e['name']}** `v{e['version']}` (MV{e['manifest_version']}) — ID: `{e['id']}`"
                for e in exts
            ]
            embed = discord.Embed(
                title=f"Installed Extensions ({len(exts)})",
                description="\n".join(lines[:15]),
                color=discord.Color.blurple(),
            )
            await interaction.followup.send(embed=embed, ephemeral=True)
        except BackendError as exc:
            await interaction.followup.send(f"Error: {exc.detail}", ephemeral=True)


class ConfirmActionView(discord.ui.View):
    def __init__(self, owner_id: int, on_confirm):
        super().__init__(timeout=60)
        self.owner_id = owner_id
        self.on_confirm = on_confirm
        self.confirmed = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("Only the requester can confirm.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.danger)
    async def confirm_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.confirmed = True
        for child in self.children:
            child.disabled = True
        await self.on_confirm(interaction)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(content="Action cancelled.", embed=None, view=self)
