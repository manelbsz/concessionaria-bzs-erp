# core/auth.py
"""Camada de autenticação com Google OAuth 2.0 / OpenID Connect.

Implementa o Authorization Code Flow oficial do Google diretamente no servidor
Streamlit (via `st.query_params` + troca server-side em `oauth2.googleapis.com`
+ perfil em `openidconnect.googleapis.com/v1/userinfo`), com proteção CSRF via
`state` assinado por HMAC-SHA256.

Vantagem no Streamlit Community Cloud:
- Não depende de cookies em iframe (`SameSite=Lax`) nem da rota interna
  `/oauth2callback` do Starlette/Authlib, eliminando loops silenciosos de login.
- Bloqueia 100% das telas do ERP até a conclusão do login com Google.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import streamlit as st

_GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
_GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
_GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
_STATE_TTL_SEGUNDOS = 600  # 10 minutos


@dataclass(frozen=True)
class AuthUser:
    name: str
    email: str
    picture: str | None = None
    provider: str = "google"


def _normalizar_redirect_uri(uri: str) -> str:
    """Remove `/oauth2callback` e barra final para retornar à URL raiz do app."""
    limpa = uri.strip().rstrip("/")
    if limpa.endswith("/oauth2callback"):
        limpa = limpa[: -len("/oauth2callback")]
    return limpa.rstrip("/")


def _ler_config_google() -> dict[str, str] | None:
    """Lê `[auth]` e `[auth.google]` de `st.secrets`."""
    try:
        auth_cfg = st.secrets.get("auth", {})
        if not hasattr(auth_cfg, "get"):
            return None
        google_cfg = auth_cfg.get("google", {})
        if not hasattr(google_cfg, "get"):
            google_cfg = {}

        client_id = str(google_cfg.get("client_id") or auth_cfg.get("client_id", "")).strip()
        client_secret = str(google_cfg.get("client_secret") or auth_cfg.get("client_secret", "")).strip()
        redirect_raw = str(auth_cfg.get("redirect_uri", "")).strip()
        cookie_secret = str(auth_cfg.get("cookie_secret", "")).strip() or client_secret

        if (
            not client_id
            or not client_secret
            or not redirect_raw
            or "SEU_CLIENT_ID" in client_id
            or "COLE_AQUI" in client_id
            or "SEU_CLIENT_SECRET" in client_secret
            or "COLE_AQUI" in client_secret
        ):
            return None

        return {
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": _normalizar_redirect_uri(redirect_raw),
            "secret": cookie_secret,
        }
    except Exception:
        return None


def google_oauth_configurado() -> bool:
    return _ler_config_google() is not None


def _gerar_state(secret: str) -> str:
    ts = str(int(time.time()))
    nonce = secrets.token_urlsafe(16)
    payload = f"{ts}.{nonce}"
    sig = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()[:24]
    return f"{payload}.{sig}"


def _validar_state(state: str, secret: str) -> bool:
    partes = state.split(".")
    if len(partes) != 3:
        return False
    ts_str, nonce, sig_recebida = partes
    if not ts_str.isdigit() or not nonce:
        return False
    if abs(time.time() - int(ts_str)) > _STATE_TTL_SEGUNDOS:
        return False
    payload = f"{ts_str}.{nonce}"
    sig_esperada = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()[:24]
    return hmac.compare_digest(sig_recebida, sig_esperada)


def _montar_url_google(cfg: dict[str, str]) -> str:
    state = _gerar_state(cfg["secret"])
    params = {
        "client_id": cfg["client_id"],
        "redirect_uri": cfg["redirect_uri"],
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "access_type": "online",
        "prompt": "select_account",
    }
    return f"{_GOOGLE_AUTH_URL}?{urlencode(params)}"


def _http_json(url: str, *, data: dict[str, str] | None = None, headers: dict[str, str] | None = None) -> dict[str, Any]:
    req_headers = {"Accept": "application/json", **(headers or {})}
    body = None
    if data is not None:
        body = urlencode(data).encode("utf-8")
        req_headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = Request(url, data=body, headers=req_headers, method="POST" if data is not None else "GET")
    try:
        with urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except HTTPError as exc:
        detalhe = ""
        try:
            err_json = json.loads(exc.read().decode("utf-8"))
            detalhe = f"{err_json.get('error', '')}: {err_json.get('error_description', '')}".strip(": ")
        except Exception:
            detalhe = str(exc)
        raise RuntimeError(detalhe or f"HTTP {exc.code}") from exc
    except URLError as exc:
        raise RuntimeError(f"Falha de rede ao contactar o Google: {exc.reason}") from exc


def _trocar_codigo_por_usuario(code: str, cfg: dict[str, str]) -> AuthUser:
    token_data = _http_json(
        _GOOGLE_TOKEN_URL,
        data={
            "code": code,
            "client_id": cfg["client_id"],
            "client_secret": cfg["client_secret"],
            "redirect_uri": cfg["redirect_uri"],
            "grant_type": "authorization_code",
        },
    )
    access_token = token_data.get("access_token")
    if not access_token:
        raise RuntimeError("O Google não retornou um access_token válido.")

    perfil = _http_json(
        _GOOGLE_USERINFO_URL,
        headers={"Authorization": f"Bearer {access_token}"},
    )
    email = str(perfil.get("email") or "").strip().lower()
    if not email:
        raise RuntimeError("Não foi possível obter o e-mail da conta Google.")

    return AuthUser(
        name=str(perfil.get("name") or email.split("@")[0]),
        email=email,
        picture=perfil.get("picture"),
        provider="google",
    )


def _processar_callback_google(cfg: dict[str, str]) -> str | None:
    """Processa `?code=...&state=...` retornado pelo Google OAuth."""
    qp = st.query_params
    if "error" in qp:
        erro = str(qp.get("error"))
        st.query_params.clear()
        return f"Login recusado pelo Google: {erro}"

    if "code" not in qp:
        return None

    code = str(qp.get("code", ""))
    state = str(qp.get("state", ""))
    st.query_params.clear()

    if not _validar_state(state, cfg["secret"]):
        return "Sessão de login expirada ou inválida (state). Tente entrar novamente."

    try:
        user = _trocar_codigo_por_usuario(code, cfg)
    except Exception as exc:
        return f"Erro ao concluir login com o Google: {exc}"

    st.session_state["_erp_google_user"] = {
        "name": user.name,
        "email": user.email,
        "picture": user.picture,
    }
    st.rerun()
    return None


def _permitir_modo_demo() -> bool:
    try:
        app_cfg = st.secrets.get("app", {})
        if hasattr(app_cfg, "get") and "allow_demo_auth" in app_cfg:
            return bool(app_cfg["allow_demo_auth"])
    except Exception:
        pass
    return not google_oauth_configurado()


def get_current_user() -> AuthUser | None:
    """Retorna o usuário autenticado na sessão."""
    g_user = st.session_state.get("_erp_google_user")
    if isinstance(g_user, dict) and g_user.get("email"):
        return AuthUser(
            name=g_user["name"],
            email=g_user["email"],
            picture=g_user.get("picture"),
            provider="google",
        )

    if not google_oauth_configurado():
        demo = st.session_state.get("_erp_demo_user")
        if isinstance(demo, dict) and demo.get("email"):
            return AuthUser(
                name=demo["name"],
                email=demo["email"],
                picture=None,
                provider="demo",
            )
    return None


def logout() -> None:
    """Encerra a sessão autenticada."""
    st.session_state.pop("_erp_google_user", None)
    st.session_state.pop("_erp_demo_user", None)
    st.query_params.clear()
    st.rerun()


def render_login_screen(erro_login: str | None = None) -> None:
    """Renderiza a tela de bloqueio exigindo autenticação com Google."""
    cfg = _ler_config_google()

    _, centro, _ = st.columns([1, 1.4, 1])
    with centro:
        st.markdown(
            """
            <div style="text-align:center; padding: 2rem 0 1rem 0;">
                <div style="display:inline-flex; align-items:center; justify-content:center;
                            width:64px; height:64px; border-radius:18px;
                            background:linear-gradient(135deg,#344D0E,#557A15);
                            color:white; font-size:28px; font-weight:800;
                            box-shadow:0 10px 24px rgba(52,77,14,.28);">
                    BzS
                </div>
                <h1 style="margin:0.8rem 0 0.2rem 0; color:#1e293b;">Concessionária BzS ERP</h1>
                <p style="color:#64748b; margin:0;">
                    Sistema de Gestão Integrado · UFAPE · Sistemas de Informação
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        with st.container(border=True):
            st.subheader("Acesso Restrito")
            st.write("Faça login com sua conta Google para acessar os módulos do ERP.")

            if erro_login:
                st.error(erro_login)

            if cfg is not None:
                auth_url = _montar_url_google(cfg)
                # target="_top" sai do iframe do Streamlit Cloud para abrir o OAuth do Google
                st.markdown(
                    f"""
                    <a href="{auth_url}" target="_top"
                       style="display:flex; align-items:center; justify-content:center; gap:10px;
                              width:100%; padding:0.7rem 1.1rem; border-radius:0.6rem;
                              background:#344D0E; color:#ffffff; font-weight:600; font-size:0.95rem;
                              text-decoration:none; box-shadow:0 4px 14px rgba(52,77,14,.25);">
                        <svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true">
                          <path fill="#FFC107" d="M43.6 20.1H42V20H24v8h11.3C33.6 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 8 3l5.7-5.7C34 6 29.3 4 24 4 13 4 4 13 4 24s9 20 20 20 20-9 20-20c0-1.3-.1-2.7-.4-3.9z"/>
                          <path fill="#FF3D00" d="M6.3 14.7l6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 8 3l5.7-5.7C34 6 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z"/>
                          <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-7.9l-6.5 5C9.5 39.6 16.2 44 24 44z"/>
                          <path fill="#1976D2" d="M43.6 20.1H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.7-.4-3.9z"/>
                        </svg>
                        Entrar com Google
                    </a>
                    """,
                    unsafe_allow_html=True,
                )
            else:
                st.warning(
                    "Google OAuth ainda não configurado em `.streamlit/secrets.toml` "
                    "(seção `[auth.google]`). Consulte o `README.md` para cadastrar seu "
                    "Client ID no Google Cloud Console."
                )
                if _permitir_modo_demo():
                    st.divider()
                    st.caption("Modo de avaliação local (simula a identidade Google para auditoria):")
                    with st.form("form_login_demo"):
                        nome = st.text_input("Nome", value="Avaliador UFAPE")
                        email = st.text_input("E-mail Google", value="avaliador@ufape.edu.br")
                        entrar = st.form_submit_button(
                            "Entrar em Modo Avaliação",
                            type="primary",
                            use_container_width=True,
                        )
                    if entrar:
                        if "@" not in email or len(nome.strip()) < 3:
                            st.error("Informe um nome (mínimo 3 letras) e um e-mail válido.")
                        else:
                            st.session_state["_erp_demo_user"] = {
                                "name": nome.strip(),
                                "email": email.strip().lower(),
                            }
                            st.rerun()


def require_auth() -> AuthUser:
    """Gate obrigatório: processa callback OAuth, exige login e devolve AuthUser."""
    user = get_current_user()
    if user is not None:
        return user

    erro_login = None
    cfg = _ler_config_google()
    if cfg is not None:
        erro_login = _processar_callback_google(cfg)

    render_login_screen(erro_login=erro_login)
    st.stop()
