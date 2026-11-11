"""Launch the API (ONE Uvicorn worker: the in-memory index and the lock are process-local):  python -m ebr_api

Binds to 127.0.0.1 unless ``EBR_API_HOST`` says otherwise (the container image sets the all-interfaces address INSIDE its private network;
nothing is published from it). ``EBR_API_PORT`` (default 8731). /query needs EBR_OLLAMA_ENABLE=1 and EBR_OLLAMA_MODEL.
"""

import os

import uvicorn

from ebr_api.app import create_app

if __name__ == "__main__":
    uvicorn.run(create_app(), host=os.environ.get("EBR_API_HOST", "127.0.0.1"), port=int(os.environ.get("EBR_API_PORT", "8731")), workers=1)
