import asyncio
import base64
import json
import logging
import os
from contextlib import asynccontextmanager

import httpx
import redis.asyncio as aioredis
import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from local_node.local_ai import process_local_frame
from local_node.cloud_connector import should_send, package_for_cloud

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
CLOUD_API_URL = os.environ.get("CLOUD_API_URL", "http://localhost:8001")

# Global state
active_websockets: list[WebSocket] = []
redis_client: aioredis.Redis = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup: connect Redis & launch the Pub/Sub listener background task."""
    global redis_client
    redis_client = aioredis.from_url(REDIS_URL, decode_responses=True)
    logger.info(f"✅ Local Node connected to Redis at {REDIS_URL}")

    # Start background listener for cloud AI results
    listener_task = asyncio.create_task(redis_pubsub_listener())

    yield  # App runs here

    listener_task.cancel()
    await redis_client.aclose()


app = FastAPI(
    title="FieldOS Ultra – Local Edge Gateway",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─────────────────────────────────────────────────────────────────────────────
# Background: Redis Pub/Sub Listener → broadcasts cloud results to all clients
# ─────────────────────────────────────────────────────────────────────────────
async def redis_pubsub_listener():
    """Listens to `ai_results` channel and forwards cloud AI results to all connected UIs."""
    subscriber = aioredis.from_url(REDIS_URL, decode_responses=True)
    pubsub = subscriber.pubsub()
    await pubsub.subscribe("ai_results")
    logger.info("🔊 Local Node subscribed to Redis channel: ai_results")

    async for message in pubsub.listen():
        if message["type"] == "message":
            payload = message["data"]
            logger.info(f"📡 Cloud AI Result received via Pub/Sub: {payload[:80]}...")
            # Broadcast to ALL connected WebSocket clients (the React Dashboard)
            dead = []
            for ws in active_websockets:
                try:
                    await ws.send_text(payload)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                active_websockets.remove(ws)


# ─────────────────────────────────────────────────────────────────────────────
# WebSocket: Receives raw video frames from ESP32 / Webcam / Drone
# ─────────────────────────────────────────────────────────────────────────────
@app.websocket("/ws/stream")
async def video_stream_endpoint(websocket: WebSocket):
    """
    Primary ingestion point for ESP32 video frames.
    1. Runs lightweight YOLOv8n locally.
    2. If anomaly detected → ships Base64 frame to Cloud GPU via HTTP.
    3. Cloud result arrives asynchronously via Redis Pub/Sub.
    """
    await websocket.accept()
    active_websockets.append(websocket)
    logger.info("📷 ESP32 / Video Client connected.")

    try:
        async with httpx.AsyncClient() as http:
            while True:
                frame_bytes = await websocket.receive_bytes()

                # Stage 1: Local lightweight inference
                local_result, frame = process_local_frame(frame_bytes)

                if local_result.get("status") == "skipped":
                    await websocket.send_text(json.dumps(local_result))
                    continue

                # Send instant local result back to the UI
                await websocket.send_text(json.dumps({
                    "source": "local",
                    **local_result
                }))

                # Stage 2: Conditional cloud dispatch
                if should_send(local_result):
                    payload = package_for_cloud(frame, local_result)
                    try:
                        resp = await http.post(
                            f"{CLOUD_API_URL}/analyze",
                            json=payload,
                            timeout=10.0
                        )
                        if resp.status_code == 200:
                            task_data = resp.json()
                            logger.info(f"☁️  Task dispatched to Cloud: {task_data.get('task_id')}")
                        else:
                            logger.warning(f"Cloud API returned {resp.status_code}")
                    except httpx.RequestError as e:
                        logger.error(f"Cloud unreachable: {e}")

    except WebSocketDisconnect:
        active_websockets.remove(websocket)
        logger.info("📷 Video client disconnected.")


# ─────────────────────────────────────────────────────────────────────────────
# REST: Dashboard / Frontend endpoints
# ─────────────────────────────────────────────────────────────────────────────
@app.get("/health")
async def health():
    return {"status": "online", "node": "local_edge", "version": "2.0.0"}


@app.get("/ws-clients")
async def ws_clients():
    """Returns count of active streaming clients."""
    return {"active_streams": len(active_websockets)}


@app.websocket("/ws/dashboard")
async def dashboard_ws(websocket: WebSocket):
    """
    Separate channel for React Dashboard to receive real-time AI results.
    No video needed — pure JSON event stream.
    """
    await websocket.accept()
    active_websockets.append(websocket)
    logger.info("🖥️  Dashboard client connected.")
    try:
        while True:
            # Keep alive: client can send pings
            await websocket.receive_text()
    except WebSocketDisconnect:
        if websocket in active_websockets:
            active_websockets.remove(websocket)
        logger.info("🖥️  Dashboard client disconnected.")


if __name__ == "__main__":
    uvicorn.run("local_node.main:app", host="0.0.0.0", port=8000, reload=False)
