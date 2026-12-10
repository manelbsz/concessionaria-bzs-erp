# pages/cadastros.py
"""Módulo de Cadastros Base (CRM): CRUD completo de Clientes e Montadoras/Fornecedores."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from core.auth import AuthUser
from core.db import ConfigError, DatabaseError
from core.repositories import (
    atualizar_cliente,
    atualizar_fornecedor,
    criar_cliente,
    criar_fornecedor,
    listar_clientes,
    listar_fornecedores,
)
from core.validators import formatar_cnpj, formatar_cpf, formatar_data


def _aba_clientes() -> None:
    st.subheader("Novo Cliente")
    with st.form("form_novo_cliente", clear_on_submit=True):
        c1, c2 = st.columns([2, 1])
        nome = c1.text_input("Nome completo *", placeholder="Ex.: Maria da Silva")
        cpf = c2.text_input("CPF *", placeholder="000.000.000-00", max_chars=14)

        c3, c4, c5 = st.columns(3)
        cnh = c3.text_input("CNH (11 dígitos) *", placeholder="00000000000", max_chars=11)
        telefone = c4.text_input("Telefone *", placeholder="(87) 99999-0000")
        email = c5.text_input("E-mail", placeholder="cliente@email.com")

        if st.form_submit_button("Cadastrar Cliente", type="primary", icon=":material/person_add:"):
            try:
                novo = criar_cliente(nome=nome, cpf=cpf, cnh=cnh, telefone=telefone, email=email)
                st.success(f"Cliente **{novo['nome']}** (CPF {formatar_cpf(novo['cpf'])}) cadastrado com sucesso!")
                st.rerun()
            except DatabaseError as exc:
                st.error(str(exc))

    st.divider()
    st.subheader("Carteira de Clientes")
    clientes = listar_clientes(somente_ativos=False)

    busca = st.text_input("Filtrar clientes por nome ou CPF", key="busca_cli")
    filtrados = [
        c
        for c in clientes
        if not busca.strip()
        or busca.lower() in c["nome"].lower()
        or busca.replace(".", "").replace("-", "") in c["cpf"]
    ]

    if filtrados:
        df = pd.DataFrame(
            [
                {
                    "ID": c["id"],
                    "Nome": c["nome"],
                    "CPF": formatar_cpf(c["cpf"]),
                    "CNH": c["cnh"],
                    "Telefone": c["telefone"],
                    "E-mail": c.get("email") or "—",
                    "Status": "Ativo" if c["ativo"] else "Inativo",
                    "Criado em": formatar_data(c["created_at"]),
                }
                for c in filtrados
            ]
        )
        st.dataframe(df, use_container_width=True, hide_index=True)

        with st.expander("Editar ou Inativar Cliente (preserva histórico para BI)"):
            opcoes = {f"#{c['id']} · {c['nome']} ({formatar_cpf(c['cpf'])})": c for c in clientes}
            escolha = st.selectbox("Selecione o cliente", list(opcoes.keys()), key="sel_edit_cli")
            cli = opcoes[escolha]
            with st.form("form_edit_cliente"):
                e1, e2 = st.columns(2)
                e_nome = e1.text_input("Nome", value=cli["nome"])
                e_tel = e2.text_input("Telefone", value=cli["telefone"])
                e3, e4 = st.columns([2, 1])
                e_email = e3.text_input("E-mail", value=cli.get("email") or "")
                e_ativo = e4.checkbox("Cadastro ativo", value=bool(cli["ativo"]))
                st.caption(
                    f"CPF `{formatar_cpf(cli['cpf'])}` e CNH `{cli['cnh']}` são imutáveis para preservar rastreabilidade."
                )
                if st.form_submit_button("Salvar alterações", type="primary"):
                    try:
                        atualizar_cliente(
                            cli["id"], nome=e_nome, telefone=e_tel, email=e_email, ativo=e_ativo
                        )
                        st.success("Cliente atualizado com sucesso!")
                        st.rerun()
                    except DatabaseError as exc:
                        st.error(str(exc))
    else:
        st.info("Nenhum cliente encontrado.")


def _aba_fornecedores() -> None:
    st.subheader("Nova Montadora / Fornecedor")
    with st.form("form_novo_fornecedor", clear_on_submit=True):
        c1, c2 = st.columns([2, 1])
        razao = c1.text_input("Razão Social *", placeholder="Ex.: Toyota do Brasil Ltda.")
        cnpj = c2.text_input("CNPJ *", placeholder="00.000.000/0000-00", max_chars=18)

        c3, c4, c5 = st.columns(3)
        contato = c3.text_input("Nome do Contato *", placeholder="Representante comercial")
        telefone = c4.text_input("Telefone", placeholder="(11) 4000-0000")
        email = c5.text_input("E-mail", placeholder="comercial@montadora.com")

        if st.form_submit_button("Cadastrar Montadora", type="primary", icon=":material/factory:"):
            try:
                novo = criar_fornecedor(
                    razao_social=razao, cnpj=cnpj, contato=contato, telefone=telefone, email=email
                )
                st.success(
                    f"Montadora **{novo['razao_social']}** (CNPJ {formatar_cnpj(novo['cnpj'])}) cadastrada!"
                )
                st.rerun()
            except DatabaseError as exc:
                st.error(str(exc))

    st.divider()
    st.subheader("Montadoras e Fornecedores Cadastrados")
    fornecedores = listar_fornecedores(somente_ativos=False)

    if fornecedores:
        df = pd.DataFrame(
            [
                {
                    "ID": f["id"],
                    "Razão Social": f["razao_social"],
                    "CNPJ": formatar_cnpj(f["cnpj"]),
                    "Contato": f["contato"],
                    "Telefone": f.get("telefone") or "—",
                    "Status": "Ativo" if f["ativo"] else "Inativo",
                    "Criado em": formatar_data(f["created_at"]),
                }
                for f in fornecedores
            ]
        )
        st.dataframe(df, use_container_width=True, hide_index=True)

        with st.expander("Editar ou Inativar Montadora"):
            opcoes = {f"#{f['id']} · {f['razao_social']} ({formatar_cnpj(f['cnpj'])})": f for f in fornecedores}
            escolha = st.selectbox("Selecione a montadora", list(opcoes.keys()), key="sel_edit_forn")
            forn = opcoes[escolha]
            with st.form("form_edit_fornecedor"):
                e1, e2 = st.columns(2)
                e_razao = e1.text_input("Razão Social", value=forn["razao_social"])
                e_contato = e2.text_input("Contato", value=forn["contato"])
                e3, e4, e5 = st.columns([1.2, 1.5, 0.8])
                e_tel = e3.text_input("Telefone", value=forn.get("telefone") or "")
                e_email = e4.text_input("E-mail", value=forn.get("email") or "")
                e_ativo = e5.checkbox("Cadastro ativo", value=bool(forn["ativo"]))
                if st.form_submit_button("Salvar alterações", type="primary"):
                    try:
                        atualizar_fornecedor(
                            forn["id"],
                            razao_social=e_razao,
                            contato=e_contato,
                            telefone=e_tel,
                            email=e_email,
                            ativo=e_ativo,
                        )
                        st.success("Montadora atualizada com sucesso!")
                        st.rerun()
                    except DatabaseError as exc:
                        st.error(str(exc))
    else:
        st.info("Nenhuma montadora cadastrada.")


def render(user: AuthUser) -> None:
    _ = user
    st.title("Cadastros Base (CRM)")
    st.caption("Gestão de clientes e montadoras com validação de CPF/CNPJ únicos e preservação do histórico.")

    try:
        tab_cli, tab_forn = st.tabs(["Clientes", "Montadoras / Fornecedores"])
        with tab_cli:
            _aba_clientes()
        with tab_forn:
            _aba_fornecedores()
    except (ConfigError, DatabaseError) as exc:
        st.error(str(exc))
