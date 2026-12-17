import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
import unittest
from urllib.parse import parse_qs, urlsplit


@unittest.skipUnless(all(importlib.util.find_spec(name) for name in ("jwt", "httpx", "cryptography")),
                     "OIDC dependencies unavailable")
class OidcTest(unittest.IsolatedAsyncioTestCase):
    async def test_claim_mapping_transaction_binding_and_replay(self):
        from cryptography.hazmat.primitives.asymmetric import rsa
        from jwt.algorithms import RSAAlgorithm
        import httpx
        import jwt

        from home_display.oidc import OIDC

        issuer = "https://identity.example.invalid"
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public = RSAAlgorithm.to_jwk(key.public_key(), as_dict=True) | {"kid": "test"}
        group = ["operators"]
        claims = {}

        def provider(request):
            if request.url.path == "/.well-known/openid-configuration":
                return httpx.Response(200, json={
                    "issuer": issuer, "authorization_endpoint": f"{issuer}/authorize",
                    "token_endpoint": f"{issuer}/token", "jwks_uri": f"{issuer}/keys",
                })
            if request.url.path == "/keys":
                return httpx.Response(200, json={"keys": [public]})
            if request.url.path == "/token":
                self.assertIn("code_verifier", parse_qs(request.content.decode()))
                encoded = jwt.encode(claims | {"groups": group}, key, algorithm="RS256", headers={"kid": "test"})
                return httpx.Response(200, json={"id_token": encoded})
            return httpx.Response(404)

        with TemporaryDirectory() as directory:
            file = Path(directory) / "oidc.json"
            file.write_text(json.dumps({
                "issuer": issuer, "client_id": "display", "client_secret": "test-secret",
                "redirect_uri": "https://display.example.invalid/v1/oidc/callback",
                "roles": {"operators": "operator"},
            }))
            file.chmod(0o600)
            flow = OIDC(file)
            async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as client:
                url, binding = await flow.begin(client)
                query = parse_qs(urlsplit(url).query)
                state = query["state"][0]
                claims.update(iss=issuer, aud="display", sub="user", exp=int(time())+60,
                              iat=int(time()), nonce=query["nonce"][0])
                self.assertEqual(query["code_challenge_method"], ["S256"])
                with self.assertRaises(ValueError):
                    await flow.complete(client, state, "code", "wrong cookie")
                self.assertEqual(await flow.complete(client, state, "code", binding),
                                 ("oidc/user", "operator"))
                with self.assertRaises(ValueError):
                    await flow.complete(client, state, "code", binding)
                url, binding = await flow.begin(client)
                query = parse_qs(urlsplit(url).query)
                claims["nonce"] = query["nonce"][0]
                group.clear()
                with self.assertRaisesRegex(ValueError, "No mapped"):
                    await flow.complete(client, query["state"][0], "code", binding)
