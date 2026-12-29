from __future__ import annotations

import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock
from urllib.parse import parse_qs, urlparse

from src.app.pinterest_oauth_studio import (
    PROD_API_BASE,
    SANDBOX_API_BASE,
    StudioConfig,
    StudioState,
    api_base_for_env,
    build_authorization_url,
    create_board,
    create_pin_v5,
    exchange_code_for_token,
    fetch_trends,
    render_studio_html,
)


class TestPinterestOAuthStudio(unittest.TestCase):
    def _make_config(self, td: str, env: str = "sandbox") -> StudioConfig:
        return StudioConfig(
            app_id="123456",
            app_secret="super-secret-xyz",
            redirect_uri="http://localhost:8765/callback",
            env=env,
            token_path=Path(td) / ".pinterest_oauth_token.json",
            repo_root=Path(td),
        )

    def test_api_base_and_authorization_url(self) -> None:
        self.assertEqual(api_base_for_env("sandbox"), SANDBOX_API_BASE)
        self.assertEqual(api_base_for_env("production"), PROD_API_BASE)
        with tempfile.TemporaryDirectory() as td:
            cfg = self._make_config(td, "sandbox")
            url = build_authorization_url(cfg, state="csrf-token-123")
            parsed = urlparse(url)
            qs = parse_qs(parsed.query)
            self.assertEqual(parsed.netloc, "www.pinterest.com")
            self.assertEqual(parsed.path, "/oauth/")
            self.assertEqual(qs["client_id"], ["123456"])
            self.assertEqual(qs["redirect_uri"], ["http://localhost:8765/callback"])
            self.assertEqual(qs["response_type"], ["code"])
            self.assertEqual(qs["state"], ["csrf-token-123"])
            self.assertIn("user_accounts:read", qs["scope"][0])
            self.assertIn("pins:write", qs["scope"][0])

    def test_exchange_code_uses_basic_auth_and_sandbox_host(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = self._make_config(td, "sandbox")
            fake_resp = MagicMock()
            fake_resp.status_code = 200
            fake_resp.json.return_value = {"access_token": "tok_abc", "token_type": "bearer", "scope": "pins:write"}
            fake_post = MagicMock(return_value=fake_resp)

            ok, payload = exchange_code_for_token(cfg, "auth_code_99", http_post=fake_post)
            self.assertTrue(ok)
            self.assertEqual(payload["access_token"], "tok_abc")

            called_url = fake_post.call_args.args[0]
            called_headers = fake_post.call_args.kwargs["headers"]
            called_data = fake_post.call_args.kwargs["data"]
            expected_basic = "Basic " + base64.b64encode(b"123456:super-secret-xyz").decode("ascii")
            self.assertEqual(called_url, f"{SANDBOX_API_BASE}/oauth/token")
            self.assertEqual(called_headers["Authorization"], expected_basic)
            self.assertEqual(called_data["grant_type"], "authorization_code")
            self.assertEqual(called_data["code"], "auth_code_99")

    def test_trends_board_and_pin_requests(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = self._make_config(td, "sandbox")
            fake_resp = MagicMock()
            fake_resp.status_code = 200
            fake_resp.json.return_value = {"trends": [{"keyword": "organic decor", "pct_growth_wow": 42}]}
            fake_req = MagicMock(return_value=fake_resp)

            ok, status, data = fetch_trends(
                cfg,
                "tok_abc",
                region="US",
                trend_type="growing",
                limit=10,
                interests="home_decor",
                http_request=fake_req,
            )
            self.assertTrue(ok)
            self.assertEqual(status, 200)
            self.assertEqual(data["trends"][0]["keyword"], "organic decor")
            self.assertIn("/trends/keywords/US/top/growing", fake_req.call_args.args[1])

            fake_resp.json.return_value = {"id": "board-1", "name": "Test Board"}
            b_ok, _, _ = create_board(cfg, "tok_abc", name="Test Board", http_request=fake_req)
            self.assertTrue(b_ok)
            self.assertEqual(fake_req.call_args.args[1], f"{SANDBOX_API_BASE}/boards")

            fake_resp.json.return_value = {"id": "pin-1"}
            p_ok, _, _ = create_pin_v5(
                cfg,
                "tok_abc",
                board_id="board-1",
                title="Closet Tips",
                description="Save these tips!",
                link="https://homewise-living.pages.dev/closet",
                image_url="https://homewise-living.pages.dev/assets/pins/sample.jpeg",
                http_request=fake_req,
            )
            self.assertTrue(p_ok)
            pin_body = fake_req.call_args.kwargs["json"]
            self.assertEqual(pin_body["media_source"]["source_type"], "image_url")
            self.assertEqual(pin_body["board_id"], "board-1")

    def test_rendered_html_never_leaks_secrets_or_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = self._make_config(td, "sandbox")
            state = StudioState(cfg)
            state.access_token = "pina_ULTRA_SECRET_TOKEN_VALUE"
            state.account = {"username": "homewise_living", "account_type": "BUSINESS"}
            html = render_studio_html(state)
            self.assertIn("@homewise_living", html)
            self.assertIn("SANDBOX (TRIAL)", html)
            self.assertNotIn("pina_ULTRA_SECRET_TOKEN_VALUE", html)
            self.assertNotIn("super-secret-xyz", html)


if __name__ == "__main__":
    unittest.main()
