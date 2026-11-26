import pytest


@pytest.fixture(autouse=True)
def no_real_credentials(monkeypatch):
    """Tests must never reach a real LLM: drop any credentials a .env load may have put in os.environ."""
    for name in ("GEMINI_API_KEY", "GEMINI_MODEL", "GEMINI_MODELS", "GROQ_API_KEY", "GROQ_MODELS",
                 "NVIDIA_API_KEY", "NVIDIA_MODELS", "NVIDIA_THINKING",
                 "AWS_BEARER_TOKEN_BEDROCK", "AWS_REGION"):
        monkeypatch.delenv(name, raising=False)
