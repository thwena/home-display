"""Optional OpenID Connect authorization code flow for management sessions."""
from base64 import urlsafe_b64encode
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import secrets
from time import monotonic
from urllib.parse import urlencode, urlsplit

import httpx
import jwt

ROLES = {"admin", "operator", "viewer"}
SIGNATURES = {"RS256", "RS384", "RS512", "ES256", "ES384", "ES512"}


def https_url(value):
    url = urlsplit(value)
    if url.scheme != "https" or not url.hostname or url.username or url.password or url.fragment or url.query:
        raise ValueError("OIDC settings require HTTPS URLs")
    return value


@dataclass(frozen=True)
class Transaction:
    binding: str
    nonce: str
    verifier: str
    expires: float


class OIDC:
    def __init__(self, file, clock=monotonic):
        file = Path(file)
        if file.stat().st_mode & 0o077:
            raise ValueError("OIDC settings must be private")
        settings = json.loads(file.read_text())
        self.issuer = https_url(settings["issuer"])
        self.client_id = settings["client_id"]
        self.secret = settings["client_secret"]
        self.redirect = https_url(settings["redirect_uri"])
        self.claim = settings.get("role_claim", "groups")
        self.mapping = settings["roles"]
        if not self.client_id or not self.secret or not self.mapping or set(self.mapping.values()) - ROLES:
            raise ValueError("Invalid OIDC client or role mapping")
        self.console_only_recovery = settings.get("console_only_recovery", False)
        self.clock = clock
        self.transactions = {}

    async def discovery(self, client):
        response = await client.get(self.issuer.rstrip("/") + "/.well-known/openid-configuration")
        response.raise_for_status()
        metadata = response.json()
        if metadata["issuer"] != self.issuer:
            raise ValueError("Unexpected OIDC issuer")
        for key in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            https_url(metadata[key])
        return metadata

    async def begin(self, client):
        metadata = await self.discovery(client)
        now = self.clock()
        self.transactions = {key: item for key, item in self.transactions.items() if item.expires > now}
        if len(self.transactions) >= 128:
            raise ValueError("Too many OIDC login transactions")
        state = secrets.token_urlsafe(32)
        item = Transaction(secrets.token_urlsafe(32), secrets.token_urlsafe(32),
                           secrets.token_urlsafe(48), now + 300)
        self.transactions[state] = item
        challenge = urlsafe_b64encode(sha256(item.verifier.encode()).digest()).rstrip(b"=").decode()
        query = urlencode({
            "client_id": self.client_id, "redirect_uri": self.redirect,
            "response_type": "code", "scope": "openid profile", "state": state,
            "nonce": item.nonce, "code_challenge": challenge, "code_challenge_method": "S256",
        })
        return metadata["authorization_endpoint"] + "?" + query, item.binding

    async def complete(self, client, state, code, binding):
        item = self.transactions.get(state)
        if not item or item.expires <= self.clock() or not secrets.compare_digest(item.binding, binding):
            raise ValueError("Invalid OIDC transaction")
        del self.transactions[state]
        metadata = await self.discovery(client)
        token = await client.post(metadata["token_endpoint"], auth=(self.client_id, self.secret), data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": self.redirect,
            "code_verifier": item.verifier,
        })
        token.raise_for_status()
        document = await client.get(metadata["jwks_uri"])
        document.raise_for_status()
        encoded = token.json()["id_token"]
        header = jwt.get_unverified_header(encoded)
        algorithm = header["alg"]
        if algorithm not in SIGNATURES:
            raise ValueError("Unsupported OIDC signature algorithm")
        keys = [key for key in document.json()["keys"] if key.get("kid") == header.get("kid")
                and key.get("use", "sig") == "sig" and key.get("alg", algorithm) == algorithm]
        if len(keys) != 1:
            raise ValueError("Could not resolve a unique OIDC signing key")
        key = jwt.PyJWK.from_dict(keys[0], algorithm=algorithm)
        claims = jwt.decode(encoded, key.key, algorithms=[algorithm], audience=self.client_id,
                            issuer=self.issuer, options={"require": ["exp", "iat", "sub", "nonce"]})
        if not secrets.compare_digest(claims["nonce"], item.nonce):
            raise ValueError("Invalid OIDC nonce")
        audience = claims["aud"]
        if (isinstance(audience, list) and len(audience) > 1 or "azp" in claims) and claims.get("azp") != self.client_id:
            raise ValueError("Unexpected OIDC authorized party")
        groups = claims.get(self.claim, [])
        if isinstance(groups, str):
            groups = [groups]
        if not isinstance(groups, list) or not all(isinstance(group, str) for group in groups):
            raise ValueError("Invalid OIDC role claim")
        granted = {self.mapping[group] for group in groups if group in self.mapping}
        role = next((role for role in ("admin", "operator", "viewer") if role in granted), None)
        if role is None:
            raise ValueError("No mapped OIDC role")
        return f"oidc/{claims['sub']}", role

    @staticmethod
    def client():
        return httpx.AsyncClient(timeout=8, follow_redirects=False)
