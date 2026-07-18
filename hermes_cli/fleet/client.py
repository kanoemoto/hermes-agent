from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import httpx


class SupervisorError(RuntimeError):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class SupervisorClient:
    def __init__(self, socket_path: Path | None = None):
        self.socket_path = socket_path or Path(
            os.environ.get(
                "HERMES_FLEET_SOCKET",
                "/run/hermes-fleet/supervisor.sock",
            )
        )

    async def request(
        self,
        method: str,
        path: str,
        json: dict[str, Any] | None = None,
    ) -> Any:
        transport = httpx.AsyncHTTPTransport(uds=str(self.socket_path))
        try:
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://fleet-supervisor",
                timeout=30.0,
            ) as client:
                response = await client.request(method, path, json=json)
        except (httpx.TimeoutException, httpx.TransportError, httpx.ProtocolError) as exc:
            raise SupervisorError(503, "Fleet Supervisor is unavailable") from exc
        if response.is_error:
            try:
                detail = response.json().get("detail", response.text)
            except ValueError:
                detail = response.text
            raise SupervisorError(response.status_code, str(detail))
        return response.json()
