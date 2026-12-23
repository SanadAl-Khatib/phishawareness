# A deliberate copy of backend/app/tests/asgi_cases.py - test_two_step_copy.py keeps the two the same.
"""One request given to the application piece by piece, as a server gives it (the final security review,
design calls N3766, N3767): what the test client cannot do - it hands a body over whole. The pieces that were
taken are counted, so a test can say that the rest never was."""
import asyncio
import json

PIECE = 64 * 1024                        # what uvicorn hands over at most at once


class Answer:
    def __init__(self, status, headers, body, taken):
        self.status, self.headers, self.body, self.taken = status, headers, body, taken

    def json(self):
        return json.loads(self.body)


def ask(app, path, *, size=0, method="POST", headers=None, says=None, query="", body=None,
        client=("testclient", 50000)) -> Answer:
    """`method` `path` with a body of `size` bytes (or `body`), in pieces of PIECE. `says`: its
    Content-Length - None: none is sent, as in a chunked request. `Answer.taken`: the bytes the application
    took. It comes from the address and browser the test client has."""
    given = body if body is not None else b"[" + b"1," * ((size - 2) // 2) + b" " * (size % 2) + b"1"
    assert body is not None or len(given) in (size, max(size, 2)), (len(given), size)
    pieces = [given[at:at + PIECE] for at in range(0, len(given), PIECE)] or [b""]
    fields = {"host": "testserver", "user-agent": "testclient", **(headers or {})}
    if says is not None:
        fields["content-length"] = str(says)
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
             "path": path, "raw_path": path.encode(), "root_path": "", "scheme": "http",
             "query_string": query.encode(),
             "headers": [(k.lower().encode(), v.encode()) for k, v in fields.items()],
             "client": client, "server": ("testserver", 80)}
    taken, sent = [0], []

    async def receive():
        if not pieces:
            return {"type": "http.disconnect"}
        piece = pieces.pop(0)
        taken[0] += len(piece)
        return {"type": "http.request", "body": piece, "more_body": bool(pieces)}

    async def send(message):
        sent.append(message)
    asyncio.run(app(scope, receive, send))
    start = next(x for x in sent if x["type"] == "http.response.start")
    whole = b"".join(x.get("body", b"") for x in sent if x["type"] == "http.response.body")
    return Answer(start["status"], {k.decode(): v.decode() for k, v in start["headers"]}, whole, taken[0])
