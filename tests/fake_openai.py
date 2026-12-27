"""OpenAI's authorization server and Responses API on this machine, in the documented shapes.

Written from the pages below https://developers.openai.com/siwc/token-sharing-open-source , read on
2026-12-27. It shows that the program fits the pages, not that the service does.
"""

import base64
import hashlib
import http.client
import json
import secrets
import threading
import time
from functools import cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

GRANTED = "chatgpt.tokens.use.direct email offline_access openid profile resource.invoke"
CLIENT = "oaiapp_test"
EMAIL = "person@example.com"
SHA256_DER = bytes.fromhex("3031300d060960864801650304020105000420")


def b64(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _is_prime(n):
    if any(n % p == 0 for p in (3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47)):
        return False
    d, r = n - 1, 0
    while d % 2 == 0:
        d, r = d // 2, r + 1
    for _ in range(12):
        x = pow(secrets.randbelow(n - 3) + 2, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(r - 1):
            x = x * x % n
            if x == n - 1:
                break
        else:
            return False
    return True


@cache
def rsa_key(_name="signer"):
    """n, d of a key for the tests of this run."""

    def prime():
        while True:
            n = secrets.randbits(1024) | (3 << 1022) | 1
            if n % 65537 != 1 and _is_prime(n):
                return n

    p, q = prime(), prime()
    return p * q, pow(65537, -1, (p - 1) * (q - 1))


def jwt(claims, key="signer", **header):
    n, d = rsa_key(key)
    head = {"alg": "RS256", "kid": "k1", "typ": "JWT"} | header
    signed = ".".join(b64(json.dumps(x).encode()) for x in (head, claims))
    ending = b"\x00" + SHA256_DER + hashlib.sha256(signed.encode()).digest()
    block = b"\x00\x01" + b"\xff" * (256 - 2 - len(ending)) + ending
    return f"{signed}.{b64(pow(int.from_bytes(block), d, n).to_bytes(256))}"


# -- what the Responses API sends ------------------------------------------------------------------


def message(text):
    part = {"type": "output_text", "text": text, "annotations": [], "logprobs": []}
    return {
        "id": "msg_1",
        "type": "message",
        "status": "completed",
        "role": "assistant",
        "content": [part],
    }


def call(name, arguments="{}", call_id="call_1", **more):
    return {
        "type": "function_call",
        "id": f"fc_{call_id}",
        "call_id": call_id,
        "name": name,
        "namespace": "trasluz",
        "arguments": arguments,
        "status": "completed",
        **more,
    }


REASONING = {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "gAAAAcanary"}


def response(*items, status="completed", **more):
    """The events of one answer."""
    whole = {"id": "resp_1", "object": "response", "model": "gpt-6.3-astra", "error": None}
    events = [{"type": "response.created", "response": {**whole, "status": "in_progress"}}]
    for n, item in enumerate(items):
        if item["type"] == "message":
            text = item["content"][0]["text"]
            events.append(
                {"type": "response.output_text.delta", "output_index": n, "delta": text[:3]}
            )
        events.append({"type": "response.output_item.done", "output_index": n, "item": item})
    usage = {"input_tokens": 40, "output_tokens": 7, "total_tokens": 47}
    last = {**whole, "status": status, "output": list(items), "usage": usage, **more}
    return [*events, {"type": f"response.{status}", "response": last}]


def failed(code):
    return response(status="failed", error={"code": code, "message": "canary-of-openai"})


class FakeOpenAI(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.url = f"http://127.0.0.1:{self.server_address[1]}"
        self.granted = GRANTED
        self.subject = "user-1"
        self.claims = {}  # put over those of the ID token
        self.signer = "signer"
        self.lifetime = 3600
        self.codes = {}
        self.refresh, self.access = set(), set()
        self.token_error = None  # (status, body) for the next requests to the token endpoint
        self.revoke_status = 200
        #: For /v1/responses: a list of events, or (status, body).
        self.answers = []
        self.models = [
            {"slug": "gpt-6.2-sol", "display_name": "GPT-6.2 Sol", "visibility": "list"},
            {"slug": "gpt-hidden", "display_name": "Hidden", "visibility": "hide"},
            {"slug": "gpt-6.3-astra", "display_name": "GPT-6.3 Astra", "visibility": "list"},
        ]
        self.authorized, self.forms, self.requests = [], [], []
        self.decline = False  # what the person does at the page of OpenAI

    def tokens(self):
        """A new pair. Its texts are canaries: they must turn up nowhere."""
        access, renew = (f"canary-{k}-{secrets.token_hex(12)}" for k in ("access", "refresh"))
        self.access.add(access)
        self.refresh.add(renew)
        return {"access_token": access, "refresh_token": renew, "token_type": "Bearer"} | {
            "expires_in": self.lifetime,
            "scope": self.granted,
            "earliest_refresh_at": int(time.time()) + 1800,
        }

    def record(self, **more):
        """What the sign-in command hands over."""
        said = self.tokens()
        return {
            "email": EMAIL,
            "issuer": self.url,
            "subject": self.subject,
            "client_id": CLIENT,
            "ext_agent_host_id": "urn:uuid:00000000-0000-4000-8000-000000000001",
            **{k: said[k] for k in ("access_token", "refresh_token", "token_type", "expires_in")},
            "scopes": self.granted.split(),
            "saved_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            **more,
        }

    def come_back(self, url, decline=False, **callback):
        """The address to which OpenAI sends the browser of a person who opened ``url``."""
        asked = {k: v for k, (v,) in parse_qs(urlsplit(url).query).items()}
        self.authorized.append(asked)
        client = asked["client_id"]
        client = CLIENT if client == "dynamic_agent_client" else client
        code = f"canary-code-{secrets.token_hex(6)}"
        self.codes[code] = asked | {"client_id": client}
        given = {"code": code, "scope": self.granted, "client_id": client}
        if decline:
            given = {"error": "access_denied"}
        answer = given | {"state": asked["state"]} | callback
        answer = {k: v for k, v in answer.items() if v is not None}
        return f"{asked['redirect_uri']}?{urlencode(answer)}"

    def browser(self, decline=False, before=(), **callback):
        """A person at a browser: opens the address, allows it, and is sent back. ``before`` are
        queries that somebody else sends to the listener first."""

        def visit(url):
            address = self.come_back(url, decline, **callback)
            back = urlsplit(address)

            def go():
                self.pages = []
                for query in (*before, back.query):
                    line = http.client.HTTPConnection(back.hostname, back.port, timeout=10)
                    line.request("GET", f"{back.path}?{query}")
                    got = line.getresponse()
                    self.pages.append((got.status, got.read().decode()))
                    line.close()

            threading.Thread(target=go, daemon=True).start()

        return visit


class _Handler(BaseHTTPRequestHandler):
    server: FakeOpenAI

    def log_message(self, *_):
        pass

    def _answer(self, status, body):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        s = self.server
        if self.path == "/.well-known/jwks.json":
            n, _ = rsa_key("signer")
            key = {"kty": "RSA", "use": "sig", "alg": "RS256", "kid": "k1", "e": "AQAB"}
            return self._answer(200, {"keys": [key | {"n": b64(n.to_bytes(256))}]})
        if self.path == "/.well-known/openid-configuration":
            url = f"{s.url}/api/accounts/oauth/revoke"
            return self._answer(200, {"issuer": s.url, "revocation_endpoint": url})
        if self.path.startswith("/api/accounts/authorize?"):  # the person allows it at once
            self.send_response(302)
            self.send_header("Location", s.come_back(self.path, s.decline))
            self.send_header("Content-Length", "0")
            return self.end_headers()
        if self.path == "/v1/models" and self._allowed():
            return self._answer(200, {"models": s.models})
        return self._answer(404, {})

    def _allowed(self):
        kind, _, token = self.headers.get("Authorization", "").partition(" ")
        if kind == "Bearer" and token in self.server.access:
            return True
        self._answer(401, {"detail": "canary-of-openai"})
        return False

    def do_POST(self):
        s, raw = self.server, self.rfile.read(int(self.headers["Content-Length"]))
        if self.path == "/v1/responses":
            if not self._allowed():
                return None
            s.requests.append((dict(self.headers), json.loads(raw)))
            answer = s.answers.pop(0)
            if isinstance(answer, tuple):
                return self._answer(*answer)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for event in answer:
                self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())
            return None
        form = {k: v for k, (v,) in parse_qs(raw.decode()).items()}
        s.forms.append((self.path, form))
        if self.path == "/api/accounts/oauth/revoke":
            s.refresh.discard(form["token"])
            return self._answer(s.revoke_status, b"")
        if self.path != "/api/accounts/oauth/token":
            return self._answer(404, {})
        if s.token_error:
            return self._answer(*s.token_error)
        if form.get("resource") != "https://api.openai.com/v1" or "client_secret" in form:
            return self._answer(400, {"error": "invalid_request"})
        if form["grant_type"] == "refresh_token":
            if form["refresh_token"] not in s.refresh or form["client_id"] != CLIENT:
                return self._answer(400, {"error": "invalid_grant"})
            s.refresh.discard(form["refresh_token"])  # each works once
            return self._answer(200, s.tokens())
        asked = s.codes.pop(form["code"], None)
        proof = b64(hashlib.sha256(form["code_verifier"].encode()).digest())
        if (
            asked is None
            or proof != asked["code_challenge"]
            or form["redirect_uri"] != asked["redirect_uri"]
            or form["client_id"] != asked["client_id"]
        ):
            return self._answer(400, {"error": "invalid_grant"})
        now = int(time.time())
        claims = {"iss": s.url, "aud": form["client_id"], "sub": s.subject, "email": EMAIL}
        claims |= {"iat": now, "exp": now + 3600, "nonce": asked["nonce"]} | s.claims
        return self._answer(200, s.tokens() | {"id_token": jwt(claims, s.signer)})
