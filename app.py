"""Vercel ASGI entrypoint; the existing static PWA is served at the root."""
from fastapi.staticfiles import StaticFiles

from api.function_app import app

# Register API routes first. The HTML, JS, CSS, icons and PWA remain unchanged.
app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")
