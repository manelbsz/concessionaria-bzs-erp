# core/auth.py
"""Camada de autenticação com Google OAuth (Streamlit + Authlib).

Bloqueia qualquer tela do ERP até que o usuário faça login:
- Produção / com `[auth.google]` configurado em `st.secrets`: utiliza o fluxo
  OIDC/OAuth2 nativo do Streamlit (`st.login("google")` + `st.user` + `st.logout()`).
- Desenvolvimento sem credenciais OAuth ainda configuradas: exibe aviso claro de
  configuração e permite login de avaliação controlado (caso `allow_demo_auth` não
  esteja desativado), registrando um e-mail na sessão para auditoria das transações.
"""

from __future__ import annotations

from dataclasses import dataclass

import streamlit as st


@dataclass(frozen=True)
class AuthUser:
    name: str
    email: str
    picture: str | None = None
    provider: str = "google"


def google_oauth_configurado() -> bool:
    """Verifica se `[auth.google]` foi configurado em `.streamlit/secrets.toml`."""
    try:
        auth_cfg = st.secrets.get("auth", {})
        google_cfg = auth_cfg.get("google", {}) if hasattr(auth_cfg, "get") else {}
        client_id = str(google_cfg.get("client_id", "")).strip()
        client_secret = str(google_cfg.get("client_secret", "")).strip()
        return (
            bool(client_id)
            and bool(client_secret)
            and "SEU_CLIENT_ID" not in client_id
            and "SEU_CLIENT_SECRET" not in client_secret
        )
    except Exception:
        return False


def _permitir_modo_demo() -> bool:
    try:
        app_cfg = st.secrets.get("app", {})
        if hasattr(app_cfg, "get") and "allow_demo_auth" in app_cfg:
            return bool(app_cfg["allow_demo_auth"])
    except Exception:
        pass
    # Se o Google OAuth ainda não foi configurado, permite modo avaliação local
    return not google_oauth_configurado()


def get_current_user() -> AuthUser | None:
    """Retorna o usuário autenticado (Google OAuth nativo ou sessão de avaliação)."""
    # 1) Google OAuth nativo do Streamlit (>= 1.42 + Authlib)
    if google_oauth_configurado():
        user_obj = getattr(st, "user", None)
        if user_obj is not None and getattr(user_obj, "is_logged_in", False):
            return AuthUser(
                name=str(getattr(user_obj, "name", "") or "Usuário Google"),
                email=str(getattr(user_obj, "email", "") or ""),
                picture=getattr(user_obj, "picture", None),
                provider="google",
            )
        return None

    # 2) Sessão de avaliação local (somente quando Google OAuth não está configurado)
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
    """Encerra a sessão autenticada (Google OAuth ou avaliação)."""
    if google_oauth_configurado() and hasattr(st, "logout"):
        st.logout()
    st.session_state.pop("_erp_demo_user", None)
    st.rerun()


def render_login_screen() -> None:
    """Renderiza a tela de bloqueio de acesso exigindo autenticação."""
    oauth_pronto = google_oauth_configurado()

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

            if oauth_pronto:
                if st.button(
                    "Entrar com Google",
                    type="primary",
                    use_container_width=True,
                    icon=":material/login:",
                ):
                    st.login("google")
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
    """Gate obrigatório: devolve o usuário autenticado ou interrompe a página no login."""
    user = get_current_user()
    if user is None:
        render_login_screen()
        st.stop()
    return user
