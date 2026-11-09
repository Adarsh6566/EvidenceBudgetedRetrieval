"""Launch the API on 127.0.0.1 only:  python -m ebr_api   (needs EBR_OLLAMA_ENABLE=1 and EBR_OLLAMA_MODEL for /query)."""

import os

import uvicorn

from ebr_api.app import create_app

if __name__ == "__main__":
    uvicorn.run(create_app(), host="127.0.0.1", port=int(os.environ.get("EBR_API_PORT", "8731")))
