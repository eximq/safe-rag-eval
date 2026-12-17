"""
OpenAI-compatible LLM client.

Works with any provider that has an OpenAI-compatible API:
- OpenAI (api.openai.com/v1)
- Groq (api.groq.com/openai/v1)
- Mistral AI (api.mistral.ai/v1)
- Together AI (api.together.xyz/v1)
- Ollama (localhost:11434/v1)
- Google Vertex AI (Anthropic Claude)
- And many others
"""

import os
from typing import List, Dict, Any, Optional
from openai import OpenAI
from dotenv import load_dotenv
from .base import BaseLLMClient, LLMResponse

# Load environment variables from .env file
load_dotenv()


class OpenAIClient(BaseLLMClient):
    """
    LLM client that works with any OpenAI-compatible API.

    Configuration is done through environment variables:
    - {PROVIDER}_API_KEY: API key (e.g., GROQ_API_KEY, MISTRAL_API_KEY)
    - {PROVIDER}_BASE_URL: API endpoint (e.g., GROQ_BASE_URL, MISTRAL_BASE_URL)
    - {PROVIDER}_MODEL: Model name (optional, defaults to model parameter)
    
    Supported providers:
    - groq: Groq API (OpenAI-compatible)
    - mistral: Mistral AI API (OpenAI-compatible)
    - openai: OpenAI API
    - vertex: Google Vertex AI (requires GOOGLE_APPLICATION_CREDENTIALS)
    - deepseek: DeepSeek API (OpenAI-compatible)
    - together: Together AI (OpenAI-compatible)
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        provider: str = "groq",
    ):
        """
        Initialize the client.

        Args:
            api_key: API key (defaults to env var {PROVIDER}_API_KEY)
            base_url: API base URL (defaults to env var {PROVIDER}_BASE_URL)
            model: Model name (defaults to env var {PROVIDER}_MODEL)
            provider: Provider name for env var lookup ("groq", "mistral", "openai", "vertex", etc.)
        """
        self.provider = provider.lower()
        provider_upper = provider.upper()

        # Special handling for Vertex AI (OAuth token)
        if self.provider == "vertex":
            self.api_key = api_key or self._get_vertex_oauth_token()
            self.base_url = base_url or os.getenv(f"{provider_upper}_BASE_URL")
        else:
            # Standard OpenAI-compatible providers
            self.api_key = api_key or os.getenv(f"{provider_upper}_API_KEY")
            self.base_url = base_url or os.getenv(f"{provider_upper}_BASE_URL")

        # Model can come from parameter or env var
        self.model = model or os.getenv(f"{provider_upper}_MODEL")

        # Validate required parameters
        if not self.api_key:
            if self.provider == "vertex":
                raise ValueError(
                    f"Failed to get Vertex AI OAuth token. Ensure GOOGLE_APPLICATION_CREDENTIALS is set in .env"
                )
            else:
                raise ValueError(
                    f"API key not found. Set {provider_upper}_API_KEY in .env or pass api_key parameter."
                )

        if not self.base_url:
            raise ValueError(
                f"Base URL not found. Set {provider_upper}_BASE_URL in .env or pass base_url parameter."
            )

        if not self.model:
            raise ValueError(
                f"Model not found. Set {provider_upper}_MODEL in .env or pass model parameter."
            )

        # Initialize OpenAI client with custom base_url
        from openai import OpenAI
        self.client = OpenAI(api_key=self.api_key, base_url=self.base_url)

    def _get_vertex_oauth_token(self) -> str:
        """Get OAuth token for Vertex AI from service account credentials."""
        try:
            import google.auth
            import google.auth.transport.requests
            
            # Load credentials from GOOGLE_APPLICATION_CREDENTIALS
            credentials, project = google.auth.default(
                scopes=["https://www.googleapis.com/auth/cloud-platform"]
            )
            
            # Refresh token if needed
            auth_req = google.auth.transport.requests.Request()
            credentials.refresh(auth_req)
            
            return credentials.token
        except Exception as e:
            raise ValueError(
                f"Failed to get Vertex AI OAuth token. Ensure GOOGLE_APPLICATION_CREDENTIALS is set in .env. Error: {e}"
            )

    def generate(
        self,
        messages: List[Dict[str, str]],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.0,
        max_tokens: int = 1024,
        **kwargs,
    ) -> LLMResponse:
        """
        Generate a response from the LLM.
        """
        # Build request parameters
        request_params = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        # Add tools if provided
        if tools:
            request_params["tools"] = tools
            request_params["tool_choice"] = "auto"

        # Make API call
        response = self.client.chat.completions.create(**request_params)

        # Parse response
        message = response.choices[0].message

        # Extract tool calls if present
        tool_calls = []
        if message.tool_calls:
            for tool_call in message.tool_calls:
                call_data = {
                   "id": tool_call.id,
                   "type": "function",
                   "function": {
                       "name": tool_call.function.name,
                       "arguments": tool_call.function.arguments,
                    },
                }
        
                # Preserve thought_signature from model response (required for Gemini via Vertex)
                if hasattr(tool_call, 'thought_signature') and tool_call.thought_signature:
                    call_data["thought_signature"] = tool_call.thought_signature
        
                tool_calls.append(call_data)
        
                # Add thought_signature for Vertex AI models (Gemini, Claude, etc.)
                if self.provider == "vertex":
                    call_data["thought_signature"] = ""
        
                tool_calls.append(call_data)

        return LLMResponse(
            content=message.content,
            tool_calls=tool_calls,
            finish_reason=response.choices[0].finish_reason or "stop",
        )

    def get_model_name(self) -> str:
        return self.model