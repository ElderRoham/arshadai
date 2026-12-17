"""Tests for agents (rule-based path; no live LLM required)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.llm_client import LLMClient, LLMConfig, ConnectionStatus
from agents.orchestrator import AgentOrchestrator, AGENT_CATALOG
from database.seed_data import seed_database
from services.data_service import DataService


@pytest.fixture
def service(tmp_path: Path) -> DataService:
    excel = tmp_path / "agents_data.xlsx"
    backup = tmp_path / "backups"
    backup.mkdir()
    svc = DataService(excel_path=excel)
    svc.manager.backup_dir = backup
    seed_database(svc.manager)
    return svc


@pytest.fixture
def orchestrator(service: DataService) -> AgentOrchestrator:
    # Point to an unreachable endpoint so LLM path fails gracefully
    llm = LLMClient(
        config=LLMConfig(
            base_url="http://127.0.0.1:9",
            api_key="test",
            model="test-model",
            timeout=1.0,
        )
    )
    return AgentOrchestrator(service, llm=llm)


def test_agent_catalog_has_three_agents():
    assert len(AGENT_CATALOG) == 3
    ids = {a["id"] for a in AGENT_CATALOG}
    assert ids == {"purchase_manager", "sales_manager", "warehouse_manager"}


def test_list_agents(orchestrator: AgentOrchestrator):
    agents = orchestrator.list_agents()
    assert len(agents) == 3
    assert all(a["ready"] for a in agents)


def test_purchase_agent_dry_run(orchestrator: AgentOrchestrator):
    result = orchestrator.run_agent("purchase_manager", apply=False)
    assert result.success
    assert result.agent_name == "purchase_manager"
    assert isinstance(result.recommendations, list)


def test_sales_agent_dry_run(orchestrator: AgentOrchestrator):
    result = orchestrator.run_agent("sales_manager", apply=False)
    assert result.success
    assert result.agent_name == "sales_manager"


def test_warehouse_agent_dry_run(orchestrator: AgentOrchestrator):
    result = orchestrator.run_agent("warehouse_manager", apply=False, movement="check")
    assert result.success
    assert "warehouse" in result.action or result.action.startswith("warehouse")


def test_pipeline_sequential(orchestrator: AgentOrchestrator):
    result = orchestrator.run_pipeline(apply=False)
    assert "steps" in result
    assert "warehouse" in result["steps"]
    assert "purchase" in result["steps"]
    assert "sales" in result["steps"]


def test_llm_status_payload(orchestrator: AgentOrchestrator):
    status = orchestrator.llm.status_payload()
    assert status["status"] in {s.value for s in ConnectionStatus}
    assert "model" in status


def test_agent_logs_written(orchestrator: AgentOrchestrator, service: DataService):
    before = service.get_agent_logs()
    before_n = len(before.data or []) if before.success else 0
    orchestrator.run_agent("warehouse_manager", apply=False)
    after = service.get_agent_logs()
    assert after.success
    assert len(after.data or []) >= before_n + 1


def test_chat_with_agent_fallback(orchestrator: AgentOrchestrator):
    reply = orchestrator.chat_with_agent(
        "purchase_manager",
        "کدام کالاها کمبود دارند؟",
        history=[],
    )
    assert reply.success
    assert reply.reply
    assert reply.agent_name == "purchase_manager"
    # Unreachable LLM → rule-based fallback
    assert reply.used_llm is False


def test_chat_empty_message(orchestrator: AgentOrchestrator):
    reply = orchestrator.chat_with_agent("sales_manager", "   ")
    assert not reply.success
