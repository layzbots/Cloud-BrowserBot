import os
from typing import Any, Optional
import httpx


class BackendError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(f"[{status_code}] {detail}")


class BackendAPIClient:
    def __init__(self) -> None:
        self.base_url = os.getenv("BACKEND_URL", "http://localhost:8000").rstrip("/")
        self.api_key = os.getenv("INTERNAL_API_KEY", "")

    def _headers(self, discord_user_id: str, username: str = "DiscordUser") -> dict[str, str]:
        return {
            "X-Bot-Api-Key": self.api_key,
            "X-Discord-User-Id": str(discord_user_id),
            "X-Discord-Username": username,
        }

    async def request(
        self,
        method: str,
        path: str,
        discord_user_id: str,
        username: str = "DiscordUser",
        json: Optional[dict[str, Any]] = None,
        params: Optional[dict[str, Any]] = None,
        files: Optional[dict[str, Any]] = None,
        timeout: float = 45.0,
    ) -> Any:
        url = f"{self.base_url}{path}"
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.request(
                method,
                url,
                headers=self._headers(discord_user_id, username),
                json=json,
                params=params,
                files=files,
            )
        if resp.status_code >= 400:
            try:
                detail = resp.json().get("detail", resp.text)
            except Exception:
                detail = resp.text
            raise BackendError(resp.status_code, str(detail))
        if resp.status_code == 204 or not resp.text:
            return {}
        return resp.json()


api_client = BackendAPIClient()
