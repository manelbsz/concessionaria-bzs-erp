# pages/comercial.py
"""Módulo Comercial: Vendas, Locações e Devoluções com integração ACID."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import streamlit as st

from core.auth import AuthUser
from core.db import ConfigError, DatabaseError
from core.repositories import (
    listar_clientes,
    listar_operacoes,
    listar_veiculos,
    registrar_devolucao,
    registrar_locacao,
    registrar_venda,
)
from core.validators import (
    FORMAS_PAGAMENTO,
    MULTA_ATRASO_POR_DIA,
    TAXA_AVARIA_PADRAO,
    formatar_brl,
    formatar_cpf,
    formatar_data,
)


def _aba_vendas(user: AuthUser, clientes: list[dict], disponiveis: list[dict]) -> None:
    st.subheader("Nova Venda de Veículo")
    st.caption("Transação atômica: **Comercial → Pátio (`Vendido`) → Financeiro (`RECEBER`)**.")

    if not clientes:
        st.warning("Cadastre ao menos um cliente ativo em **Cadastros Base**.")
    elif not disponiveis:
        st.warning("Não há veículos com status `Disponível` no pátio para venda.")
    else:
        op_cli = {f"#{c['id']} · {c['nome']} ({formatar_cpf(c['cpf'])})": c for c in clientes}
        op_vei = {
            f"#{v['id']} · {v['placa']} — {v['marca']} {v['modelo']} ({formatar_brl(v['preco_venda'])})": v
            for v in disponiveis
        }

        c1, c2 = st.columns(2)
        sel_cli = c1.selectbox("Cliente *", list(op_cli.keys()), key="venda_cli")
        sel_vei = c2.selectbox("Veículo disponível *", list(op_vei.keys()), key="venda_vei")
        vei = op_vei[sel_vei]

        c3, c4, c5 = st.columns(3)
        valor = c3.number_input(
            "Valor da Venda (R$) *",
            min_value=0.01,
            value=float(vei["preco_venda"]),
            step=500.0,
            key=f"venda_val_{vei['id']}",
        )
        forma = c4.selectbox("Forma de Pagamento *", FORMAS_PAGAMENTO, key="venda_forma")
        venc_padrao = date.today() + (timedelta(days=30) if "Financiamento" in forma else timedelta(days=0))
        vencimento = c5.date_input("Vencimento da Receita *", value=venc_padrao, key="venda_venc")

        margem = valor - float(vei["custo"])
        m1, m2, m3 = st.columns(3)
        m1.metric("Custo do Veículo", formatar_brl(vei["custo"]))
        m2.metric("Valor da Venda", formatar_brl(valor))
        m3.metric("Margem Bruta Estimada", formatar_brl(margem))

        if st.button("Concluir Venda", type="primary", icon=":material/sell:"):
            try:
                res = registrar_venda(
                    cliente_id=op_cli[sel_cli]["id"],
                    veiculo_id=vei["id"],
                    valor=valor,
                    forma_pagamento=forma,
                    data_vencimento=vencimento,
                    usuario_email=user.email,
                )
                st.success(
                    f"Venda **#{res['operacao_id']}** concluída! "
                    f"Veículo **{vei['placa']}** bloqueado como `Vendido` e "
                    f"Receita **#{res['conta_id']}** ({formatar_brl(valor)}) lançada no Financeiro."
                )
                st.rerun()
            except DatabaseError as exc:
                st.error(str(exc))

    st.divider()
    st.subheader("Histórico de Vendas")
    vendas = listar_operacoes(tipo="VENDA")
    if vendas:
        df = pd.DataFrame(
            [
                {
                    "Venda": f"#{v['id']}",
                    "Data": formatar_data(v["created_at"]),
                    "Cliente": v["cliente_nome"],
                    "Veículo": f"{v['marca']} {v['modelo']} ({v['placa']})",
                    "Pagamento": v["forma_pagamento"],
                    "Valor": formatar_brl(v["valor_total"]),
                    "Margem": formatar_brl(v["margem_venda"]),
                    "Responsável": v["usuario_email"],
                }
                for v in vendas
            ]
        )
        st.dataframe(df, use_container_width=True, hide_index=True)
    else:
        st.info("Nenhuma venda registrada ainda.")


def _aba_locacoes(user: AuthUser, clientes: list[dict], disponiveis: list[dict]) -> None:
    st.subheader("Novo Contrato de Locação")
    st.caption("Transação atômica: **Comercial → Pátio (`Alugado`) → Financeiro (`RECEBER` das diárias)**.")

    if not clientes:
        st.warning("Cadastre ao menos um cliente ativo em **Cadastros Base**.")
    elif not disponiveis:
        st.warning("Não há veículos com status `Disponível` no pátio para locação.")
    else:
        op_cli = {f"#{c['id']} · {c['nome']} ({formatar_cpf(c['cpf'])})": c for c in clientes}
        op_vei = {
            f"#{v['id']} · {v['placa']} — {v['marca']} {v['modelo']} ({formatar_brl(v['valor_diaria'])}/dia)": v
            for v in disponiveis
        }

        c1, c2 = st.columns(2)
        sel_cli = c1.selectbox("Cliente *", list(op_cli.keys()), key="loc_cli")
        sel_vei = c2.selectbox("Veículo disponível *", list(op_vei.keys()), key="loc_vei")
        vei = op_vei[sel_vei]

        c3, c4, c5 = st.columns(3)
        qtd_diarias = c3.number_input("Qtd. de Diárias *", min_value=1, max_value=365, value=3, step=1, key="loc_dias")
        data_inicio = c4.date_input("Data de Retirada *", value=date.today(), key="loc_ini")
        vencimento = c5.date_input("Vencimento da Receita *", value=data_inicio, key="loc_venc")

        total = int(qtd_diarias) * float(vei["valor_diaria"])
        prev_dev = data_inicio + timedelta(days=int(qtd_diarias))

        m1, m2, m3 = st.columns(3)
        m1.metric("Valor da Diária", formatar_brl(vei["valor_diaria"]))
        m2.metric("Devolução Prevista", formatar_data(prev_dev))
        m3.metric("Total das Diárias", formatar_brl(total))

        if st.button("Confirmar Locação", type="primary", icon=":material/key:"):
            try:
                res = registrar_locacao(
                    cliente_id=op_cli[sel_cli]["id"],
                    veiculo_id=vei["id"],
                    qtd_diarias=int(qtd_diarias),
                    data_inicio=data_inicio,
                    data_vencimento=vencimento,
                    usuario_email=user.email,
                )
                st.success(
                    f"Locação **#{res['operacao_id']}** confirmada! "
                    f"Veículo **{vei['placa']}** marcado como `Alugado` e "
                    f"Receita **#{res['conta_id']}** ({formatar_brl(res['valor_total'])}) lançada no Financeiro."
                )
                st.rerun()
            except DatabaseError as exc:
                st.error(str(exc))


def _aba_devolucoes(user: AuthUser) -> None:
    st.subheader("Registrar Devolução de Veículo")
    st.caption(
        f"Encerra o contrato, retorna o veículo para `Disponível` e calcula automaticamente "
        f"multa de **{formatar_brl(MULTA_ATRASO_POR_DIA)}/dia** de atraso + eventuais avarias."
    )

    ativas = listar_operacoes(tipo="LOCACAO", status="ATIVA")
    if ativas:
        op_loc = {
            f"Contrato #{l['id']} · {l['placa']} ({l['marca']} {l['modelo']}) — {l['cliente_nome']} "
            f"[Previsto: {formatar_data(l['data_prevista_devolucao'])}]": l
            for l in ativas
        }
        sel = st.selectbox("Selecione o contrato ativo", list(op_loc.keys()), key="dev_sel")
        loc = op_loc[sel]

        data_ini = date.fromisoformat(str(loc["data_inicio"])[:10])
        data_prev = date.fromisoformat(str(loc["data_prevista_devolucao"])[:10])

        c1, c2, c3 = st.columns(3)
        data_dev = c1.date_input("Data da Devolução *", value=max(date.today(), data_ini), min_value=data_ini, key="dev_data")
        houve_avaria = c2.checkbox("Veículo apresentou avaria na vistoria?", value=False, key="dev_chk_avaria")
        valor_avarias = c3.number_input(
            "Valor da Avaria (R$)",
            min_value=0.0,
            value=TAXA_AVARIA_PADRAO if houve_avaria else 0.0,
            step=100.0,
            disabled=not houve_avaria,
            key="dev_val_avaria",
        )

        obs = st.text_area("Observações da vistoria", placeholder="Quilometragem, combustível, detalhes de avarias...")

        dias_atraso = max(0, (data_dev - data_prev).days)
        multa_atraso = dias_atraso * MULTA_ATRASO_POR_DIA
        avaria_efetiva = float(valor_avarias) if houve_avaria else 0.0
        extra_total = multa_atraso + avaria_efetiva

        k1, k2, k3 = st.columns(3)
        k1.metric("Dias de Atraso", f"{dias_atraso} dia(s)", formatar_brl(multa_atraso))
        k2.metric("Taxa de Avaria", formatar_brl(avaria_efetiva))
        k3.metric("Nova Receita Extra", formatar_brl(extra_total))

        if extra_total > 0:
            st.warning(
                f"Ao confirmar, será gerada uma nova conta a receber de **{formatar_brl(extra_total)}** "
                "(categoria `MULTA_AVARIA`) no módulo Financeiro."
            )

        if st.button("Confirmar Devolução", type="primary", icon=":material/assignment_return:"):
            try:
                res = registrar_devolucao(
                    operacao_id=loc["id"],
                    data_devolucao=data_dev,
                    valor_avarias=avaria_efetiva,
                    observacoes=obs,
                    data_vencimento=data_dev,
                    usuario_email=user.email,
                )
                if res.get("conta_id"):
                    st.success(
                        f"Devolução do contrato **#{loc['id']}** concluída! "
                        f"Veículo **{loc['placa']}** voltou para `Disponível` e "
                        f"Receita extra **#{res['conta_id']}** ({formatar_brl(res['valor_extra'])}) lançada."
                    )
                else:
                    st.success(
                        f"Devolução do contrato **#{loc['id']}** registrada no prazo e sem avarias! "
                        f"Veículo **{loc['placa']}** voltou para `Disponível`."
                    )
                st.rerun()
            except DatabaseError as exc:
                st.error(str(exc))
    else:
        st.info("Não há contratos de locação ativos para devolução.")

    st.divider()
    st.subheader("Histórico de Locações")
    todas = listar_operacoes(tipo="LOCACAO")
    if todas:
        df = pd.DataFrame(
            [
                {
                    "Contrato": f"#{l['id']}",
                    "Status": l["status"],
                    "Cliente": l["cliente_nome"],
                    "Veículo": f"{l['marca']} {l['modelo']} ({l['placa']})",
                    "Retirada": formatar_data(l["data_inicio"]),
                    "Previsto": formatar_data(l["data_prevista_devolucao"]),
                    "Devolvido": formatar_data(l["data_devolucao"]),
                    "Diárias": formatar_brl(l["valor_total"]),
                    "Multa/Avaria": formatar_brl(l["valor_extra"]),
                }
                for l in todas
            ]
        )
        st.dataframe(df, use_container_width=True, hide_index=True)
    else:
        st.info("Nenhuma locação registrada ainda.")


def render(user: AuthUser) -> None:
    st.title("Comercial (Vendas & Locações)")
    st.caption("Todas as operações comerciais são atômicas e integradas ao Pátio e ao Financeiro.")

    try:
        clientes = listar_clientes(somente_ativos=True)
        disponiveis = listar_veiculos(status="Disponível", somente_ativos=True)
        tab_venda, tab_loc, tab_dev = st.tabs(["Vendas", "Nova Locação", "Devoluções & Histórico"])
        with tab_venda:
            _aba_vendas(user, clientes, disponiveis)
        with tab_loc:
            _aba_locacoes(user, clientes, disponiveis)
        with tab_dev:
            _aba_devolucoes(user)
    except (ConfigError, DatabaseError) as exc:
        st.error(str(exc))
