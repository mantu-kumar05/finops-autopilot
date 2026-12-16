"""Central configuration, read from environment variables."""
import os


def _f(name: str, default: str) -> str:
    return os.getenv(name, default)


# Free-tier friendly defaults. Override with LLM_MODEL if a provider retires one.
DEFAULT_MODELS = {
    "groq": "openai/gpt-oss-120b",
    "gemini": "gemini-2.5-flash",
    "anthropic": "claude-haiku-5-5",
}


class Settings:
    DATABASE_URL: str = _f("DATABASE_URL", "postgresql://postgres:your_password@localhost:5432/finops")
    # LLM providers (all optional - without any key the agent uses its rules fallback).
    GROQ_API_KEY: str = _f("GROQ_API_KEY", "")          # free tier
    GEMINI_API_KEY: str = _f("GEMINI_API_KEY", "")      # free tier
    ANTHROPIC_API_KEY: str = _f("ANTHROPIC_API_KEY", "")  # paid
    LLM_PROVIDER: str = _f("LLM_PROVIDER", "")          # groq | gemini | anthropic (auto if empty)
    LLM_MODEL: str = _f("LLM_MODEL", "")                # empty = provider default
    LLM_TIMEOUT_SECONDS: float = float(_f("LLM_TIMEOUT_SECONDS", "20"))
    LLM_MAX_RETRIES: int = int(_f("LLM_MAX_RETRIES", "1"))
    # Policy guardrails
    AUTO_RESOLVE_MIN_CONFIDENCE: float = float(_f("AUTO_RESOLVE_MIN_CONFIDENCE", "0.85"))
    AUTO_RESOLVE_MAX_AMOUNT: float = float(_f("AUTO_RESOLVE_MAX_AMOUNT", "5000"))
    AUTO_RESOLVE_MAX_DIFFERENCE: float = float(_f("AUTO_RESOLVE_MAX_DIFFERENCE", "50"))
    # CORS (comma separated). Add your Vercel URL in production.
    CORS_ORIGINS: list[str] = [o.strip() for o in _f("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]

    def provider(self) -> str | None:
        """Which LLM provider is active. Free providers win over the paid one."""
        keys = {"groq": self.GROQ_API_KEY, "gemini": self.GEMINI_API_KEY, "anthropic": self.ANTHROPIC_API_KEY}
        wanted = self.LLM_PROVIDER.strip().lower()
        if wanted:
            return wanted if keys.get(wanted) else None
        for name in ("groq", "gemini", "anthropic"):
            if keys[name]:
                return name
        return None

    def model(self) -> str | None:
        p = self.provider()
        return (self.LLM_MODEL or DEFAULT_MODELS[p]) if p else None


settings = Settings()
