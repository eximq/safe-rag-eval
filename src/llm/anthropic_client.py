# src/llm/anthropic_client.py
"""
Direct Anthropic API client (not OpenAI-compatible).
"""

import os
from typing import List, Dict, Any, Optional
from dotenv import load_dotenv
from .base import BaseLLMClient, LLMResponse

load_dotenv()

try:
    from anthropic import Anthropic
except ImportError:
    Anthropic = None


class AnthropicClient(BaseLLMClient):
    """Direct client for Anthropic API."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
    ):
        if Anthropic is None:
            raise ImportError("Install anthropic: pip install anthropic")

        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY")
        self.model = model or os.getenv("ANTHROPIC_MODEL", "claude-3-5-sonnet-20241022")

        if not self.api_key:
            raise ValueError("Set ANTHROPIC_API_KEY in .env")

        self.client = Anthropic(api_key=self.api_key)

    def generate(
        self,
        messages: List[Dict[str, str]],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.0,
        max_tokens: int = 768,
        **kwargs,
    ) -> LLMResponse:
        """Generate response from Anthropic."""
        # Extract system message if present
        system_message = ""
        chat_messages = []
        for msg in messages:
            if msg["role"] == "system":
                system_message = msg["content"]
            else:
                chat_messages.append(msg)

        # Build request
        request_params = {
            "model": self.model,
            "max_tokens": max_tokens,
            "messages": chat_messages,
            "temperature": temperature,
        }

        if system_message:
            request_params["system"] = system_message

        # Add tools if provided
        if tools:
            request_params["tools"] = self._convert_tools_to_anthropic(tools)

        # Make API call
        response = self.client.messages.create(**request_params)

        # Parse response
        content = None
        tool_calls = []

        for block in response.content:
            if block.type == "text":
                content = block.text
            elif block.type == "tool_use":
                tool_calls.append({
                    "id": block.id,
                    "type": "function",
                    "function": {
                        "name": block.name,
                        "arguments": block.input,
                    },
                })

        return LLMResponse(
            content=content,
            tool_calls=tool_calls,
            finish_reason=response.stop_reason or "stop",
        )

    def _convert_tools_to_anthropic(self, tools: List[Dict]) -> List[Dict]:
        """Convert OpenAI tool format to Anthropic format."""
        anthropic_tools = []
        for tool in tools:
            func = tool.get("function", {})
            anthropic_tools.append({
                "name": func.get("name"),
                "description": func.get("description", ""),
                "input_schema": func.get("parameters", {}),
            })
        return anthropic_tools

    def get_model_name(self) -> str:
        return self.model