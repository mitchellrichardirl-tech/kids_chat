import logging
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .config import (
    LLM_API_KEY,
    LLM_GATEWAY_URL,
    LLM_MODEL,
    MAX_HISTORY_TURNS,
    SYSTEM_PROMPT,
    DB_PATH,
)

from .utils.logging import ContextLogger
from .conversation import Conversation
from .database.connection import init as db_init
from .database.schema import SchemaManager
from .database.repository import (
  UserRepository,
  ConversationRepository,
  MessageRepository
)   
ContextLogger.setup_logging(level="INFO")
logger = ContextLogger("kids-chat")


# ---------------------------------------------------------------------------
# Content filtering — a thin backstop, not a comprehensive moderation system.
# The system prompt does most of the work. Expand this list based on what
# your kids actually try; don't attempt to enumerate everything upfront.
# ---------------------------------------------------------------------------
BLOCKED_KEYWORDS: list[str] = [
    # add terms as needed
]

FRIENDLY_REFUSAL = "I can't help with that — want to ask something else?"
SAFE_FALLBACK = (
    "Hmm, I'm not sure how to respond to that. Want to try a different question?"
)


def content_is_ok(text: str) -> bool:
    lower = text.lower()
    return not any(kw in lower for kw in BLOCKED_KEYWORDS)


# ---------------------------------------------------------------------------
# App state
# ---------------------------------------------------------------------------
conversation = Conversation(max_turns=MAX_HISTORY_TURNS)
http_client: httpx.AsyncClient | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global http_client
    http_client = httpx.AsyncClient(timeout=120.0)
    logger.info("HTTP client ready")
    # --- initialise the database ---
    logger.info("Initializing database at %s", DB_PATH)
    global manager
    manager = db_init(DB_PATH)          # creates the ConnectionManager
    SchemaManager(manager).init_db()  # creates tables (idempotent now)
    logger.info("Database ready at %s", DB_PATH)

    yield
    await http_client.aclose()


app = FastAPI(title="Kids Chat", lifespan=lifespan)


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------
class ChatRequest(BaseModel):
    message: str


class ChatResponse(BaseModel):
    reply: str


# ---------------------------------------------------------------------------
# API routes
# ---------------------------------------------------------------------------
@app.post("/api/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    assert http_client is not None

    user_text = request.message.strip()
    if not user_text:
        raise HTTPException(400, "Message cannot be empty.")

    # --- input filter ---
    if not content_is_ok(user_text):
        return ChatResponse(reply=FRIENDLY_REFUSAL)

    conversation.add_user_message(user_text)
    prompt = conversation.build_prompt(SYSTEM_PROMPT)

    # --- call the gateway ---
    try:
        resp = await http_client.post(
            f"{LLM_GATEWAY_URL}/generate",
            json={
                "model": LLM_MODEL,
                "prompt": prompt,
                "raw": True,          # we already formatted the ChatML template
                "stream": False,
                "options": {
                    "stop": ["<|end|>", "<|user|>"],
                },
            },
            headers={
                "x-api-key": LLM_API_KEY,
                "x-client-name": "kids-chat",
            },
        )
        resp.raise_for_status()
    except httpx.HTTPError as exc:
        logger.error("Gateway error: %s", exc)
        conversation.messages.pop()  # roll back the user msg we just appended
        raise HTTPException(502, "Couldn't reach the AI — try again in a moment.")

    reply_text = resp.json().get("response", "").strip()

    # --- output filter ---
    if not content_is_ok(reply_text):
        logger.warning("Output filtered: %s", reply_text[:200])
        reply_text = SAFE_FALLBACK

    conversation.add_assistant_message(reply_text)
    return ChatResponse(reply=reply_text)


@app.post("/api/reset")
async def reset() -> dict[str, str]:
    conversation.clear()
    return {"status": "ok"}


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Database repositories
# ---------------------------------------------------------------------------

user_repo = UserRepository(manager)
conversation_repo = ConversationRepository(manager)
message_repo = MessageRepository(manager)

# --- USERS ---

@app.put("/api/users/")
async def create_user(user: dict) -> dict:
    """Create a new user."""
    if not user.get("username") or not user.get("pin_hash"):
        raise HTTPException(status_code=400, detail="Username and pin_hash are required")
    try:
        user_row = user_repo.create(
            username=user.get("username"),
            pin_hash=user.get("pin_hash"),
            display_name=user.get("display_name", user.get("username"))
        )
        return {"user_id": user_row["id"]}
    except Exception as e:
        logger.error("Error creating user: %s", e)
        raise HTTPException(status_code=500, detail="Error creating user")

# ---------------------------------------------------------------------------
# Static frontend — mounted last so /api/* routes take priority
# ---------------------------------------------------------------------------
_frontend = Path(__file__).resolve().parent.parent / "frontend"
app.mount("/", StaticFiles(directory=str(_frontend), html=True), name="frontend")