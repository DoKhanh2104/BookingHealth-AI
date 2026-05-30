"""
FastAPI application entry point — BookingHealth AI Service.
"""
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.api.chat import router as chat_router
from app.api.health import router as health_router
from app.rag.pipeline import get_rag  # warm-up on startup

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("bookinghealth-ai")

settings = get_settings()

app = FastAPI(
    title="BookingHealth AI Service",
    description="RAG-powered AI assistant for BookingHealth — tìm bác sĩ, phòng khám, lịch khám.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# ── CORS ──────────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ───────────────────────────────────────────────────────────────────
app.include_router(health_router)
app.include_router(chat_router, prefix="/api")


# ── Startup ───────────────────────────────────────────────────────────────────
@app.on_event("startup")
async def startup_event():
    log.info("🚀 BookingHealth AI Service starting on port %s", settings.PORT)
    try:
        get_rag()  # warm-up: init LLM + agent
        log.info("✅ RAG agent initialized successfully")
    except Exception as e:
        log.error("❌ Failed to initialize RAG agent: %s", e)


@app.get("/", include_in_schema=False)
def root():
    return {
        "service": "BookingHealth AI",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/health",
        "chat": "/api/ai/chat",
        "websocket": "/api/ai/chat/ws",
    }
