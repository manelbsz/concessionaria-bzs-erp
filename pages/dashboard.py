# pages/dashboard.py
"""Visão Geral (Dashboard executivo) do Concessionária BzS ERP."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from core.auth import AuthUser
from core.db import ConfigError, DatabaseError
from core.repositories import (
    listar_auditoria,
    listar_contas,
    listar_operacoes,
    listar_veiculos,
    popular_dados_demonstracao,
    verificar_consistencia,
)
from core.validators import MULTA_ATRASO_POR_DIA, formatar_brl, formatar_data


def render(user: AuthUser) -> None:
    st.title("Dashboard · Visão Geral")
    st.caption("Resumo operacional em tempo real diretamente do PostgreSQL (Supabase).")

    try:
        veiculos = listar_veiculos(somente_ativos=True)
        contas = listar_contas()
        locacoes_ativas = listar_operacoes(tipo="LOCACAO", status="ATIVA")
        logs = listar_auditoria(limite=15)
    except (ConfigError, DatabaseError) as exc:
        st.error(str(exc))
        return

    # Carga inicial de demonstração quando o banco está vazio
    if not veiculos and not contas:
        st.info(
            "O banco de dados está conectado, mas ainda não possui registros. "
            "Você pode cadastrar manualmente nos módulos da barra lateral ou carregar um cenário de demonstração."
        )
        if st.button("Popular dados de demonstração", type="primary", icon=":material/auto_awesome:"):
            try:
                res = popular_dados_demonstracao(usuario_email=user.email)
                st.success(
                    f"Base populada com sucesso: {res['clientes']} clientes, "
                    f"{res['fornecedores']} montadoras e {res['veiculos']} veículos (com vendas, locações e títulos)."
                )
                st.rerun()
            except DatabaseError as exc:
                st.error(str(exc))

    # --- KPIs principais ---
    receitas = sum(float(c["valor"]) for c in contas if c["tipo"] == "RECEBER")
    despesas = sum(float(c["valor"]) for c in contas if c["tipo"] == "PAGAR")
    caixa_realizado = sum(
        float(c["valor_assinado"]) for c in contas if c["status"] in ("RECEBIDO", "PAGO")
    )
    disponiveis = sum(1 for v in veiculos if v["status"] == "Disponível")
    frota_ativa = sum(1 for v in veiculos if v["status"] != "Vendido")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Faturamento (Receitas)", formatar_brl(receitas))
    c2.metric("Custos (Despesas)", formatar_brl(despesas))
    c3.metric("Caixa Realizado", formatar_brl(caixa_realizado), help="Somente títulos baixados (PAGO / RECEBIDO).")
    c4.metric("Disponíveis no Pátio", f"{disponiveis}", f"de {frota_ativa} em frota ativa")

    st.divider()

    # --- Distribuição da Frota + Locações aguardando devolução ---
    col_esq, col_dir = st.columns([1, 1.8])

    with col_esq:
        st.subheader("Status da Frota")
        if veiculos:
            df_status = (
                pd.DataFrame(veiculos)["status"]
                .value_counts()
                .rename_axis("Status")
                .reset_index(name="Quantidade")
            )
            st.bar_chart(df_status.set_index("Status"), color="#344D0E")
        else:
            st.caption("Nenhum veículo cadastrado.")

    with col_dir:
        st.subheader("Locações aguardando devolução")
        if locacoes_ativas:
            hoje = date.today()
            linhas = []
            for loc in locacoes_ativas:
                prev = date.fromisoformat(str(loc["data_prevista_devolucao"])[:10])
                atraso = max(0, (hoje - prev).days)
                situacao = (
                    f"Atrasado {atraso}d ({formatar_brl(atraso * MULTA_ATRASO_POR_DIA)})"
                    if atraso > 0
                    else "No prazo"
                )
                linhas.append(
                    {
                        "Contrato": f"#{loc['id']}",
                        "Cliente": loc["cliente_nome"],
                        "Veículo": f"{loc['marca']} {loc['modelo']} ({loc['placa']})",
                        "Previsão": formatar_data(prev),
                        "Situação": situacao,
                    }
                )
            st.dataframe(pd.DataFrame(linhas), use_container_width=True, hide_index=True)
            st.caption("Para registrar a devolução e calcular multas/avarias, acesse **Comercial > Devoluções**.")
        else:
            st.success("Nenhum veículo alugado aguardando devolução.")

    st.divider()

    # --- Auditoria recente & Integridade ---
    col_log, col_check = st.columns([1.8, 1])

    with col_log:
        st.subheader("Últimas transações (Auditoria)")
        if logs:
            df_logs = pd.DataFrame(
                [
                    {
                        "Data/Hora": formatar_data(g["created_at"]),
                        "Ação": g["acao"],
                        "Módulos integrados": " → ".join(g.get("modulos") or []),
                        "Usuário": g["usuario_email"],
                    }
                    for g in logs
                ]
            )
            st.dataframe(df_logs, use_container_width=True, hide_index=True)
        else:
            st.caption("Nenhuma movimentação registrada ainda.")

    with col_check:
        st.subheader("Consistência do Banco")
        try:
            checks = verificar_consistencia()
            erros = [c for c in checks if int(c["ocorrencias"]) > 0]
            if not erros:
                st.success("Todas as regras de integridade entre módulos estão consistentes (0 divergências).")
            else:
                st.error(f"Foram encontradas {len(erros)} divergências de integridade.")
            st.dataframe(
                pd.DataFrame(checks).rename(columns={"verificacao": "Regra", "ocorrencias": "Falhas"}),
                use_container_width=True,
                hide_index=True,
            )
        except DatabaseError as exc:
            st.warning(f"Não foi possível consultar a view de consistência: {exc}")
