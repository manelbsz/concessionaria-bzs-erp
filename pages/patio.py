# pages/patio.py
"""Módulo Pátio & Frota: CRUD de veículos, controle de Manutenção e histórico de status."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from core.auth import AuthUser
from core.db import ConfigError, DatabaseError
from core.repositories import (
    alterar_manutencao,
    atualizar_veiculo,
    criar_veiculo_manual,
    listar_historico_status,
    listar_veiculos,
)
from core.validators import CATEGORIAS_VEICULO, STATUS_VEICULO, formatar_brl, formatar_data


def render(user: AuthUser) -> None:
    st.title("Pátio & Frota (Estoque)")
    st.caption(
        "Controle de veículos em estoque, envio/retorno de manutenção e rastreamento automático de status."
    )

    try:
        veiculos = listar_veiculos(somente_ativos=True)
    except (ConfigError, DatabaseError) as exc:
        st.error(str(exc))
        return

    # KPIs rápidos da frota
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Disponíveis", sum(1 for v in veiculos if v["status"] == "Disponível"))
    k2.metric("Alugados", sum(1 for v in veiculos if v["status"] == "Alugado"))
    k3.metric("Em Manutenção", sum(1 for v in veiculos if v["status"] == "Manutenção"))
    k4.metric("Vendidos (histórico)", sum(1 for v in veiculos if v["status"] == "Vendido"))

    tab_lista, tab_manut, tab_cadastro, tab_hist = st.tabs(
        ["Estoque Atual", "Manutenção", "Cadastro / Edição", "Histórico de Status"]
    )

    # --- Aba 1: Estoque Atual ---
    with tab_lista:
        f1, f2 = st.columns([2, 1])
        busca = f1.text_input("Buscar por placa, chassi, marca ou modelo", key="patio_busca")
        filtro_status = f2.selectbox("Filtrar status", ["Todos", *STATUS_VEICULO], key="patio_status")

        filtrados = [
            v
            for v in veiculos
            if (filtro_status == "Todos" or v["status"] == filtro_status)
            and (
                not busca.strip()
                or busca.upper() in f"{v['placa']} {v['chassi']} {v['marca']} {v['modelo']}".upper()
            )
        ]

        if filtrados:
            df = pd.DataFrame(
                [
                    {
                        "ID": v["id"],
                        "Placa": v["placa"],
                        "Chassi": v["chassi"],
                        "Veículo": f"{v['marca']} {v['modelo']} ({v['ano_modelo']})",
                        "Categoria": v["categoria"],
                        "Custo": formatar_brl(v["custo"]),
                        "Venda": formatar_brl(v["preco_venda"]),
                        "Diária": formatar_brl(v["valor_diaria"]),
                        "Status": v["status"],
                        "Entrada": formatar_data(v["created_at"]),
                    }
                    for v in filtrados
                ]
            )
            st.dataframe(df, use_container_width=True, hide_index=True)
        else:
            st.info("Nenhum veículo corresponde aos filtros selecionados.")

    # --- Aba 2: Manutenção (Disponível <-> Manutenção) ---
    with tab_manut:
        st.subheader("Movimentação de Manutenção")
        col_enviar, col_liberar = st.columns(2)

        with col_enviar:
            with st.container(border=True):
                st.markdown("**Enviar veículo para Manutenção**")
                disp = [v for v in veiculos if v["status"] == "Disponível"]
                if disp:
                    op_disp = {f"#{v['id']} · {v['placa']} — {v['marca']} {v['modelo']}": v for v in disp}
                    sel = st.selectbox("Veículo disponível", list(op_disp.keys()), key="sel_manut_in")
                    if st.button("Enviar para Manutenção", type="primary", use_container_width=True):
                        try:
                            alterar_manutencao(
                                veiculo_id=op_disp[sel]["id"], enviar=True, usuario_email=user.email
                            )
                            st.warning(f"Veículo **{op_disp[sel]['placa']}** movido para Manutenção.")
                            st.rerun()
                        except DatabaseError as exc:
                            st.error(str(exc))
                else:
                    st.caption("Não há veículos com status `Disponível` no momento.")

        with col_liberar:
            with st.container(border=True):
                st.markdown("**Retornar veículo para Disponível**")
                em_manut = [v for v in veiculos if v["status"] == "Manutenção"]
                if em_manut:
                    op_m = {f"#{v['id']} · {v['placa']} — {v['marca']} {v['modelo']}": v for v in em_manut}
                    sel_m = st.selectbox("Veículo em manutenção", list(op_m.keys()), key="sel_manut_out")
                    if st.button("Liberar para o Pátio", type="primary", use_container_width=True):
                        try:
                            alterar_manutencao(
                                veiculo_id=op_m[sel_m]["id"], enviar=False, usuario_email=user.email
                            )
                            st.success(f"Veículo **{op_m[sel_m]['placa']}** liberado como Disponível!")
                            st.rerun()
                        except DatabaseError as exc:
                            st.error(str(exc))
                else:
                    st.caption("Nenhum veículo em manutenção no momento.")

    # --- Aba 3: Cadastro Manual & Edição ---
    with tab_cadastro:
        st.subheader("Entrada Manual de Veículo")
        st.info(
            "O cadastro manual insere o carro no estoque sem gerar despesa. "
            "Para comprar de uma montadora com lançamento automático no Financeiro, use o módulo **Aquisições**."
        )
        with st.form("form_veiculo_manual", clear_on_submit=True):
            c1, c2, c3 = st.columns([1, 2, 1])
            placa = c1.text_input("Placa *", placeholder="ABC1D23", max_chars=7)
            chassi = c2.text_input("Chassi / VIN (17 chars, sem I/O/Q) *", placeholder="9BW1ABC1D23000001", max_chars=17)
            ano = c3.number_input("Ano Modelo *", min_value=1990, max_value=2030, value=2025, step=1)

            c4, c5, c6, c7 = st.columns(4)
            marca = c4.text_input("Marca *", placeholder="Volkswagen")
            modelo = c5.text_input("Modelo *", placeholder="Nivus Highline")
            categoria = c6.selectbox("Categoria *", CATEGORIAS_VEICULO)
            cor = c7.text_input("Cor", placeholder="Prata")

            c8, c9, c10 = st.columns(3)
            custo = c8.number_input("Custo (R$) *", min_value=0.0, value=90000.0, step=1000.0)
            preco_venda = c9.number_input("Preço de Venda (R$) *", min_value=0.0, value=115000.0, step=1000.0)
            valor_diaria = c10.number_input("Valor da Diária (R$) *", min_value=0.0, value=240.0, step=10.0)

            if st.form_submit_button("Cadastrar Veículo", type="primary", icon=":material/directions_car:"):
                try:
                    novo = criar_veiculo_manual(
                        placa=placa,
                        chassi=chassi,
                        marca=marca,
                        modelo=modelo,
                        ano_modelo=int(ano),
                        categoria=categoria,
                        cor=cor,
                        custo=custo,
                        preco_venda=preco_venda,
                        valor_diaria=valor_diaria,
                        usuario_email=user.email,
                    )
                    st.success(f"Veículo **{novo['placa']}** cadastrado como `Disponível`!")
                    st.rerun()
                except DatabaseError as exc:
                    st.error(str(exc))

        editaveis = [v for v in veiculos if v["status"] != "Vendido"]
        if editaveis:
            st.divider()
            with st.expander("Editar dados de um veículo (exceto vendidos)"):
                ops = {f"#{v['id']} · {v['placa']} — {v['marca']} {v['modelo']} [{v['status']}]": v for v in editaveis}
                sel_e = st.selectbox("Selecione o veículo", list(ops.keys()), key="sel_edit_vei")
                vei = ops[sel_e]
                with st.form("form_edit_veiculo"):
                    e1, e2, e3, e4 = st.columns(4)
                    e_marca = e1.text_input("Marca", value=vei["marca"])
                    e_modelo = e2.text_input("Modelo", value=vei["modelo"])
                    e_ano = e3.number_input("Ano", min_value=1990, max_value=2030, value=int(vei["ano_modelo"]))
                    e_cat = e4.selectbox(
                        "Categoria",
                        CATEGORIAS_VEICULO,
                        index=CATEGORIAS_VEICULO.index(vei["categoria"]),
                    )
                    e5, e6, e7, e8 = st.columns(4)
                    e_cor = e5.text_input("Cor", value=vei.get("cor") or "")
                    e_custo = e6.number_input("Custo (R$)", min_value=0.01, value=float(vei["custo"]), step=500.0)
                    e_venda = e7.number_input("Venda (R$)", min_value=0.01, value=float(vei["preco_venda"]), step=500.0)
                    e_diaria = e8.number_input("Diária (R$)", min_value=0.01, value=float(vei["valor_diaria"]), step=10.0)
                    if st.form_submit_button("Salvar alterações", type="primary"):
                        try:
                            atualizar_veiculo(
                                vei["id"],
                                marca=e_marca,
                                modelo=e_modelo,
                                ano_modelo=int(e_ano),
                                categoria=e_cat,
                                cor=e_cor,
                                custo=e_custo,
                                preco_venda=e_venda,
                                valor_diaria=e_diaria,
                            )
                            st.success("Veículo atualizado com sucesso!")
                            st.rerun()
                        except DatabaseError as exc:
                            st.error(str(exc))

    # --- Aba 4: Histórico de Status (Trigger do PostgreSQL para BI da 2ª VA) ---
    with tab_hist:
        st.subheader("Histórico de Mudanças de Status")
        st.caption("Alimentado automaticamente por trigger no PostgreSQL para análises de giro de estoque (2ª VA).")
        historico = listar_historico_status()
        if historico:
            mapa_placa = {v["id"]: f"{v['placa']} ({v['marca']} {v['modelo']})" for v in veiculos}
            df_h = pd.DataFrame(
                [
                    {
                        "Data/Hora": formatar_data(h["created_at"]),
                        "Veículo": mapa_placa.get(h["veiculo_id"], f"ID #{h['veiculo_id']}"),
                        "De": h["status_anterior"] or "(Entrada)",
                        "Para": h["status_novo"],
                    }
                    for h in historico
                ]
            )
            st.dataframe(df_h, use_container_width=True, hide_index=True)
        else:
            st.info("Nenhum evento de status registrado.")
