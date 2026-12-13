# Minecraft OG Username Finder — Pro starter

Two independent Discord Components V2 panels:
- `/username setup gen` — posts the generator panel in a selected channel.
- `/username setup names` — posts the discovery panel in a selected channel.
- `/username check name:<username>` — checks a public Minecraft profile.

## OG meaning
The seed list focuses on meaningful short words, dictionary words, and clean name styles. It does not generate meaningless random character strings and does not claim that every short name is historically OG or rare. True OG status is a community/history classification, not something a profile API can certify.

## Checking speed and limits
This project uses asynchronous HTTP, connection pooling, and a bounded concurrency setting. It is deliberately conservative by default (`REQUEST_CONCURRENCY=4`, `MAX_CHECKS_PER_CYCLE=40`). It does **not** send 1,000 requests per second to Mojang. That volume is not a safe or reliable assumption for a public endpoint and can trigger rate limits or blocks. Increase throughput only within the API provider's documented limits and with permission. The bot never bypasses rate limits.

## Availability accuracy
A public profile response is marked TAKEN. A missing profile is marked `NOT FOUND · VERIFY`, not AVAILABLE. Public profile lookup is not a guarantee that Mojang will let an account claim the name; confirm through the official Minecraft account flow.

## Discovery list
Edit `data/names.txt`, one candidate per line. This starter does not scrape NameMC or claim to search every website. Add names from sources whose access terms allow collection.

## Local setup
1. Python 3.11+
2. Create a Discord application/bot and invite with `bot` + `applications.commands` scopes.
3. Copy `.env.example` to `.env`, then set `DISCORD_TOKEN`.
4. `pip install -r requirements.txt`
5. `python bot.py`
6. Run `/username setup gen` and `/username setup names` separately. These appear in Discord's `/` command menu after global command sync propagates; this can take a little while.

## Railway
Deploy this folder as a Python service. Set:
- `DISCORD_TOKEN`
- `DATABASE_PATH=/data/og_finder.db` (if a Railway Volume is mounted at `/data`)
- `CHECK_INTERVAL_SECONDS=300`
- `REQUEST_CONCURRENCY=4`
- `MAX_CHECKS_PER_CYCLE=40`

Start command: `python bot.py`. Mount a persistent Railway Volume at `/data` to keep SQLite data across deployments.


## Prefix commands (M! / m!)
Enable **Message Content Intent** in Discord Developer Portal → Bot → Privileged Gateway Intents.
Then use `M!help`, `M!username_setup_gen #channel`, `M!username_setup_names #channel`, and `M!username_check Notch`. Prefix commands do not appear in Discord's slash menu; use the `/username ...` commands for that.
Both `M!` and `m!` prefixes are supported.
