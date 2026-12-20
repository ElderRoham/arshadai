"""
Agent catalog + LangGraph-style orchestration.

All agents share one LLMClient. Data access goes only through DataService.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional, TypedDict

from agents.base import AgentResult, BaseAgent, ChatReply
from agents.llm_client import LLMClient, LLMConfig, ConnectionStatus
from agents.purchase_agent import PurchaseAgent
from agents.sales_agent import SalesAgent
from agents.validator_agent import ValidatorAgent
from agents.warehouse_agent import WarehouseAgent
from config import get_settings
from services.data_service import DataService

logger = logging.getLogger(__name__)

try:
    from langgraph.graph import END, StateGraph

    HAS_LANGGRAPH = True
except Exception:  # pragma: no cover - optional dependency / version issues
    HAS_LANGGRAPH = False
    END = None  # type: ignore
    StateGraph = None  # type: ignore


AGENT_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "purchase_manager",
        "class": "PurchaseAgent",
        "display_name": "عامل مدیر خرید",
        "description": PurchaseAgent.description,
        "capabilities": PurchaseAgent.capabilities,
        "color": "#2b6cb0",
    },
    {
        "id": "sales_manager",
        "class": "SalesAgent",
        "display_name": "عامل مدیر فروش",
        "description": SalesAgent.description,
        "capabilities": SalesAgent.capabilities,
        "color": "#2f855a",
    },
    {
        "id": "warehouse_manager",
        "class": "WarehouseAgent",
        "display_name": "عامل مدیر انبار",
        "description": WarehouseAgent.description,
        "capabilities": WarehouseAgent.capabilities,
        "color": "#c05621",
    },
    {
        "id": "validator_agent",
        "class": "ValidatorAgent",
        "display_name": ValidatorAgent.display_name,
        "description": ValidatorAgent.description,
        "capabilities": ValidatorAgent.capabilities,
        "color": "#805ad5",
    },
]


class GraphState(TypedDict, total=False):
    apply: bool
    user_goal: str
    warehouse: Dict[str, Any]
    purchase: Dict[str, Any]
    sales: Dict[str, Any]
    errors: List[str]


class AgentOrchestrator:
    """Manage shared LLM + business agents + quality gates."""

    def __init__(
        self,
        data_service: DataService,
        llm: Optional[LLMClient] = None,
    ):
        settings = get_settings()
        self.data = data_service
        self.llm = llm or LLMClient(
            config=LLMConfig(
                base_url=settings.llm_base_url,
                api_key=settings.llm_api_key,
                model=settings.llm_model,
            )
        )
        validator = ValidatorAgent(data_service, self.llm)
        self.agents: Dict[str, BaseAgent] = {
            "purchase_manager": PurchaseAgent(data_service, self.llm, validator),
            "sales_manager": SalesAgent(data_service, self.llm, validator),
            "warehouse_manager": WarehouseAgent(data_service, self.llm),
            "validator_agent": validator,
        }
        self._graph = self._build_graph() if HAS_LANGGRAPH else None
        # Probe once so UI does not stay on "unknown"
        try:
            self.llm.test_connection()
        except Exception as exc:  # pragma: no cover
            logger.debug("Initial LLM probe skipped: %s", exc)

    # ------------------------------------------------------------------
    # Catalog / connection
    # ------------------------------------------------------------------

    def list_agents(self) -> List[Dict[str, Any]]:
        status = self.llm.status_payload()
        out = []
        for item in AGENT_CATALOG:
            agent = self.agents[item["id"]]
            out.append(
                {
                    **item,
                    "ready": True,
                    "llm_status": status["status"],
                    "llm_model": status["model"],
                    "instance_name": agent.name,
                }
            )
        return out

    def get_agent(self, agent_id: str) -> Optional[BaseAgent]:
        return self.agents.get(agent_id)

    def connect_llm(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        temperature: float = 0.2,
    ) -> Dict[str, Any]:
        self.llm.update_config(
            base_url=base_url,
            api_key=api_key,
            model=model,
            temperature=temperature,
        )
        probe = self.llm.test_connection()
        return {
            "success": probe.success,
            "message": probe.message,
            "data": probe.data,
            "status": self.llm.status_payload(),
        }

    def test_llm(self) -> Dict[str, Any]:
        probe = self.llm.test_connection()
        return {
            "success": probe.success,
            "message": probe.message,
            "data": probe.data,
            "status": self.llm.status_payload(),
        }

    def list_models(self) -> Dict[str, Any]:
        result = self.llm.list_models()
        return {
            "success": result.success,
            "message": result.message,
            "models": result.data or [],
        }

    # ------------------------------------------------------------------
    # Run single / pipeline
    # ------------------------------------------------------------------

    def run_agent(
        self,
        agent_id: str,
        *,
        apply: bool = False,
        user_goal: str = "",
        **kwargs: Any,
    ) -> AgentResult:
        agent = self.agents.get(agent_id)
        if not agent:
            return AgentResult(
                False,
                agent_id,
                "unknown",
                f"عامل ناشناخته: {agent_id}",
                errors=["unknown agent"],
            )
        if agent_id == "warehouse_manager":
            return agent.run(apply=apply, user_goal=user_goal, **kwargs)  # type: ignore[arg-type]
        return agent.run(apply=apply, user_goal=user_goal)

    def chat_with_agent(
        self,
        agent_id: str,
        user_message: str,
        history: Optional[List[Dict[str, str]]] = None,
    ) -> ChatReply:
        """Send a chat message to one agent and get a textual reply."""
        agent = self.agents.get(agent_id)
        if not agent:
            return ChatReply(
                False,
                agent_id,
                f"عامل ناشناخته: {agent_id}",
                errors=["unknown agent"],
            )
        return agent.chat(user_message, history=history or [])

    def run_pipeline(
        self,
        *,
        apply: bool = False,
        user_goal: str = "",
    ) -> Dict[str, Any]:
        """
        Multi-agent flow:
          Warehouse health → Purchase replenishment → Sales opportunities
        """
        start = time.perf_counter()
        if self._graph is not None:
            try:
                final_state = self._graph.invoke(
                    {"apply": apply, "user_goal": user_goal, "errors": []}
                )
                return {
                    "success": True,
                    "engine": "langgraph",
                    "execution_time": round(time.perf_counter() - start, 4),
                    "llm_status": self.llm.status_payload(),
                    "steps": {
                        "warehouse": final_state.get("warehouse"),
                        "purchase": final_state.get("purchase"),
                        "sales": final_state.get("sales"),
                    },
                    "errors": final_state.get("errors") or [],
                }
            except Exception as exc:
                logger.exception("LangGraph pipeline failed; falling back")
                fallback = self._run_sequential(apply=apply, user_goal=user_goal)
                fallback["message"] = f"LangGraph failed ({exc}); used sequential fallback."
                return fallback

        return self._run_sequential(apply=apply, user_goal=user_goal)

    def _run_sequential(self, *, apply: bool, user_goal: str) -> Dict[str, Any]:
        start = time.perf_counter()
        errors: List[str] = []
        warehouse = self.run_agent(
            "warehouse_manager", apply=False, user_goal=user_goal or "بررسی سلامت انبار"
        )
        if not warehouse.success:
            errors.append(warehouse.message)

        purchase = self.run_agent(
            "purchase_manager",
            apply=apply,
            user_goal=user_goal or "تأمین کمبود موجودی بر اساس گزارش انبار",
        )
        if not purchase.success:
            errors.append(purchase.message)

        sales = self.run_agent(
            "sales_manager",
            apply=apply,
            user_goal=user_goal or "پیشنهاد فروش با درنظر گرفتن موجودی",
        )
        if not sales.success:
            errors.append(sales.message)

        return {
            "success": len(errors) == 0,
            "engine": "sequential",
            "execution_time": round(time.perf_counter() - start, 4),
            "llm_status": self.llm.status_payload(),
            "steps": {
                "warehouse": warehouse.to_dict(),
                "purchase": purchase.to_dict(),
                "sales": sales.to_dict(),
            },
            "errors": errors,
        }

    # ------------------------------------------------------------------
    # LangGraph wiring
    # ------------------------------------------------------------------

    def _build_graph(self):
        assert StateGraph is not None

        orchestrator = self

        def warehouse_node(state: GraphState) -> GraphState:
            result = orchestrator.run_agent(
                "warehouse_manager",
                apply=False,
                user_goal=state.get("user_goal") or "بررسی سلامت انبار",
            )
            errors = list(state.get("errors") or [])
            if not result.success:
                errors.append(result.message)
            return {
                **state,
                "warehouse": result.to_dict(),
                "errors": errors,
            }

        def purchase_node(state: GraphState) -> GraphState:
            result = orchestrator.run_agent(
                "purchase_manager",
                apply=bool(state.get("apply")),
                user_goal=state.get("user_goal") or "تأمین کمبود موجودی",
            )
            errors = list(state.get("errors") or [])
            if not result.success:
                errors.append(result.message)
            return {**state, "purchase": result.to_dict(), "errors": errors}

        def sales_node(state: GraphState) -> GraphState:
            result = orchestrator.run_agent(
                "sales_manager",
                apply=bool(state.get("apply")),
                user_goal=state.get("user_goal") or "پیشنهاد فرصت فروش",
            )
            errors = list(state.get("errors") or [])
            if not result.success:
                errors.append(result.message)
            return {**state, "sales": result.to_dict(), "errors": errors}

        graph = StateGraph(GraphState)
        graph.add_node("warehouse", warehouse_node)
        graph.add_node("purchase", purchase_node)
        graph.add_node("sales", sales_node)
        graph.set_entry_point("warehouse")
        graph.add_edge("warehouse", "purchase")
        graph.add_edge("purchase", "sales")
        graph.add_edge("sales", END)
        return graph.compile()


def create_orchestrator(data_service: DataService) -> AgentOrchestrator:
    return AgentOrchestrator(data_service)
