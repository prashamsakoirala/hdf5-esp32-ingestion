import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from routes.health import router as health_router
from routes.stations import router as stations_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("API starting up")
    yield
    logger.info("API shut down")


app = FastAPI(title="Seismic Data API", lifespan=lifespan)
app.include_router(health_router)
app.include_router(stations_router)
