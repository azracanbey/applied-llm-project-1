"""Shared assistant API. The handwritten tool loop lives in src/application/assistant.py."""
from src.application.assistant import Assistant, SYSTEM_PROMPT, open_assistant

__all__ = ["Assistant", "SYSTEM_PROMPT", "open_assistant"]
