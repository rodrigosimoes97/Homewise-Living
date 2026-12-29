from __future__ import annotations

import base64
import html
import json
import os
import secrets
import webbrowser
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import requests

OAUTH_AUTHORIZE_URL = "https://www.pinterest.com/oauth/"
PROD_API_BASE = "https://api.pinterest.com/v5"
SANDBOX_API_BASE = "https://api-sandbox.pinterest.com/v5"
DEFAULT_SCOPES = "user_accounts:read,boards:read,boards:write,pins:read,pins:write"
DEFAULT_PORT = 8765
DEFAULT_TOKEN_FILE = ".pinterest_oauth_token.json"
DEFAULT_SITE_BASE = "https://homewise-living.pages.dev"


def api_base_for_env(env_name: str) -> str:
    return PROD_API_BASE if (env_name or "").strip().lower() in {"prod", "production"} else SANDBOX_API_BASE


def load_dotenv_file(dotenv_path: Path) -> None:
    """Carrega variáveis simples KEY=VALUE de um .env local sem sobrescrever o ambiente."""
    if not dotenv_path.exists():
        return
    for raw_line in dotenv_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


@dataclass
class StudioConfig:
    app_id: str
    app_secret: str
    redirect_uri: str
    env: str = "sandbox"
    port: int = DEFAULT_PORT
    scopes: str = DEFAULT_SCOPES
    token_path: Path = field(default_factory=lambda: Path(DEFAULT_TOKEN_FILE))
    repo_root: Path = field(default_factory=lambda: Path(__file__).resolve().parents[2])
    base_url: str = DEFAULT_SITE_BASE

    @property
    def api_base(self) -> str:
        return api_base_for_env(self.env)

    @property
    def is_production(self) -> bool:
        return self.api_base == PROD_API_BASE

    @property
    def has_credentials(self) -> bool:
        return bool(self.app_id and self.app_secret)


def load_studio_config(repo_root: Path | None = None) -> StudioConfig:
    root = repo_root or Path(__file__).resolve().parents[2]
    load_dotenv_file(root / ".env")
    port = int((os.getenv("PINTEREST_STUDIO_PORT") or str(DEFAULT_PORT)).strip())
    env_name = (os.getenv("PINTEREST_ENV") or "sandbox").strip().lower()
    if env_name not in {"sandbox", "production", "prod"}:
        env_name = "sandbox"
    return StudioConfig(
        app_id=(os.getenv("PINTEREST_APP_ID") or os.getenv("PINTEREST_CLIENT_ID") or "").strip(),
        app_secret=(os.getenv("PINTEREST_APP_SECRET") or os.getenv("PINTEREST_CLIENT_SECRET") or "").strip(),
        redirect_uri=(os.getenv("PINTEREST_REDIRECT_URI") or f"http://localhost:{port}/callback").strip(),
        env="production" if env_name in {"prod", "production"} else "sandbox",
        port=port,
        scopes=(os.getenv("PINTEREST_SCOPES") or DEFAULT_SCOPES).strip(),
        token_path=root / DEFAULT_TOKEN_FILE,
        repo_root=root,
        base_url=(os.getenv("BASE_URL") or DEFAULT_SITE_BASE).strip().rstrip("/"),
    )


def build_authorization_url(config: StudioConfig, state: str) -> str:
    params = {
        "client_id": config.app_id,
        "redirect_uri": config.redirect_uri,
        "response_type": "code",
        "scope": config.scopes,
        "state": state,
    }
    return f"{OAUTH_AUTHORIZE_URL}?{urlencode(params)}"


def _basic_auth_header(app_id: str, app_secret: str) -> str:
    raw = f"{app_id}:{app_secret}".encode("utf-8")
    return "Basic " + base64.b64encode(raw).decode("ascii")


def exchange_code_for_token(
    config: StudioConfig,
    code: str,
    http_post: Any = requests.post,
) -> tuple[bool, dict[str, Any]]:
    url = f"{config.api_base}/oauth/token"
    headers = {
        "Authorization": _basic_auth_header(config.app_id, config.app_secret),
        "Content-Type": "application/x-www-form-urlencoded",
    }
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": config.redirect_uri,
    }
    try:
        resp = http_post(url, headers=headers, data=data, timeout=30)
    except requests.RequestException as exc:
        return False, {"error": f"{type(exc).__name__}: {exc}", "status": 0}

    try:
        payload = resp.json()
    except ValueError:
        payload = {"raw": resp.text[:400]}

    if resp.status_code in {200, 201} and payload.get("access_token"):
        return True, payload
    return False, {"status": resp.status_code, "error": payload}


