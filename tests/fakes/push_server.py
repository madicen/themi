"""A push server and the browser it's for (AP8b): keeps what's posted, and reads it as the
browser would (RFC 8291), so a test sees what the phone would show.

server = FakePush(); server.start()
phone = server.browser()                 # its address and keys, as `subscribe` gives them
server.status = 410                      # what it answers from now on
phone.shown()                            # each notification's JSON
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi import FastAPI, Request
from fastapi.responses import Response

from tests.fakes._server import BackgroundServer
from themi.standard.web_chat_push import b64


def point(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )


@dataclass
class Browser:
    url: str
    private: ec.EllipticCurvePrivateKey = field(
        default_factory=lambda: ec.generate_private_key(ec.SECP256R1())
    )
    auth: bytes = field(default_factory=lambda: os.urandom(16))
    posted: list[tuple[dict[str, str], bytes]] = field(default_factory=list)

    def form(self) -> dict[str, str]:
        return {"url": self.url, "key": b64(point(self.private)), "auth": b64(self.auth)}

    def read(self, body: bytes) -> bytes:
        salt, size, theirs, sealed = body[:16], body[20], body[21:86], body[86:]
        assert size == 65 and len(body) <= 4096
        public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs)
        shared = self.private.exchange(ec.ECDH(), public)

        def derive(by: bytes, secret: bytes, info: bytes, length: int) -> bytes:
            return HKDF(hashes.SHA256(), length, by, info).derive(secret)

        keyed = derive(self.auth, shared, b"WebPush: info\x00" + point(self.private) + theirs, 32)
        key = derive(salt, keyed, b"Content-Encoding: aes128gcm\x00", 16)
        nonce = derive(salt, keyed, b"Content-Encoding: nonce\x00", 12)
        opened = AESGCM(key).decrypt(nonce, sealed, None)
        assert opened[-1:] == b"\x02"
        return opened[:-1]

    def shown(self) -> list[dict[str, Any]]:
        return [json.loads(self.read(body)) for _, body in self.posted]


class FakePush(BackgroundServer):
    def __init__(self) -> None:
        self.browsers: dict[str, Browser] = {}
        self.status = 201
        self.tries = 0
        app = FastAPI()

        @app.post("/push/{name}")
        async def push(name: str, request: Request) -> Response:
            self.tries += 1
            if self.status == 201:
                body = await request.body()
                self.browsers[name].posted.append((dict(request.headers), body))
            return Response(status_code=self.status)

        super().__init__(app)

    def browser(self) -> Browser:
        name = f"phone{len(self.browsers) + 1}"
        self.browsers[name] = Browser(f"{self.url}/push/{name}")
        return self.browsers[name]
