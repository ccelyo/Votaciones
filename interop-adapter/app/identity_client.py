"""Cliente REST/JSON de Identity (lado "nosotros" del Adapter).

El Adapter no tiene privilegios propios: reenvía el token del administrador que pidió
la importación (token relay). Identity aplica sus permisos (users:write, census:write)
como si el administrador llamara directamente.
"""

from dataclasses import dataclass

import httpx


@dataclass
class IdentityError(Exception):
    status: int
    code: str
    message: str


class IdentityClient:
    def __init__(self, client: httpx.AsyncClient, base_url: str, token: str):
        self._client = client
        self._base = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

    async def _call(self, method: str, path: str, json: dict | None = None) -> httpx.Response:
        try:
            return await self._client.request(method, f"{self._base}{path}", json=json, headers=self._headers)
        except httpx.HTTPError as error:
            raise IdentityError(503, "identity_unavailable", f"Identity no disponible: {type(error).__name__}") from error

    @staticmethod
    def _error(response: httpx.Response) -> IdentityError:
        try:
            body = response.json().get("error", {})
            code, message = body.get("code", "identity_error"), body.get("message", "")
        except (ValueError, AttributeError):
            code, message = "identity_error", ""
        return IdentityError(response.status_code, str(code), str(message))

    async def active_users(self) -> dict[str, int]:
        """username -> id de los usuarios activos."""
        response = await self._call("GET", "/users")
        if response.status_code != 200:
            raise self._error(response)
        return {user["username"]: int(user["id"]) for user in response.json()}

    async def create_voter_account(self, username: str, password: str) -> int | None:
        """Crea la cuenta; None si ya existía (409)."""
        response = await self._call("POST", "/users", {"username": username, "password": password, "role": "voter"})
        if response.status_code == 201:
            return int(response.json()["id"])
        if response.status_code == 409:
            return None
        raise self._error(response)

    async def voter_roll(self, election_id: str) -> dict[int, bool]:
        """user_id -> is_eligible del padrón de la elección (404 si no existe)."""
        response = await self._call("GET", f"/elections/{election_id}/voters")
        if response.status_code != 200:
            raise self._error(response)
        return {int(entry["user_id"]): bool(entry["is_eligible"]) for entry in response.json()}

    async def enroll(self, election_id: str, user_id: int, is_eligible: bool) -> None:
        response = await self._call(
            "POST", f"/elections/{election_id}/voters", {"user_id": user_id, "is_eligible": is_eligible}
        )
        if response.status_code != 201:
            raise self._error(response)

    async def set_eligibility(self, election_id: str, user_id: int, is_eligible: bool) -> None:
        response = await self._call(
            "PATCH", f"/elections/{election_id}/voters/{user_id}", {"is_eligible": is_eligible}
        )
        if response.status_code != 200:
            raise self._error(response)
