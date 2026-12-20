"""Base types and helpers for business agents."""

from __future__ import annotations

import json
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from agents.llm_client import LLMClient
from database.excel_manager import OperationResult
from services.data_service import DataService

logger = logging.getLogger(__name__)


@dataclass
class AgentResult:
    """Structured outcome of one agent run."""

    success: bool
    agent_name: str
    action: str
    message: str
    analysis: str = ""
    recommendations: List[Dict[str, Any]] = field(default_factory=list)
    actions_taken: List[Dict[str, Any]] = field(default_factory=list)
    used_llm: bool = False
    execution_time: float = 0.0
    raw_llm: Optional[Dict[str, Any]] = None
    errors: List[str] = field(default_factory=list)
    validation: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": self.success,
            "agent_name": self.agent_name,
            "action": self.action,
            "message": self.message,
            "analysis": self.analysis,
            "recommendations": self.recommendations,
            "actions_taken": self.actions_taken,
            "used_llm": self.used_llm,
            "execution_time": self.execution_time,
            "raw_llm": self.raw_llm,
            "errors": self.errors,
            "validation": self.validation,
        }


@dataclass
class ChatReply:
    """Conversational reply from an agent."""

    success: bool
    agent_name: str
    reply: str
    used_llm: bool = False
    execution_time: float = 0.0
    context_summary: str = ""
    errors: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": self.success,
            "agent_name": self.agent_name,
            "reply": self.reply,
            "used_llm": self.used_llm,
            "execution_time": self.execution_time,
            "context_summary": self.context_summary,
            "errors": self.errors,
        }


class BaseAgent(ABC):
    """Common interface for Purchase / Sales / Warehouse agents."""

    name: str = "base"
    display_name: str = "Base Agent"
    description: str = ""
    capabilities: List[str] = []
    system_persona: str = "You are a helpful Persian business assistant."

    def __init__(self, data_service: DataService, llm: LLMClient):
        self.data = data_service
        self.llm = llm

    @abstractmethod
    def run(self, *, apply: bool = False, user_goal: str = "") -> AgentResult:
        """Execute the agent. If apply=False, only analyze/recommend."""

    def build_chat_context(self) -> Dict[str, Any]:
        """Domain snapshot injected into chat prompts. Override per agent."""
        summary = self.data.get_business_summary()
        return {
            "business_summary": summary.data if summary.success else {},
        }

    def fallback_chat_reply(self, user_message: str, context: Dict[str, Any]) -> str:
        """Rule-based answer when LLM is offline."""
        summary = context.get("business_summary") or {}
        return (
            f"من {self.display_name} هستم (حالت بدون مدل).\n"
            f"پیام شما: {user_message}\n\n"
            f"خلاصه کسب‌وکار:\n"
            f"- محصولات: {summary.get('total_products', '—')}\n"
            f"- مشتریان: {summary.get('total_customers', '—')}\n"
            f"- تأمین‌کنندگان: {summary.get('total_suppliers', '—')}\n"
            f"- کم‌موجودی: {summary.get('low_stock_count', '—')}\n"
            f"- خرید pending: {summary.get('pending_purchase_requests', '—')}\n"
            f"- فروش pending: {summary.get('pending_sales_orders', '—')}\n\n"
            "برای پاسخ تحلیلی‌تر، مدل را از تب «اتصال به مدل» وصل کنید."
        )

    def chat(
        self,
        user_message: str,
        history: Optional[List[Dict[str, str]]] = None,
    ) -> ChatReply:
        """
        Conversational turn with this agent.

        history: prior messages as {"role": "user"|"assistant", "content": "..."}.
        """
        start = time.perf_counter()
        message = (user_message or "").strip()
        if not message:
            return ChatReply(
                False,
                self.name,
                "پیام خالی است.",
                errors=["empty message"],
            )

        context = self.build_chat_context()
        context_text = self._compact_json(context, limit=8000)
        history = history or []

        system_prompt = (
            f"{self.system_persona}\n"
            f"نام عامل: {self.display_name} ({self.name})\n"
            f"شرح: {self.description}\n"
            "با کاربر به فارسی، واضح و مختصر صحبت کن.\n"
            "فقط بر اساس داده‌های کسب‌وکار که در context آمده پاسخ بده؛ "
            "اگر داده کافی نیست، صادقانه بگو.\n"
            "اعداد را دقیق بنویس. پیشنهاد عملی بده.\n"
            f"\n### Context (JSON)\n{context_text}"
        )

        messages: List[Dict[str, str]] = [{"role": "system", "content": system_prompt}]
        # Keep last few turns to control token use
        for turn in history[-12:]:
            role = turn.get("role")
            content = turn.get("content")
            if role in {"user", "assistant"} and content:
                messages.append({"role": role, "content": str(content)})
        messages.append({"role": "user", "content": message})

        used_llm = False
        reply_text = ""
        errors: List[str] = []

        llm_result = self.llm.chat(messages, temperature=0.35)
        if llm_result.success:
            used_llm = True
            reply_text = str((llm_result.data or {}).get("content") or "").strip()
            if not reply_text:
                used_llm = False
                reply_text = self.fallback_chat_reply(message, context)
                errors.append("empty llm content")
        else:
            reply_text = self.fallback_chat_reply(message, context)
            errors.append(llm_result.message)

        elapsed = round(time.perf_counter() - start, 4)
        result = ChatReply(
            True,
            self.name,
            reply_text,
            used_llm=used_llm,
            execution_time=elapsed,
            context_summary=f"keys={list(context.keys())}",
            errors=errors,
        )
        self.data.log_agent_activity(
            agent_name=self.name,
            action="chat",
            input_data={"message": message, "history_len": len(history)},
            output_data=result.to_dict(),
            status="success",
            execution_time=elapsed,
        )
        return result

    def _log(
        self,
        action: str,
        input_data: Any,
        output: AgentResult,
    ) -> None:
        self.data.log_agent_activity(
            agent_name=self.name,
            action=action,
            input_data=input_data,
            output_data=output.to_dict(),
            status="success" if output.success else "error",
            execution_time=output.execution_time,
        )

    def _llm_or_none(
        self,
        system_prompt: str,
        user_prompt: str,
    ) -> OperationResult:
        """Call LLM; caller should fall back if unsuccessful."""
        return self.llm.ask_json(system_prompt, user_prompt)

    @staticmethod
    def _compact_json(data: Any, limit: int = 6000) -> str:
        text = json.dumps(data, ensure_ascii=False, default=str)
        if len(text) > limit:
            return text[:limit] + "…(truncated)"
        return text
