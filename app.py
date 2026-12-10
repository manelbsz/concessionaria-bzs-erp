# app.py
"""Ponto de entrada do Concessionária BzS ERP (Python + Streamlit + Supabase).

Responsabilidades:
1. Configurar a página e o cabeçalho da aplicação;
2. Bloquear TODAS as telas atrás da autenticação Google OAuth (`require_auth`);
3. Montar a navegação multi-página (`st.navigation`) para os módulos do ERP.
"""

from __future__ import annotations

import streamlit as st

st.set_page_config(
    page_title="Concessionária BzS ERP",
    page_icon=":material/directions_car:",
    layout="wide",
    initial_sidebar_state="expanded",
)

from core.auth import AuthUser, logout, require_auth  # noqa: E402
from pages import aquisicoes, cadastros, comercial, dashboard, financeiro, patio  # noqa: E402


def _render_sidebar_user(user: AuthUser) -> None:
    with st.sidebar:
        st.markdown("### Concessionária BzS")
        st.caption("ERP / DMS · UFAPE (1ª VA)")
        st.divider()

        col_img, col_info = st.columns([1, 3])
        with col_img:
            if user.picture:
                st.image(user.picture, width=42)
            else:
                st.markdown("**:material/account_circle:**")
        with col_info:
            st.markdown(f"**{user.name}**")
            st.caption(user.email)

        if user.provider == "demo":
            st.caption("Sessão em modo avaliação local")
        else:
            st.caption("Autenticado via Google OAuth")

        if st.button("Sair", use_container_width=True, icon=":material/logout:"):
            logout()


def main() -> None:
    # Bloqueio obrigatório: nenhuma tela do ERP é acessível sem autenticação
    user = require_auth()
    _render_sidebar_user(user)

    nav = st.navigation(
        {
            "Visão Executiva": [
                st.Page(lambda: dashboard.render(user), title="Dashboard", icon=":material/dashboard:", url_path="dashboard", default=True),
            ],
            "Operações": [
                st.Page(lambda: cadastros.render(user), title="Cadastros Base", icon=":material/groups:", url_path="cadastros"),
                st.Page(lambda: patio.render(user), title="Pátio & Frota", icon=":material/directions_car:", url_path="patio"),
                st.Page(lambda: aquisicoes.render(user), title="Aquisições (Compras)", icon=":material/shopping_cart:", url_path="aquisicoes"),
                st.Page(lambda: comercial.render(user), title="Comercial (Vendas/Loc.)", icon=":material/handshake:", url_path="comercial"),
            ],
            "Controladoria": [
                st.Page(lambda: financeiro.render(user), title="Financeiro & Auditoria", icon=":material/account_balance_wallet:", url_path="financeiro"),
            ],
        }
    )
    nav.run()


if __name__ == "__main__":
    main()
