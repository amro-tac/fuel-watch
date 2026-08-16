import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import router as v1_router
from app.config import settings
from app.database import engine
from app.models import Base  # imports all models so metadata is populated


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Create all tables on startup (dev convenience — use Alembic for production)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Background loops — each is a no-op if its config is missing
    from app.digest import digest_loop
    from app.pump.modbus import poll_loop as modbus_loop
    tasks = [
        asyncio.create_task(digest_loop()),
        asyncio.create_task(modbus_loop()),
    ]

    yield

    for task in tasks:
        task.cancel()
    for task in tasks:
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="Fuel Watch API",
    version="0.3.0",
    lifespan=lifespan,
    # The interactive docs enumerate every route, parameter and schema.
    # Useful on a dev box, a free map of the attack surface anywhere else.
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
    openapi_url="/openapi.json" if settings.DEBUG else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(v1_router, prefix="/api/v1")


@app.get("/health")
def health():
    return {"status": "ok"}
