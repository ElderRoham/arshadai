"""Shared OpenAI-compatible LLM client for 9Router (and similar gateways)."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional

import httpx

from database.excel_manager import OperationResult

logger = logging.getLogger(__name__)


class ConnectionStatus(str, Enum):
    UNKNOWN = "unknown"
    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    ERROR = "error"


@dataclass
class LLMConfig:
    """Runtime LLM connection settings (may override .env via UI)."""

    base_url: str = "http://localhost:8080/v1"
    api_key: str = "your_api_key"
    model: str = "your_local_model"
    timeout: float = 60.0
    temperature: float = 0.2
    max_tokens: int = 2048

    def normalized_base_url(self) -> str:
        url = (self.base_url or "").rstrip("/")
        if url.endswith("/chat/completions"):
            url = url[: -len("/chat/completions")]
        return url

    def chat_url(self) -> str:
        return f"{self.normalized_base_url()}/chat/completions"

    def models_url(self) -> str:
        return f"{self.normalized_base_url()}/models"


@dataclass
class LLMClient:
    """Single shared client used by all three business agents."""

    config: LLMConfig = field(default_factory=LLMConfig)
    last_status: ConnectionStatus = ConnectionStatus.UNKNOWN
    last_error: str = ""
    last_latency_ms: float = 0.0

    def update_config(
        self,
        *,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> None:
        if base_url is not None:
            self.config.base_url = base_url.strip()
        if api_key is not None:
            self.config.api_key = api_key.strip()
        if model is not None:
            self.config.model = model.strip()
        if temperature is not None:
            self.config.temperature = float(temperature)
        if max_tokens is not None:
            self.config.max_tokens = int(max_tokens)
        self.last_status = ConnectionStatus.UNKNOWN
        self.last_error = ""

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }

    def test_connection(self) -> OperationResult:
        """
        Probe the gateway.

        Tries GET /models first; if unavailable, sends a tiny chat completion.
        """
        start = time.perf_counter()
        try:
            with httpx.Client(timeout=self.config.timeout) as client:
                models_resp = client.get(self.config.models_url(), headers=self._headers())
                if models_resp.status_code < 500:
                    # Even 401/404 from /models means the host is reachable
                    if models_resp.status_code == 200:
                        payload = models_resp.json()
                        model_ids = [
                            m.get("id")
                            for m in (payload.get("data") or [])
                            if isinstance(m, dict) and m.get("id")
                        ]
                        self.last_status = ConnectionStatus.CONNECTED
                        self.last_error = ""
                        self.last_latency_ms = (time.perf_counter() - start) * 1000
                        return OperationResult(
                            True,
                            "اتصال به درگاه مدل برقرار شد.",
                            data={
                                "status": self.last_status.value,
                                "models": model_ids,
                                "latency_ms": round(self.last_latency_ms, 1),
                                "endpoint": self.config.normalized_base_url(),
                                "selected_model": self.config.model,
                            },
                        )

                # Fallback: chat probe
                chat = self.chat(
                    [
                        {"role": "system", "content": "You are a connectivity probe."},
                        {"role": "user", "content": "Reply with OK only."},
                    ],
                    max_tokens=8,
                )
                self.last_latency_ms = (time.perf_counter() - start) * 1000
                if chat.success:
                    self.last_status = ConnectionStatus.CONNECTED
                    self.last_error = ""
                    return OperationResult(
                        True,
                        "اتصال با درخواست chat برقرار شد.",
                        data={
                            "status": self.last_status.value,
                            "models": [],
                            "latency_ms": round(self.last_latency_ms, 1),
                            "endpoint": self.config.normalized_base_url(),
                            "selected_model": self.config.model,
                            "probe_reply": chat.data,
                        },
                    )
                self.last_status = ConnectionStatus.ERROR
                self.last_error = chat.message
                return OperationResult(
                    False,
                    f"اتصال ناموفق: {chat.message}",
                    errors=chat.errors,
                    data={"status": self.last_status.value},
                )
        except httpx.ConnectError as exc:
            self.last_status = ConnectionStatus.DISCONNECTED
            self.last_error = str(exc)
            return OperationResult(
                False,
                f"درگاه در دسترس نیست ({self.config.normalized_base_url()}). "
                "آیا 9Router روشن است؟",
                errors=[str(exc)],
                data={"status": self.last_status.value},
            )
        except Exception as exc:
            logger.exception("test_connection failed")
            self.last_status = ConnectionStatus.ERROR
            self.last_error = str(exc)
            return OperationResult(False, str(exc), errors=[str(exc)], data={"status": "error"})

    def list_models(self) -> OperationResult:
        try:
            with httpx.Client(timeout=self.config.timeout) as client:
                resp = client.get(self.config.models_url(), headers=self._headers())
                if resp.status_code != 200:
                    return OperationResult(
                        False,
                        f"دریافت فهرست مدل‌ها ناموفق ({resp.status_code}): {resp.text[:200]}",
                    )
                payload = resp.json()
                model_ids = [
                    m.get("id")
                    for m in (payload.get("data") or [])
                    if isinstance(m, dict) and m.get("id")
                ]
                return OperationResult(True, "ok", data=model_ids)
        except Exception as exc:
            return OperationResult(False, str(exc), errors=[str(exc)])

    def chat(
        self,
        messages: List[Dict[str, str]],
        *,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> OperationResult:
        """Send a chat completion request to the OpenAI-compatible endpoint."""
        body = {
            "model": self.config.model,
            "messages": messages,
            "temperature": self.config.temperature if temperature is None else temperature,
            "max_tokens": self.config.max_tokens if max_tokens is None else max_tokens,
            "stream": False,
        }
        start = time.perf_counter()
        try:
            with httpx.Client(timeout=self.config.timeout) as client:
                resp = client.post(self.config.chat_url(), headers=self._headers(), json=body)
                latency = (time.perf_counter() - start) * 1000
                self.last_latency_ms = latency
                if resp.status_code >= 400:
                    self.last_status = ConnectionStatus.ERROR
                    self.last_error = resp.text[:500]
                    if resp.status_code == 401:
                        msg = (
                            "کلید API نامعتبر است. در تب «اتصال به مدل» مقدار "
                            "LLM_API_KEY واقعی 9Router را وارد کنید "
                            "(نه your_api_key)."
                        )
                    else:
                        msg = f"خطای مدل ({resp.status_code}): {resp.text[:300]}"
                    return OperationResult(
                        False,
                        msg,
                        errors=[resp.text[:500]],
                    )
                content, data = self._extract_chat_content(resp)
                if not content and not data:
                    return OperationResult(
                        False,
                        "پاسخ مدل قابل‌خواندن نبود.",
                        errors=[resp.text[:500]],
                    )
                self.last_status = ConnectionStatus.CONNECTED
                self.last_error = ""
                return OperationResult(
                    True,
                    "ok",
                    data={
                        "content": content,
                        "raw": data,
                        "latency_ms": round(latency, 1),
                        "model": self.config.model,
                    },
                )
        except httpx.ConnectError as exc:
            self.last_status = ConnectionStatus.DISCONNECTED
            self.last_error = str(exc)
            return OperationResult(False, f"عدم اتصال به مدل: {exc}", errors=[str(exc)])
        except Exception as exc:
            logger.exception("chat failed")
            self.last_status = ConnectionStatus.ERROR
            self.last_error = str(exc)
            return OperationResult(False, str(exc), errors=[str(exc)])

    @staticmethod
    def _extract_chat_content(resp: httpx.Response) -> tuple[str, Any]:
        """Parse normal JSON completion or SSE stream payloads from 9Router."""
        import json

        text = resp.text or ""
        # Prefer JSON object
        try:
            data = resp.json()
            if isinstance(data, dict):
                choices = data.get("choices") or []
                if choices:
                    msg = choices[0].get("message") or {}
                    content = msg.get("content")
                    if content is None:
                        content = choices[0].get("delta", {}).get("content", "")
                    return str(content or ""), data
        except Exception:
            data = None

        # SSE: lines like `data: {...}`
        if "data:" in text:
            parts: List[str] = []
            last_obj: Any = None
            for line in text.splitlines():
                line = line.strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    obj = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                last_obj = obj
                choices = obj.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                if delta.get("content"):
                    parts.append(str(delta["content"]))
                message = choices[0].get("message") or {}
                if message.get("content"):
                    parts.append(str(message["content"]))
            return "".join(parts), last_obj

        return "", data

    def ask_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.1,
    ) -> OperationResult:
        """Ask the model and try to parse JSON from the reply."""
        import json
        import re

        result = self.chat(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=temperature,
        )
        if not result.success:
            return result

        content = (result.data or {}).get("content", "") or ""
        parsed: Any = None
        # Direct JSON
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError:
            match = re.search(r"\{[\s\S]*\}|\[[\s\S]*\]", content)
            if match:
                try:
                    parsed = json.loads(match.group(0))
                except json.JSONDecodeError:
                    parsed = None

        return OperationResult(
            True,
            "ok",
            data={
                "content": content,
                "json": parsed,
                "latency_ms": (result.data or {}).get("latency_ms"),
                "model": (result.data or {}).get("model"),
                "used_llm": True,
            },
        )

    def status_payload(self) -> Dict[str, Any]:
        return {
            "status": self.last_status.value,
            "error": self.last_error,
            "latency_ms": self.last_latency_ms,
            "base_url": self.config.normalized_base_url(),
            "model": self.config.model,
            "has_api_key": bool(self.config.api_key and self.config.api_key != "your_api_key"),
        }
