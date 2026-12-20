"""Compatibility wrapper for the HPE configurator route."""

from typing import Optional

from agents.llm_client import LLMClient
from storefront import render_store


def showroom(llm_client: Optional[LLMClient] = None) -> None:
    render_store(llm_client, initial_section="پیکربندی")
