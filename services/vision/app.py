import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool

from detector import ImageInputError, InferenceResult, MAX_IMAGE_BYTES, load_detector


logger = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(app: FastAPI):
    weights = Path(os.environ.get("MODEL_WEIGHTS", "/models/best.pt"))
    config = Path(os.environ.get("MODEL_CONFIG", "/models/inference.json"))
    app.state.detector = load_detector(weights, config)
    app.state.inference_lock = asyncio.Lock()
    logger.info("Loaded %s from %s for CPU inference", app.state.detector.config.model, weights)
    yield


app = FastAPI(title="Fruit detection", lifespan=lifespan)


@app.get("/health")
async def health(request: Request) -> dict[str, str]:
    return {"status": "ok", "model": request.app.state.detector.config.model}


@app.post("/infer")
async def infer(request: Request, image: Annotated[UploadFile, File()]) -> InferenceResult:
    if image.size is not None and image.size > MAX_IMAGE_BYTES:
        raise HTTPException(413, "JPEG exceeds the 16 MiB limit")
    try:
        async with request.app.state.inference_lock:
            return await run_in_threadpool(request.app.state.detector.infer, image.file)
    except ImageInputError as error:
        raise HTTPException(error.status_code, str(error)) from error
    except Exception as error:
        logger.exception("YOLO inference failed")
        raise HTTPException(500, "YOLO inference failed") from error
