"""AI helpers (title/hashtag/description generators).

Works offline using deterministic templates so the feature is always
available; if an LLM API key is configured later, the same interface can
swap in a real model.
"""
from modules.ai.ai_assistant import AIAssistant

__all__ = ["AIAssistant"]
