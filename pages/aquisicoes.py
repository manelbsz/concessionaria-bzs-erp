# pages/aquisicoes.py
"""Módulo de Aquisições (Compras de Frota).

Integração transacional (Compras -> Pátio -> Financeiro):
Ao confirmar uma compra junto a uma montadora, o PostgreSQL executa em transação única:
  1) INSERT em `veiculos` com status = 'Disponível'
  2) INSERT em `aquisicoes`
  3) INSERT em `contas_financeiras` (tipo = 'PAGAR', categoria = 'AQUISICAO')
  4) Registro na tabela `auditoria`.
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import streamlit as st

from core.auth import AuthUser
from core.db import ConfigError, DatabaseError
from core.repositories import listar_aquisicoes, listar_fornecedores, registrar_aquisicao
from core.validators import CATEGORIAS_VEICULO, formatar_brl, formatar_cnpj, formatar_data


def render(user: AuthUser) -> None:
    st.title("Aquisições (Compras de Frota)")
    st.caption("Integração atômica: **Compras → Pátio (Disponível) → Financeiro (Despesa)**.")

    try:
        fornecedores = listar_fornecedores(somente_ativos=True)
        aquisicoes = listar_aquisicoes()
    except (ConfigError, DatabaseError) as exc:
        st.error(str(exc))
        return

    if not fornecedores:
        st.warning("Cadastre ao menos uma Montadora/Fornecedor ativa no módulo **Cadastros Base** antes de registrar compras.")
    else:
        st.subheader("Registrar Compra de Veículo")
        op_forn = {f"#{f['id']} · {f['razao_social']} ({formatar_cnpj(f['cnpj'])})": f for f in fornecedores}

        with st.form("form_aquisicao", clear_on_submit=True):
            c1, c2, c3 = st.columns([2, 1, 1])
            sel_forn = c1.selectbox("Montadora / Fornecedor *", list(op_forn.keys()))
            nota_fiscal = c2.text_input("Nota Fiscal (NF-e) *", placeholder="NF-000123")
            vencimento = c3.date_input("Vencimento da Despesa *", value=date.today() + timedelta(days=30))

            c4, c5, c6 = st.columns([1, 2, 1])
            placa = c4.text_input("Placa *", placeholder="ABC1D23", max_chars=7)
            chassi = c5.text_input("Chassi / VIN (17 chars, sem I/O/Q) *", placeholder="9BR1ABC1D23000001", max_chars=17)
            ano = c6.number_input("Ano Modelo *", min_value=1990, max_value=2030, value=2025, step=1)

            c7, c8, c9, c10 = st.columns(4)
            marca = c7.text_input("Marca *", placeholder="Toyota")
            modelo = c8.text_input("Modelo *", placeholder="Corolla Cross")
            categoria = c9.selectbox("Categoria *", CATEGORIAS_VEICULO)
            cor = c10.text_input("Cor", placeholder="Branco")

            c11, c12, c13 = st.columns(3)
            valor_compra = c11.number_input("Valor de Compra / Custo (R$) *", min_value=0.0, value=120000.0, step=1000.0)
            preco_venda = c12.number_input("Preço de Venda sugerido (R$) *", min_value=0.0, value=145000.0, step=1000.0)
            valor_diaria = c13.number_input("Valor da Diária (R$) *", min_value=0.0, value=290.0, step=10.0)

            if st.form_submit_button("Confirmar Aquisição", type="primary", icon=":material/shopping_cart:"):
                try:
                    res = registrar_aquisicao(
                        fornecedor_id=op_forn[sel_forn]["id"],
                        placa=placa,
                        chassi=chassi,
                        marca=marca,
                        modelo=modelo,
                        ano_modelo=int(ano),
                        categoria=categoria,
                        cor=cor,
                        valor_compra=valor_compra,
                        preco_venda=preco_venda,
                        valor_diaria=valor_diaria,
                        nota_fiscal=nota_fiscal,
                        data_vencimento=vencimento,
                        usuario_email=user.email,
                    )
                    st.success(
                        f"Aquisição **#{res['aquisicao_id']}** registrada! "
                        f"Veículo inserido no Pátio (`#{res['veiculo_id']}`, Disponível) e "
                        f"Despesa **#{res['conta_id']}** ({formatar_brl(valor_compra)}) lançada no Financeiro."
                    )
                    st.rerun()
                except DatabaseError as exc:
                    st.error(str(exc))

    st.divider()
    st.subheader("Histórico de Aquisições")
    if aquisicoes:
        total_investido = sum(float(a["valor_compra"]) for a in aquisicoes)
        st.metric("Total investido em frota", formatar_brl(total_investido), f"{len(aquisicoes)} compra(s)")
        df = pd.DataFrame(
            [
                {
                    "Compra": f"#{a['id']}",
                    "Data": formatar_data(a["created_at"]),
                    "Montadora": a["razao_social"],
                    "Veículo": f"{a['marca']} {a['modelo']} ({a['placa']})",
                    "NF-e": a["nota_fiscal"],
                    "Valor Compra": formatar_brl(a["valor_compra"]),
                    "Responsável": a["usuario_email"],
                }
                for a in aquisicoes
            ]
        )
        st.dataframe(df, use_container_width=True, hide_index=True)
    else:
        st.info("Nenhuma aquisição de frota registrada ainda.")
