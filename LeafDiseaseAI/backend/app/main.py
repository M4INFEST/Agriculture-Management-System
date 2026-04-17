from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.endpoints import stream, dataset

app = FastAPI(
    title="AI Leaf Disease Detection API",
    description="Endpoint for receiving video frames, analyzing them using AI, and providing disease analysis and pest recommendations.",
    version="1.0.0"
)

# Allow CORS for development/testing
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(stream.router, prefix="/api/v1")
app.include_router(dataset.router, prefix="/api/v1")

@app.get("/health")
def health_check():
    return {"status": "ok", "message": "System is operational"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
