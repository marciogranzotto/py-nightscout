"""Fixtures shared by the tests."""
import pytest_asyncio
from aiohttp import web


class FakeNightscout:
    """A local web server that stands in for a Nightscout site."""

    def __init__(self):
        self.url = None
        self.requests = []
        self._responses = {}

    def returns(self, path, payload, method="GET", status=200):
        """Set the JSON sent back for a path. Any other path gets a 404."""
        self._responses[(method, path)] = (payload, status)

    async def handle(self, request):
        body = await request.json() if request.can_read_body else None
        self.requests.append(
            {
                "method": request.method,
                "path": request.path,
                "headers": request.headers,
                "json": body,
            }
        )
        payload, status = self._responses.get((request.method, request.path), ({}, 404))
        return web.json_response(payload, status=status)


@pytest_asyncio.fixture(name="server")
async def server_fixture():
    """Run a fake Nightscout site for one test."""
    fake = FakeNightscout()
    app = web.Application()
    app.router.add_route("*", "/{path:.*}", fake.handle)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    fake.url = f"http://127.0.0.1:{runner.addresses[0][1]}"
    yield fake
    await runner.cleanup()
