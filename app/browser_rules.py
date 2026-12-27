"""Headers that tell the browser what our pages may do."""

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

RULES = {
    # Load and run only our own files. Text that slips into a page can't run as a script.
    # The page may talk to us, and to the weather service (app/weather.py says why).
    "Content-Security-Policy": (
        "default-src 'self'; connect-src 'self' https://api.open-meteo.com; "
        "base-uri 'none'; form-action 'self'; "
        "frame-ancestors 'none'; object-src 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    # For a year, only use https here. Browsers ignore this on a developer's http address.
    "Strict-Transport-Security": "max-age=31536000",
    "Referrer-Policy": "same-origin",
}
# FastAPI's own API page loads its scripts from another website.
LEFT_OUT = ("/docs", "/redoc")


class BrowserRules:
    """Adds the rules to every answer. It doesn't hold answers back, so live ones stay live."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"].startswith(LEFT_OUT):
            await self._app(scope, receive, send)
            return

        async def send_with_rules(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).update(RULES)
            await send(message)

        await self._app(scope, receive, send_with_rules)