def _api_request(
    method: str,
    url: str,
    access_token: str,
    *,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
    http_request: Any = requests.request,
) -> tuple[bool, int, dict[str, Any]]:
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }
    try:
        resp = http_request(
            method,
            url,
            headers=headers,
            params=params,
            json=json_body,
            timeout=30,
        )
    except requests.RequestException as exc:
        return False, 0, {"error": f"{type(exc).__name__}: {exc}"}

    try:
        payload = resp.json()
    except ValueError:
        payload = {"raw": resp.text[:500]}
    return (200 <= resp.status_code < 300), resp.status_code, payload


def fetch_user_account(
    config: StudioConfig,
    access_token: str,
    http_request: Any = requests.request,
) -> tuple[bool, int, dict[str, Any]]:
    return _api_request("GET", f"{config.api_base}/user_account", access_token, http_request=http_request)


def fetch_trends(
    config: StudioConfig,
    access_token: str,
    *,
    region: str = "US",
    trend_type: str = "growing",
    limit: int = 20,
    interests: str = "",
    http_request: Any = requests.request,
) -> tuple[bool, int, dict[str, Any]]:
    allowed_types = {"growing", "monthly", "yearly", "seasonal"}
    safe_type = trend_type if trend_type in allowed_types else "growing"
    safe_region = (region or "US").strip().upper()
    params: dict[str, Any] = {"limit": max(1, min(int(limit), 50))}
    if interests.strip():
        params["interests"] = interests.strip()
    url = f"{config.api_base}/trends/keywords/{safe_region}/top/{safe_type}"
    return _api_request("GET", url, access_token, params=params, http_request=http_request)


def fetch_boards(
    config: StudioConfig,
    access_token: str,
    page_size: int = 50,
    http_request: Any = requests.request,
) -> tuple[bool, int, dict[str, Any]]:
    return _api_request(
        "GET",
        f"{config.api_base}/boards",
        access_token,
        params={"page_size": max(1, min(int(page_size), 100))},
        http_request=http_request,
    )


def create_board(
    config: StudioConfig,
    access_token: str,
    *,
    name: str,
    description: str = "",
    privacy: str = "PUBLIC",
    http_request: Any = requests.request,
) -> tuple[bool, int, dict[str, Any]]:
    body = {
        "name": name.strip()[:50],
        "description": description.strip()[:500],
        "privacy": privacy if privacy in {"PUBLIC", "SECRET", "PROTECTED"} else "PUBLIC",
    }
    return _api_request("POST", f"{config.api_base}/boards", access_token, json_body=body, http_request=http_request)


def create_pin_v5(
    config: StudioConfig,
    access_token: str,
    *,
    board_id: str,
    title: str,
    description: str,
    link: str,
    image_url: str,
    alt_text: str = "",
    http_request: Any = requests.request,
) -> tuple[bool, int, dict[str, Any]]:
    body = {
        "board_id": board_id.strip(),
        "title": title.strip()[:100],
        "description": description.strip()[:500],
        "link": link.strip(),
        "alt_text": (alt_text or title).strip()[:500],
        "media_source": {
            "source_type": "image_url",
            "url": image_url.strip(),
        },
    }
    return _api_request("POST", f"{config.api_base}/pins", access_token, json_body=body, http_request=http_request)


def load_sample_pins(repo_root: Path, limit: int = 12) -> list[dict[str, str]]:
    """Carrega Pins reais já gerados em generated/pinterest/*_pins.csv para pré-preencher o demo."""
    import csv

    pins_dir = repo_root / "generated" / "pinterest"
    if not pins_dir.exists():
        return []
    samples: list[dict[str, str]] = []
    for csv_path in sorted(pins_dir.glob("*_pins.csv"), reverse=True):
        try:
            with csv_path.open("r", newline="", encoding="utf-8") as handle:
                for row in csv.DictReader(handle):
                    title = (row.get("Title") or "").strip()
                    media = (row.get("Media URL") or "").strip()
                    link = (row.get("Link") or "").strip()
                    if not title or not media or not link:
                        continue
                    samples.append({
                        "title": title,
                        "description": (row.get("Description") or "").strip(),
                        "link": link,
                        "image_url": media,
                        "board": (row.get("Pinterest board") or "").strip(),
                    })
                    if len(samples) >= limit:
                        return samples
        except OSError:
            continue
    return samples


