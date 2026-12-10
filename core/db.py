# core/db.py
"""Camada de conexão com o Supabase (PostgreSQL) via supabase-py.

Isola a criação do cliente e a tradução de exceções do PostgreSQL/PostgREST
em mensagens de negócio compreensíveis para a interface.
"""

from __future__ import annotations

import os
from typing import Any

import streamlit as st
from supabase import Client, create_client


class DatabaseError(Exception):
    """Erro tratado de regra de negócio ou integridade retornado pelo banco."""


class ConfigError(Exception):
    """Credenciais obrigatórias ausentes em st.secrets ou variáveis de ambiente."""


def _ler_credenciais_supabase() -> tuple[str, str]:
    url = ""
    key = ""
    try:
        if "supabase" in st.secrets:
            url = str(st.secrets["supabase"].get("url", "")).strip()
            # Preferência por service_role no backend Streamlit (RLS protegido)
            key = str(
                st.secrets["supabase"].get("service_role_key")
                or st.secrets["supabase"].get("key", "")
            ).strip()
    except Exception:
        pass

    url = url or os.getenv("SUPABASE_URL", "").strip()
    key = key or os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip() or os.getenv("SUPABASE_KEY", "").strip()

    if not url or not key or "SEU_PROJETO" in url or "SUA_CHAVE" in key:
        raise ConfigError(
            "Credenciais do Supabase não configuradas. Preencha `[supabase]` em "
            "`.streamlit/secrets.toml` (ou nos Secrets do Streamlit Community Cloud) "
            "com `url` e `service_role_key`."
        )
    return url, key


@st.cache_resource(show_spinner=False)
def get_supabase() -> Client:
    """Retorna instância única (cacheada) do cliente oficial `supabase-py`."""
    url, key = _ler_credenciais_supabase()
    return create_client(url, key)


def traduzir_erro_banco(exc: Exception) -> DatabaseError:
    """Converte erros técnicos do PostgREST/PostgreSQL em mensagens claras."""
    msg = getattr(exc, "message", None) or str(exc)
    code = getattr(exc, "code", None) or ""
    details = getattr(exc, "details", None) or ""
    texto = f"{msg} {details}".lower()

    # Mensagens disparadas diretamente por RAISE EXCEPTION nas funções PL/pgSQL
    if code == "P0001" and msg:
        return DatabaseError(msg)

    # Violações de unicidade (UNIQUE constraints)
    if code == "23505" or "duplicate key" in texto:
        if "uq_clientes_cpf" in texto or "(cpf)" in texto:
            return DatabaseError("Já existe um cliente cadastrado com este CPF.")
        if "uq_clientes_cnh" in texto or "(cnh)" in texto:
            return DatabaseError("Já existe um cliente cadastrado com esta CNH.")
        if "uq_fornecedores_cnpj" in texto or "(cnpj)" in texto:
            return DatabaseError("Já existe uma montadora/fornecedor com este CNPJ.")
        if "uq_veiculos_placa" in texto or "(placa)" in texto:
            return DatabaseError("Já existe um veículo cadastrado com esta placa.")
        if "uq_veiculos_chassi" in texto or "(chassi)" in texto:
            return DatabaseError("Já existe um veículo cadastrado com este chassi.")
        return DatabaseError("Registro duplicado: um campo único já está em uso.")

    # Violações de integridade referencial (FK)
    if code == "23503" or "foreign key" in texto:
        return DatabaseError("Operação bloqueada: este registro está vinculado a movimentações históricas.")

    # Violações de CHECK constraints
    if code == "23514" or "check constraint" in texto:
        if "ck_veiculos_placa" in texto:
            return DatabaseError("Placa inválida. Use o padrão ABC1234 ou Mercosul ABC1D23.")
        if "ck_veiculos_chassi" in texto:
            return DatabaseError("Chassi (VIN) inválido: deve ter 17 caracteres alfanuméricos (sem I, O ou Q).")
        if "ck_veiculos_valores" in texto:
            return DatabaseError("Custo, preço de venda e valor da diária devem ser maiores que zero.")
        return DatabaseError(f"Dados fora das regras de integridade do banco: {msg}")

    # Tabela ou função ainda não criada
    if code in {"42P01", "42883", "PGRST202", "PGRST205"}:
        return DatabaseError(
            "Estrutura do banco incompleta. Execute o script `sql/schema.sql` no SQL Editor do Supabase."
        )

    return DatabaseError(f"Erro ao comunicar com o banco de dados: {msg}")


def executar_rpc(nome_funcao: str, params: dict[str, Any], client: Client | None = None) -> Any:
    """Executa uma função PL/pgSQL transacional no PostgreSQL via `supabase.rpc`."""
    sb = client or get_supabase()
    try:
        resp = sb.rpc(nome_funcao, params).execute()
        return resp.data
    except DatabaseError:
        raise
    except Exception as exc:
        raise traduzir_erro_banco(exc) from exc
