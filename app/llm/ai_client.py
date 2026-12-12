import os
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

# OpenCode Console inference API (OpenAI-compatible).
OPENCODE_API_KEY = os.getenv("OPENCODE_API_KEY")
OPENCODE_BASE_URL = (
    os.getenv("OPENCODE_BASE_URL")
    or "https://opencode.ai/inference/openai/v1"
).rstrip("/")
OPENCODE_SESSION_ID = os.getenv("OPENCODE_SESSION_ID") or "frugify-ai-backend"
OPENCODE_USER_AGENT = "Frugify-AI/1.0"

# DeepSeek V4.1 Flash is currently a low-cost paid model. Free models are only
# available inside the OpenCode client, so server integrations need a paid
# Console model (or an OpenCode Go plan).
DEFAULT_MODEL = "deepseek-v4.1-flash"
AI_MODEL = os.getenv("AI_MODEL") or DEFAULT_MODEL
AI_CHAT_MODEL = os.getenv("AI_CHAT_MODEL") or AI_MODEL
AI_EXTRACTION_MODEL = os.getenv("AI_EXTRACTION_MODEL") or AI_MODEL
AI_EMBEDDING_MODEL = (
    os.getenv("AI_EMBEDDING_MODEL") or "text-embedding-3-small"
)

if not OPENCODE_API_KEY:
    raise ValueError(
        "OPENCODE_API_KEY is required. Create an API key in the OpenCode Console "
        "and add it to your .env file."
    )


def get_ai_headers(session_id: str | None = None) -> dict[str, str]:
    return {
        "x-opencode-session": session_id or OPENCODE_SESSION_ID,
        "User-Agent": OPENCODE_USER_AGENT,
    }


def get_ai_client(session_id: str | None = None) -> OpenAI:
    return OpenAI(
        api_key=OPENCODE_API_KEY,
        base_url=OPENCODE_BASE_URL,
        default_headers=get_ai_headers(session_id),
    )
