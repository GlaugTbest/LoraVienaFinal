"""Application entry point."""

import threading
import time
import webbrowser

import uvicorn

from app.config import settings


def open_browser_when_ready() -> None:
    time.sleep(1.2)
    webbrowser.open(settings.local_url)


if __name__ == "__main__":
    if settings.OPEN_BROWSER:
        threading.Thread(target=open_browser_when_ready, daemon=True).start()

    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=False,
        log_level="warning",
        server_header=False,
        date_header=False,
    )