class StudioState:
    def __init__(self, config: StudioConfig) -> None:
        self.config = config
        self.pending_state: str = ""
        self.access_token: str = ""
        self.token_meta: dict[str, Any] = {}
        self.account: dict[str, Any] = {}
        self.boards: list[dict[str, Any]] = []
        self.trends: list[dict[str, Any]] = []
        self.last_trends_meta: str = ""
        self.last_pin_result: dict[str, Any] | None = None
        self.flash_message: str = ""
        self.flash_kind: str = "info"
        self.samples: list[dict[str, str]] = load_sample_pins(config.repo_root)
        self._load_saved_token()

    def _load_saved_token(self) -> None:
        path = self.config.token_path
        if not path.exists():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if isinstance(data, dict) and data.get("access_token") and data.get("env") == self.config.env:
            self.access_token = str(data["access_token"])
            self.token_meta = {
                "scope": data.get("scope", ""),
                "token_type": data.get("token_type", "bearer"),
                "expires_in": data.get("expires_in"),
            }
            ok, _, acc = fetch_user_account(self.config, self.access_token)
            if ok:
                self.account = acc
                b_ok, _, b_data = fetch_boards(self.config, self.access_token)
                if b_ok:
                    self.boards = list(b_data.get("items") or [])

    def save_token(self, payload: dict[str, Any]) -> None:
        self.access_token = str(payload.get("access_token") or "")
        self.token_meta = {
            "scope": payload.get("scope", ""),
            "token_type": payload.get("token_type", "bearer"),
            "expires_in": payload.get("expires_in"),
        }
        stored = {
            "env": self.config.env,
            "access_token": self.access_token,
            "refresh_token": payload.get("refresh_token", ""),
            "scope": payload.get("scope", ""),
            "token_type": payload.get("token_type", "bearer"),
            "expires_in": payload.get("expires_in"),
        }
        self.config.token_path.write_text(json.dumps(stored, indent=2), encoding="utf-8")

    def clear_session(self) -> None:
        self.access_token = ""
        self.token_meta = {}
        self.account = {}
        self.boards = []
        self.trends = []
        self.last_pin_result = None
        if self.config.token_path.exists():
            try:
                self.config.token_path.unlink()
            except OSError:
                pass

    def set_flash(self, message: str, kind: str = "info") -> None:
        self.flash_message = message
        self.flash_kind = kind

    def pop_flash(self) -> tuple[str, str]:
        msg, kind = self.flash_message, self.flash_kind
        self.flash_message, self.flash_kind = "", "info"
        return msg, kind


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def render_studio_html(state: StudioState) -> str:
    cfg = state.config
    flash_msg, flash_kind = state.pop_flash()
    env_label = "PRODUCTION" if cfg.is_production else "SANDBOX (TRIAL)"
    env_cls = "badge-prod" if cfg.is_production else "badge-sandbox"

    flash_html = (
        f"<div class='flash flash-{_esc(flash_kind)}'>{_esc(flash_msg)}</div>"
        if flash_msg
        else ""
    )

    if not cfg.has_credentials:
        auth_block = (
            "<div class='callout warn'>"
            "<strong>Missing App Credentials.</strong> Set <code>PINTEREST_APP_ID</code> and "
            "<code>PINTEREST_APP_SECRET</code> in your <code>.env</code> file or shell environment, then restart this utility."
            "</div>"
        )
    elif not state.access_token:
        auth_block = (
            "<p class='muted'>Click below to start the official Pinterest OAuth 2.0 consent flow. "
            f"Redirect URI: <code>{_esc(cfg.redirect_uri)}</code></p>"
            f"<p class='muted'>Scopes requested: <code>{_esc(cfg.scopes)}</code></p>"
            "<a class='btn btn-primary' href='/connect'>Connect with Pinterest →</a>"
        )
    else:
        username = state.account.get("username") or "connected-account"
        acct_type = state.account.get("account_type") or "BUSINESS"
        scope_display = state.token_meta.get("scope") or cfg.scopes
        auth_block = (
            "<div class='connected-row'>"
            "<div>"
            f"<div class='status-ok'>● Connected via OAuth 2.0</div>"
            f"<div class='acct-name'>@{_esc(username)} <span class='pill'>{_esc(acct_type)}</span></div>"
            f"<div class='muted small'>Granted scopes: <code>{_esc(scope_display)}</code> · Token stored locally (hidden)</div>"
            "</div>"
            "<div class='btn-group'>"
            "<form method='post' action='/refresh-account'><button class='btn btn-secondary' type='submit'>Refresh Profile &amp; Boards</button></form>"
            "<form method='post' action='/disconnect'><button class='btn btn-ghost' type='submit'>Disconnect</button></form>"
            "</div>"
            "</div>"
        )

    # Trends section
    trends_rows = ""
    for i, item in enumerate(state.trends, 1):
        kw = str(item.get("keyword") or "")
        wow = item.get("pct_growth_wow")
        mom = item.get("pct_growth_mom")
        yoy = item.get("pct_growth_yoy")
        trends_rows += (
            "<tr>"
            f"<td>{i}</td>"
            f"<td><strong>{_esc(kw)}</strong></td>"
            f"<td>{_esc(wow if wow is not None else '—')}%</td>"
            f"<td>{_esc(mom if mom is not None else '—')}%</td>"
            f"<td>{_esc(yoy if yoy is not None else '—')}%</td>"
            "</tr>"
        )
    trends_table = (
        f"<p class='muted small'>{_esc(state.last_trends_meta)}</p>"
        "<div class='table-wrap'><table><thead><tr><th>#</th><th>Keyword</th><th>WoW</th><th>MoM</th><th>YoY</th></tr></thead>"
        f"<tbody>{trends_rows}</tbody></table></div>"
        if trends_rows
        else "<p class='muted small'>No trends loaded yet. Connect your account and run a query.</p>"
    )

    # Boards dropdown
    board_options = "".join(
        f"<option value='{_esc(b.get('id'))}'>{_esc(b.get('name'))} ({_esc(b.get('privacy', 'PUBLIC'))})</option>"
        for b in state.boards
        if b.get("id")
    )
    if not board_options:
        board_options = "<option value=''>No boards loaded — load or create a board below</option>"

    # Sample pins JSON for quick prefill
    samples_options = "".join(
        f"<option value='{idx}'>{_esc(s['title'][:75])}</option>"
        for idx, s in enumerate(state.samples)
    )
    samples_json = json.dumps(state.samples).replace("</", "<\\/")

    default_sample = state.samples[0] if state.samples else {
        "title": "5 Smart Home Organization Ideas",
        "description": "Practical organization tips from Homewise Living. Tap to read the full guide and save!",
        "link": f"{cfg.base_url}/",
        "image_url": "",
    }

    pin_result_html = ""
    if state.last_pin_result:
        pr = state.last_pin_result
        pin_id = pr.get("id") or ""
        pin_url = f"https://www.pinterest.com/pin/{pin_id}/" if pin_id else ""
        pin_link_html = (
            f" · <a href='{_esc(pin_url)}' target='_blank' rel='noopener noreferrer'>Open Pin on Pinterest ↗</a>"
            if pin_url and cfg.is_production
            else (f" · Sandbox Pin ID: <code>{_esc(pin_id)}</code> (visible only in your account)" if pin_id else "")
        )
        cls = "ok" if pr.get("ok") else "err"
        pin_result_html = (
            f"<div class='callout {cls}'>"
            f"<strong>POST /v5/pins → HTTP {_esc(pr.get('status'))}</strong>{pin_link_html}"
            f"<pre>{_esc(json.dumps(pr.get('payload'), indent=2, ensure_ascii=False))}</pre>"
            "</div>"
        )

    disabled_attr = "" if state.access_token else " disabled"

    return f"""<!doctype html>
<html lang='en'>
<head>
<meta charset='utf-8'>
<meta name='viewport' content='width=device-width, initial-scale=1'>
<title>Homewise Living — Pinterest API v5 Studio</title>
<style>
  :root {{
    --bg: #F4F4F0; --card: #FFFFFF; --ink: #1A1A18; --muted: #6C6C64;
    --line: #DFDFD7; --forest: #2A4033; --ok: #1D6F42; --err: #A12622;
    --warn-bg: #FBF4E4; --warn-line: #D4A44A;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: var(--bg); color: var(--ink); line-height: 1.5; }}
  .wrap {{ max-width: 980px; margin: 0 auto; padding: 28px 20px 60px; }}
  header {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; border-bottom: 1px solid var(--line); padding-bottom: 18px; margin-bottom: 24px; }}
  h1 {{ margin: 0; font-size: 24px; letter-spacing: -0.02em; }}
  h2 {{ margin: 0 0 10px; font-size: 18px; }}
  h3 {{ margin: 18px 0 8px; font-size: 14px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); }}
  .badge {{ font-size: 11px; font-weight: 700; letter-spacing: 0.1em; padding: 5px 10px; border-radius: 4px; color: #FFF; }}
  .badge-sandbox {{ background: #9A6B2F; }}
  .badge-prod {{ background: var(--forest); }}
  .card {{ background: var(--card); border: 1px solid var(--line); border-radius: 6px; padding: 22px 24px; margin-bottom: 20px; }}
  .step {{ font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.12em; color: var(--muted); margin-bottom: 6px; }}
  .muted {{ color: var(--muted); margin: 4px 0 12px; }}
  .small {{ font-size: 12.5px; }}
  code {{ background: #EEEEE9; padding: 2px 5px; border-radius: 3px; font-size: 12.5px; }}
  .btn {{ display: inline-block; border: 1px solid transparent; border-radius: 4px; padding: 9px 16px; font-size: 13px; font-weight: 600; cursor: pointer; text-decoration: none; }}
  .btn:disabled {{ opacity: 0.45; cursor: not-allowed; }}
  .btn-primary {{ background: var(--forest); color: #FFF; }}
  .btn-secondary {{ background: #FFF; color: var(--ink); border-color: var(--line); }}
  .btn-ghost {{ background: transparent; color: var(--err); border-color: #E2C6C5; }}
  .btn-group {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
  .connected-row {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 14px; }}
  .status-ok {{ color: var(--ok); font-weight: 700; font-size: 13px; }}
  .acct-name {{ font-size: 18px; font-weight: 700; margin: 4px 0; }}
  .pill {{ font-size: 10px; background: #EAEAE4; padding: 2px 6px; border-radius: 3px; vertical-align: middle; margin-left: 6px; }}
  .flash {{ padding: 12px 16px; border-radius: 4px; margin-bottom: 18px; font-size: 13.5px; border: 1px solid var(--line); background: #FFF; }}
  .flash-ok {{ border-color: #A8D5B9; background: #EDF8F1; color: var(--ok); }}
  .flash-err {{ border-color: #E3B5B3; background: #FDF0F0; color: var(--err); }}
  .callout {{ padding: 14px 16px; border-radius: 4px; margin-top: 14px; font-size: 13px; }}
  .callout.warn {{ background: var(--warn-bg); border: 1px solid var(--warn-line); }}
  .callout.ok {{ background: #EDF8F1; border: 1px solid #A8D5B9; }}
  .callout.err {{ background: #FDF0F0; border: 1px solid #E3B5B3; }}
  pre {{ margin: 10px 0 0; font-size: 12px; overflow-x: auto; background: rgba(255,255,255,0.7); padding: 10px; border-radius: 4px; }}
  .row {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin-bottom: 12px; }}
  label {{ display: block; font-size: 12px; font-weight: 600; color: var(--muted); margin-bottom: 4px; }}
  input, select, textarea {{ width: 100%; padding: 8px 10px; border: 1px solid #CFCFC6; border-radius: 4px; font: inherit; font-size: 13.5px; background: #FFF; }}
  textarea {{ min-height: 76px; resize: vertical; }}
  .table-wrap {{ overflow-x: auto; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13.5px; }}
  th, td {{ text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--line); }}
  th {{ font-size: 11px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); }}
  .inline-form {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: end; margin-bottom: 14px; }}
  .inline-form > div {{ flex: 1; min-width: 180px; }}
  footer {{ margin-top: 24px; font-size: 12px; color: var(--muted); display: flex; flex-wrap: wrap; gap: 14px; }}
  footer a {{ color: var(--ink); }}
</style>
</head>
<body>
<div class='wrap'>
  <header>
    <div>
      <h1>Homewise Living · Pinterest API v5 Studio</h1>
      <div class='muted small'>Local OAuth 2.0 demo for Trends research &amp; editorial Pin publishing · Endpoint: <code>{_esc(cfg.api_base)}</code></div>
    </div>
    <span class='badge {env_cls}'>{_esc(env_label)}</span>
  </header>

  {flash_html}

  <section class='card'>
    <div class='step'>Step 1 · OAuth 2.0 Authorization</div>
    <h2>Connect Pinterest Account</h2>
    {auth_block}
  </section>

  <section class='card'>
    <div class='step'>Step 2 · Trends Research</div>
    <h2>Pinterest Top Trending Keywords</h2>
    <p class='muted small'>Calls <code>GET /v5/trends/keywords/{{region}}/top/{{trend_type}}</code> using scope <code>user_accounts:read</code>.</p>
    <form method='post' action='/trends' class='row'>
      <div>
        <label for='region'>Region</label>
        <select id='region' name='region'>
          <option value='US' selected>US — United States</option>
          <option value='BR'>BR — Brazil</option>
          <option value='CA'>CA — Canada</option>
          <option value='GB+IE'>GB+IE — UK &amp; Ireland</option>
        </select>
      </div>
      <div>
        <label for='trend_type'>Trend Type</label>
        <select id='trend_type' name='trend_type'>
          <option value='growing' selected>growing</option>
          <option value='monthly'>monthly</option>
          <option value='yearly'>yearly</option>
          <option value='seasonal'>seasonal</option>
        </select>
      </div>
      <div>
        <label for='interests'>Interest filter (optional)</label>
        <input id='interests' name='interests' placeholder='e.g. home_decor'>
      </div>
      <div>
        <label for='limit'>Limit</label>
        <input id='limit' name='limit' type='number' min='1' max='50' value='10'>
      </div>
      <div style='display:flex;align-items:end'>
        <button class='btn btn-primary' type='submit'{disabled_attr}>Load Trends</button>
      </div>
    </form>
    {trends_table}
  </section>

  <section class='card'>
    <div class='step'>Step 3 · Boards &amp; Pin Publishing</div>
    <h2>Create a Pin via API v5</h2>
    <p class='muted small'>Calls <code>GET /v5/boards</code>, <code>POST /v5/boards</code>, and <code>POST /v5/pins</code>. In Sandbox mode, created Pins are visible only to your account.</p>

    <h3>Quick Create Board (optional for Sandbox)</h3>
    <form method='post' action='/create-board' class='inline-form'>
      <div>
        <label for='board_name'>Board name</label>
        <input id='board_name' name='board_name' value='Homewise Living Sandbox' maxlength='50' required>
      </div>
      <div>
        <label for='board_privacy'>Privacy</label>
        <select id='board_privacy' name='board_privacy'>
          <option value='PUBLIC' selected>PUBLIC</option>
          <option value='SECRET'>SECRET</option>
        </select>
      </div>
      <button class='btn btn-secondary' type='submit'{disabled_attr}>Create Board</button>
    </form>

    <h3>Publish Pin</h3>
    <div class='row'>
      <div>
        <label for='sample_picker'>Prefill from Homewise Living Pin CSV</label>
        <select id='sample_picker'>
          <option value=''>— Choose an existing article pin —</option>
          {samples_options}
        </select>
      </div>
    </div>

    <form method='post' action='/create-pin'>
      <div class='row'>
        <div>
          <label for='board_id'>Target Board</label>
          <select id='board_id' name='board_id' required>{board_options}</select>
        </div>
        <div>
          <label for='title'>Pin Title (max 100 chars)</label>
          <input id='title' name='title' maxlength='100' value='{_esc(default_sample["title"])}' required>
        </div>
      </div>
      <div style='margin-bottom:12px'>
        <label for='description'>Description (max 500 chars)</label>
        <textarea id='description' name='description' maxlength='500' required>{_esc(default_sample["description"])}</textarea>
      </div>
      <div class='row'>
        <div>
          <label for='link'>Destination URL (claimed domain)</label>
          <input id='link' name='link' type='url' value='{_esc(default_sample["link"])}' required>
        </div>
        <div>
          <label for='image_url'>Public Image URL (JPEG/PNG)</label>
          <input id='image_url' name='image_url' type='url' value='{_esc(default_sample["image_url"])}' placeholder='https://homewise-living.pages.dev/assets/pins/...' required>
        </div>
      </div>
      <div style='margin-bottom:14px'>
        <label for='alt_text'>Alt Text (optional)</label>
        <input id='alt_text' name='alt_text' maxlength='500' value='{_esc(default_sample["title"])}'>
      </div>
      <button class='btn btn-primary' type='submit'{disabled_attr}>Create Pin via POST /v5/pins</button>
    </form>
    {pin_result_html}
  </section>

  <footer>
    <span>Controller: <strong>Homewise Living</strong></span>
    <a href='{_esc(cfg.base_url)}/privacy-policy' target='_blank' rel='noopener noreferrer'>Privacy Policy</a>
    <a href='{_esc(cfg.base_url)}/terms' target='_blank' rel='noopener noreferrer'>Terms</a>
    <a href='{_esc(cfg.base_url)}/contact' target='_blank' rel='noopener noreferrer'>Contact</a>
  </footer>
</div>
<script>
const SAMPLES = {samples_json};
const picker = document.getElementById('sample_picker');
if (picker) {{
  picker.addEventListener('change', () => {{
    const s = SAMPLES[Number(picker.value)];
    if (!s) return;
    document.getElementById('title').value = s.title || '';
    document.getElementById('description').value = s.description || '';
    document.getElementById('link').value = s.link || '';
    document.getElementById('image_url').value = s.image_url || '';
    document.getElementById('alt_text').value = s.title || '';
  }});
}}
</script>
</body>
</html>"""


