"""Minimal GigaChat API client: OAuth token, model list, streaming chat completions."""

from __future__ import annotations

import json
import time
import uuid

import requests

from . import ssl_utils

OAUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
API_BASE = "https://api.giga.chat/v1"

CONNECT_TIMEOUT = 20
READ_TIMEOUT = 180


class GigaChatError(Exception):
    """Raised for any API or transport failure with a human readable message."""


class Client:
    def __init__(self, auth_key: str, scope: str = "GIGACHAT_API_PERS", model: str = "GigaChat"):
        self.auth_key = (auth_key or "").strip()
        self.scope = scope or "GIGACHAT_API_PERS"
        self.model = model or "GigaChat"
        self._token: str = ""
        self._token_expires: float = 0.0
        self._session = requests.Session()
        bundle = ssl_utils.ensure_ca_bundle()
        if bundle:
            self._session.verify = bundle

    # ------------------------------------------------------------------ token

    def _fetch_token(self) -> str:
        if not self.auth_key:
            raise GigaChatError("Не задан ключ авторизации. Откройте Настройки и вставьте Authorization Key.")

        headers = {
            "Authorization": f"Basic {self.auth_key}",
            "RqUID": str(uuid.uuid4()),
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        }
        try:
            resp = self._session.post(
                OAUTH_URL,
                headers=headers,
                data={"scope": self.scope},
                timeout=(CONNECT_TIMEOUT, 60),
            )
        except requests.exceptions.SSLError as exc:
            raise GigaChatError(f"Ошибка TLS при получении токена: {exc}") from exc
        except requests.exceptions.RequestException as exc:
            raise GigaChatError(f"Нет связи с сервером авторизации: {exc}") from exc

        if resp.status_code == 401:
            raise GigaChatError("Ключ авторизации отклонён (401). Проверьте Authorization Key и область доступа.")
        if resp.status_code >= 400:
            raise GigaChatError(f"Ошибка авторизации {resp.status_code}: {_short(resp)}")

        try:
            data = resp.json()
            token = data["access_token"]
        except Exception as exc:
            raise GigaChatError(f"Неожиданный ответ авторизации: {_short(resp)}") from exc

        # expires_at is a millisecond timestamp
        expires_ms = data.get("expires_at") or 0
        self._token_expires = (expires_ms / 1000.0) if expires_ms else (time.time() + 25 * 60)
        self._token = token
        return token

    def _auth_headers(self, force_refresh: bool = False) -> dict:
        if force_refresh or not self._token or time.time() > self._token_expires - 60:
            self._fetch_token()
        return {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    # ----------------------------------------------------------------- models

    def models(self) -> list[str]:
        try:
            resp = self._session.get(f"{API_BASE}/models", headers=self._auth_headers(), timeout=(CONNECT_TIMEOUT, 60))
            if resp.status_code == 401:
                resp = self._session.get(
                    f"{API_BASE}/models", headers=self._auth_headers(True), timeout=(CONNECT_TIMEOUT, 60)
                )
            if resp.status_code >= 400:
                raise GigaChatError(f"Не удалось получить список моделей ({resp.status_code}): {_short(resp)}")
            data = resp.json()
            items = data.get("data") or data.get("models") or []
            names = [item.get("id") or item.get("name") for item in items if isinstance(item, dict)]
            return [n for n in names if n]
        except requests.exceptions.RequestException as exc:
            raise GigaChatError(f"Нет связи с API: {exc}") from exc

    # ------------------------------------------------------------------- chat

    def chat_stream(self, messages: list[dict], temperature: float = 0.0):
        """Yield text deltas as they arrive."""
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "temperature": temperature,
        }
        resp = self._post_chat(payload)

        try:
            for raw in resp.iter_lines(decode_unicode=False):
                if not raw:
                    continue
                line = raw.decode("utf-8", errors="replace").strip()
                if not line.startswith("data:"):
                    continue
                chunk = line[5:].strip()
                if chunk in ("[DONE]", ""):
                    break
                try:
                    obj = json.loads(chunk)
                except json.JSONDecodeError:
                    continue
                for choice in obj.get("choices") or []:
                    delta = choice.get("delta") or {}
                    text = delta.get("content")
                    if text:
                        yield text
        finally:
            resp.close()

    def _post_chat(self, payload: dict) -> requests.Response:
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                resp = self._session.post(
                    f"{API_BASE}/chat/completions",
                    headers=self._auth_headers(force_refresh=attempt > 0),
                    json=payload,
                    stream=True,
                    timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
                )
            except requests.exceptions.SSLError as exc:
                raise GigaChatError(f"Ошибка TLS: {exc}") from exc
            except requests.exceptions.RequestException as exc:
                last_error = exc
                continue

            if resp.status_code == 401 and attempt == 0:
                resp.close()
                continue
            if resp.status_code >= 400:
                detail = _short(resp)
                resp.close()
                raise GigaChatError(_explain_status(resp.status_code, detail))
            return resp

        raise GigaChatError(f"Не удалось отправить запрос: {last_error}")

    def chat(self, messages: list[dict], temperature: float = 0.0) -> str:
        return "".join(self.chat_stream(messages, temperature)).strip()

    # ------------------------------------------------------------------ check

    def check(self) -> tuple[bool, str, list[str]]:
        try:
            names = self.models()
        except GigaChatError as exc:
            return False, str(exc), []
        if names:
            return True, "Подключение работает. Доступные модели: " + ", ".join(names), names
        return True, "Подключение работает.", []


def _short(resp: requests.Response, limit: int = 300) -> str:
    try:
        return resp.text[:limit].replace("\n", " ").strip()
    except Exception:
        return ""


def _explain_status(status: int, detail: str) -> str:
    mapping = {
        400: "Некорректный запрос",
        401: "Токен недействителен",
        402: "Закончились токены на балансе",
        403: "Нет доступа к модели или области API",
        413: "Текст слишком длинный для модели",
        422: "Текст превышает размер контекста модели",
        429: "Слишком много запросов, попробуйте позже",
        500: "Ошибка на стороне GigaChat",
        503: "Сервис недоступен",
    }
    return f"{mapping.get(status, 'Ошибка API')} ({status}): {detail}"
