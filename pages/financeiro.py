# pages/financeiro.py
"""Módulo Financeiro: Livro-Razão (Contas a Pagar/Receber), Baixas e Auditoria."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from core.auth import AuthUser
from core.db import ConfigError, DatabaseError
from core.repositories import baixar_conta, listar_auditoria, listar_contas
from core.validators import formatar_brl, formatar_data


def render(user: AuthUser) -> None:
    st.title("Financeiro (Livro-Razão)")
    st.caption(
        "Contas a Receber e a Pagar geradas automaticamente pelas operações de Aquisições e Comercial."
    )

    try:
        todas = listar_contas()
    except (ConfigError, DatabaseError) as exc:
        st.error(str(exc))
        return

    # KPIs financeiros
    total_receber = sum(float(c["valor"]) for c in todas if c["tipo"] == "RECEBER")
    total_pagar = sum(float(c["valor"]) for c in todas if c["tipo"] == "PAGAR")
    em_aberto = sum(float(c["valor"]) for c in todas if c["status"] == "ABERTO")
    caixa_realizado = sum(
        float(c["valor_assinado"]) for c in todas if c["status"] in ("RECEBIDO", "PAGO")
    )

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Contas a Receber", formatar_brl(total_receber))
    k2.metric("Contas a Pagar", formatar_brl(total_pagar))
    k3.metric("Saldo Competência", formatar_brl(total_receber - total_pagar))
    k4.metric("Caixa Realizado", formatar_brl(caixa_realizado), f"{formatar_brl(em_aberto)} em aberto")

    tab_livro, tab_baixa, tab_aud = st.tabs(["Livro-Razão", "Dar Baixa em Títulos", "Auditoria Transacional"])

    # --- Aba 1: Livro-Razão ---
    with tab_livro:
        f1, f2, f3 = st.columns(3)
        f_tipo = f1.selectbox("Tipo", ["Todos", "RECEBER", "PAGAR"], key="fin_tipo")
        f_sit = f2.selectbox("Situação", ["Todas", "ABERTO", "VENCIDO", "RECEBIDO", "PAGO"], key="fin_sit")
        f_cat = f3.selectbox("Categoria", ["Todas", "VENDA", "LOCACAO", "MULTA_AVARIA", "AQUISICAO"], key="fin_cat")

        filtradas = [
            c
            for c in todas
            if (f_tipo == "Todos" or c["tipo"] == f_tipo)
            and (f_sit == "Todas" or c["situacao"] == f_sit)
            and (f_cat == "Todas" or c["categoria"] == f_cat)
        ]

        if filtradas:
            df = pd.DataFrame(
                [
                    {
                        "Título": f"#{c['id']}",
                        "Tipo": "Receita (Receber)" if c["tipo"] == "RECEBER" else "Despesa (Pagar)",
                        "Categoria": c["categoria"],
                        "Descrição": c["descricao"],
                        "Valor": formatar_brl(c["valor"]),
                        "Vencimento": formatar_data(c["data_vencimento"]),
                        "Situação": c["situacao"],
                        "Baixa": formatar_data(c["data_baixa"]),
                        "Criado em": formatar_data(c["created_at"]),
                    }
                    for c in filtradas
                ]
            )
            st.dataframe(df, use_container_width=True, hide_index=True)

            rec_f = sum(float(c["valor"]) for c in filtradas if c["tipo"] == "RECEBER")
            pag_f = sum(float(c["valor"]) for c in filtradas if c["tipo"] == "PAGAR")
            st.caption(
                f"Totais do filtro ({len(filtradas)} título(s)): "
                f"**Receitas:** {formatar_brl(rec_f)} · **Despesas:** {formatar_brl(pag_f)} · "
                f"**Saldo:** {formatar_brl(rec_f - pag_f)}"
            )
        else:
            st.info("Nenhum lançamento financeiro encontrado com os filtros atuais.")

    # --- Aba 2: Dar Baixa (PAGO / RECEBIDO) ---
    with tab_baixa:
        st.subheader("Liquidar Título em Aberto")
        abertos = [c for c in todas if c["status"] == "ABERTO"]
        if abertos:
            opcoes = {
                f"#{c['id']} · [{c['tipo']}] {c['descricao']} — {formatar_brl(c['valor'])} "
                f"(Venc.: {formatar_data(c['data_vencimento'])})": c
                for c in abertos
            }
            sel = st.selectbox("Selecione o título para dar baixa", list(opcoes.keys()), key="sel_baixa")
            conta = opcoes[sel]
            acao_label = "Marcar como RECEBIDO" if conta["tipo"] == "RECEBER" else "Marcar como PAGO"

            data_baixa = st.date_input("Data da Baixa", value=date.today(), key="data_baixa")
            if st.button(acao_label, type="primary", icon=":material/check_circle:"):
                try:
                    res = baixar_conta(
                        conta_id=conta["id"], data_baixa=data_baixa, usuario_email=user.email
                    )
                    st.success(
                        f"Título **#{res['conta_id']}** liquidado como **{res['status']}** "
                        f"em {formatar_data(res['data_baixa'])}!"
                    )
                    st.rerun()
                except DatabaseError as exc:
                    st.error(str(exc))
        else:
            st.success("Todos os títulos financeiros já estão liquidados.")

    # --- Aba 3: Auditoria Transacional ---
    with tab_aud:
        st.subheader("Trilha de Integração entre Módulos")
        logs = listar_auditoria(limite=100)
        if logs:
            df_aud = pd.DataFrame(
                [
                    {
                        "ID": g["id"],
                        "Data/Hora": formatar_data(g["created_at"]),
                        "Ação": g["acao"],
                        "Trilha": " → ".join(g.get("modulos") or []),
                        "Entidade": f"{g.get('entidade') or '—'} #{g.get('entidade_id') or '—'}",
                        "Detalhes": str(g.get("detalhes") or {}),
                        "Usuário": g["usuario_email"],
                    }
                    for g in logs
                ]
            )
            st.dataframe(df_aud, use_container_width=True, hide_index=True)
        else:
            st.info("Nenhum evento de auditoria registrado.")