def make_handler(state: StudioState):
    class StudioHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            print(f"[Studio] {format % args}")

        def _redirect(self, location: str) -> None:
            self.send_response(302)
            self.send_header("Location", location)
            self.end_headers()

        def _send_html(self, body: str, status: int = 200) -> None:
            data = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _read_form(self) -> dict[str, str]:
            length = int(self.headers.get("Content-Length") or "0")
            raw = self.rfile.read(length).decode("utf-8", errors="ignore")
            parsed = parse_qs(raw, keep_blank_values=True)
            return {k: (v[0] if v else "") for k, v in parsed.items()}

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path == "/":
                self._send_html(render_studio_html(state))
                return

            if parsed.path == "/connect":
                if not state.config.has_credentials:
                    state.set_flash("Configure PINTEREST_APP_ID and PINTEREST_APP_SECRET first.", "err")
                    self._redirect("/")
                    return
                state.pending_state = secrets.token_urlsafe(24)
                auth_url = build_authorization_url(state.config, state.pending_state)
                self._redirect(auth_url)
                return

            if parsed.path == "/callback":
                qs = parse_qs(parsed.query)
                error = (qs.get("error") or [""])[0]
                if error:
                    err_desc = (qs.get("error_description") or [error])[0]
                    state.set_flash(f"Pinterest authorization denied: {err_desc}", "err")
                    self._redirect("/")
                    return
                recv_state = (qs.get("state") or [""])[0]
                if not state.pending_state or not secrets.compare_digest(recv_state, state.pending_state):
                    state.set_flash("Invalid OAuth state (CSRF check failed). Please try connecting again.", "err")
                    self._redirect("/")
                    return
                state.pending_state = ""
                code = (qs.get("code") or [""])[0]
                if not code:
                    state.set_flash("Missing authorization code from Pinterest callback.", "err")
                    self._redirect("/")
                    return

                ok, payload = exchange_code_for_token(state.config, code)
                if not ok:
                    state.set_flash(f"Token exchange failed: {payload}", "err")
                    self._redirect("/")
                    return

                state.save_token(payload)
                acc_ok, acc_status, acc_data = fetch_user_account(state.config, state.access_token)
                if acc_ok:
                    state.account = acc_data
                b_ok, _, b_data = fetch_boards(state.config, state.access_token)
                if b_ok:
                    state.boards = list(b_data.get("items") or [])
                if acc_ok:
                    state.set_flash(
                        f"Connected as @{acc_data.get('username', 'account')} ({state.config.env}).",
                        "ok",
                    )
                else:
                    state.set_flash(f"OAuth token obtained, but GET /user_account returned HTTP {acc_status}.", "err")
                self._redirect("/")
                return

            self._send_html("<h1>404 Not Found</h1>", status=404)

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            form = self._read_form()

            if parsed.path == "/disconnect":
                state.clear_session()
                state.set_flash("Disconnected and local token cleared.", "info")
                self._redirect("/")
                return

            if not state.access_token:
                state.set_flash("Connect your Pinterest account via OAuth first.", "err")
                self._redirect("/")
                return

            if parsed.path == "/refresh-account":
                acc_ok, acc_status, acc_data = fetch_user_account(state.config, state.access_token)
                b_ok, b_status, b_data = fetch_boards(state.config, state.access_token)
                if acc_ok:
                    state.account = acc_data
                if b_ok:
                    state.boards = list(b_data.get("items") or [])
                if acc_ok and b_ok:
                    state.set_flash(f"Profile refreshed. Loaded {len(state.boards)} board(s).", "ok")
                else:
                    state.set_flash(f"Refresh partial/failed (account HTTP {acc_status}, boards HTTP {b_status}).", "err")
                self._redirect("/")
                return

            if parsed.path == "/trends":
                region = form.get("region", "US")
                trend_type = form.get("trend_type", "growing")
                interests = form.get("interests", "")
                try:
                    limit = int(form.get("limit", "10") or "10")
                except ValueError:
                    limit = 10
                ok, status, data = fetch_trends(
                    state.config,
                    state.access_token,
                    region=region,
                    trend_type=trend_type,
                    limit=limit,
                    interests=interests,
                )
                if ok:
                    state.trends = list(data.get("trends") or [])
                    state.last_trends_meta = (
                        f"GET /v5/trends/keywords/{region.upper()}/top/{trend_type} → HTTP {status} "
                        f"({len(state.trends)} keyword(s))"
                    )
                    state.set_flash(f"Loaded {len(state.trends)} trending keywords from Pinterest API.", "ok")
                else:
                    state.trends = []
                    state.last_trends_meta = f"HTTP {status}: {json.dumps(data, ensure_ascii=False)}"
                    state.set_flash(f"Trends request failed (HTTP {status}).", "err")
                self._redirect("/")
                return

            if parsed.path == "/create-board":
                name = form.get("board_name", "").strip()
                privacy = form.get("board_privacy", "PUBLIC").strip().upper()
                ok, status, data = create_board(
                    state.config,
                    state.access_token,
                    name=name,
                    description="Editorial board created via Homewise Living Pinterest API v5 Studio.",
                    privacy=privacy,
                )
                if ok:
                    b_ok, _, b_data = fetch_boards(state.config, state.access_token)
                    if b_ok:
                        state.boards = list(b_data.get("items") or [])
                    state.set_flash(f"Board '{data.get('name', name)}' created (HTTP {status}).", "ok")
                else:
                    state.set_flash(f"Board creation failed (HTTP {status}): {data}", "err")
                self._redirect("/")
                return

            if parsed.path == "/create-pin":
                board_id = form.get("board_id", "").strip()
                title = form.get("title", "").strip()
                description = form.get("description", "").strip()
                link = form.get("link", "").strip()
                image_url = form.get("image_url", "").strip()
                alt_text = form.get("alt_text", "").strip()
                if not board_id:
                    state.set_flash("Select or create a target board first.", "err")
                    self._redirect("/")
                    return
                ok, status, data = create_pin_v5(
                    state.config,
                    state.access_token,
                    board_id=board_id,
                    title=title,
                    description=description,
                    link=link,
                    image_url=image_url,
                    alt_text=alt_text,
                )
                state.last_pin_result = {
                    "ok": ok,
                    "status": status,
                    "id": data.get("id", "") if isinstance(data, dict) else "",
                    "payload": data,
                }
                if ok:
                    state.set_flash(f"Pin created successfully via POST /v5/pins (HTTP {status})!", "ok")
                else:
                    state.set_flash(f"Pin creation failed (HTTP {status}). See details below.", "err")
                self._redirect("/")
                return

            self._send_html("<h1>404 Not Found</h1>", status=404)

    return StudioHandler


def main() -> None:
    config = load_studio_config()
    state = StudioState(config)
    url = f"http://localhost:{config.port}/"
    print("===========================================================")
    print(" Homewise Living — Pinterest API v5 OAuth Studio")
    print(f" Environment : {config.env.upper()} ({config.api_base})")
    print(f" Local URL   : {url}")
    print(f" Redirect URI: {config.redirect_uri}")
    print(f" Scopes      : {config.scopes}")
    print(f" Credentials : {'OK' if config.has_credentials else 'MISSING (set PINTEREST_APP_ID & PINTEREST_APP_SECRET)'}")
    print(" Press Ctrl+C to stop.")
    print("===========================================================")
    server = ThreadingHTTPServer(("127.0.0.1", config.port), make_handler(state))
    if os.getenv("PINTEREST_NO_BROWSER", "0") != "1":
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down studio server.")
        server.server_close()


if __name__ == "__main__":
    main()
