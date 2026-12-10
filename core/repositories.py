# core/repositories.py
"""Camada de acesso a dados e regras de negócio (separada da UI do Streamlit).

Arquitetura de transações:
- Operações de cadastro simples (Clientes, Fornecedores e entrada manual de Veículos)
  operam diretamente sobre suas tabelas via `supabase-py`, respaldadas pelas constraints
  UNIQUE / CHECK / FK do PostgreSQL.
- Operações multi-módulo (Aquisição, Venda, Locação, Devolução, Baixa de Título e
  Manutenção) invocam funções PL/pgSQL via `supabase.rpc(...)`. Cada função roda em
  UMA única transação PostgreSQL com `SELECT ... FOR UPDATE`: se qualquer passo falhar,
  o banco realiza rollback automático de todos os comandos anteriores.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from supabase import Client

from core.db import DatabaseError, executar_rpc, get_supabase, traduzir_erro_banco
from core.validators import (
    CATEGORIAS_VEICULO,
    normalizar_alnum,
    somente_digitos,
    validar_chassi,
    validar_cnh,
    validar_cnpj,
    validar_cpf,
    validar_placa,
)


def _client(sb: Client | None) -> Client:
    return sb or get_supabase()


# =====================================================================
# 1. CLIENTES (CRM)
# =====================================================================

def listar_clientes(*, somente_ativos: bool = False, sb: Client | None = None) -> list[dict[str, Any]]:
    try:
        q = _client(sb).table("clientes").select("*").order("created_at", desc=True)
        if somente_ativos:
            q = q.eq("ativo", True)
        return q.execute().data or []
    except Exception as exc:
        raise traduzir_erro_banco(exc) from exc


def criar_cliente(
    *,
    nome: str,
    cpf: str,
    cnh: str,
    telefone: str,
    email: str | None = None,
    sb: Client | None = None,
) -> dict[str, Any]:
    nome_limpo = nome.strip()
    cpf_limpo = somente_digitos(cpf)
    cnh_limpa = somente_digitos(cnh)
    tel_limpo = telefone.strip()
    email_limpo = (email or "").strip() or None

    if len(nome_limpo) < 3:
        raise DatabaseError("Informe o nome completo do cliente (mínimo 3 caracteres).")
    if not validar_cpf(cpf_limpo):
        raise DatabaseError("CPF inválido: verifique os 11 dígitos.")
    if not validar_cnh(cnh_limpa):
        raise DatabaseError("CNH inválida: deve conter exatamente 11 dígitos.")
    if len(somente_digitos(tel_limpo)) < 10:
        raise DatabaseError("Telefone inválido: informe DDD + número.")

    try:
        resp = (
            _client(sb)
            .table("clientes")
            .insert(
                {
                    "nome": nome_limpo,
                    "cpf": cpf_limpo,
                    "cnh": cnh_limpa,
                    "telefone": tel_limpo,
                    "email": email_limpo,
                }
            )
            .execute()
        )
        return resp.data[0]
    except Exception as exc:
        raise traduzir_erro_banco(exc) from exc


def atualizar_cliente(
    cliente_id: int,
    *,
    nome: str,
    telefone: str,
    email: str | None = None,
    ativo: bool = True,
    sb: Client | None = None,
) -> dict[str, Any]:
    nome_limpo = nome.strip()
    tel_limpo = telefone.strip()
    if len(nome_limpo) < 3:
        raise DatabaseError("Informe o nome completo do cliente.")
    if len(somente_digitos(tel_limpo)) < 10:
        raise DatabaseError("Telefone inválido.")

    try:
        resp = (
            _client(sb)
            .table("clientes")
            .update(
                {
                    "nome": nome_limpo,
                    "telefone": tel_limpo,
                    "email": (email or "").strip() or None,
                    "ativo": ativo,
                }
            )
            .eq("id", cliente_id)
            .execute()
        )
        return resp.data[0]
    except Exception as exc:
        raise traduzir_erro_banco(exc) from exc


# =====================================================================
# 2. FORNECEDORES / MONTADORAS (CRM)
# =====================================================================

def listar_fornecedores(*, somente_ativos: bool = False, sb: Client | None = None) -> list[dict[str, Any]]:
    try:
        q = _client(sb).table("fornecedores").select("*").order("created_at", desc=True)
        if somente_ativos:
            q = q.eq("ativo", True)
        return q.execute().data or []
    except Exception as exc:
        raise traduzir_erro_banco(exc) from exc


def criar_fornecedor(
    *,
    razao_social: str,
    cnpj: str,
    contato: str,
    telefone: str | None = None,
    email: str | None = None,
    sb: Client | None = None,
) -> dict[str, Any]:
    razao = razao_social.strip()
    cnpj_limpo = somente_digitos(cnpj)
    contato_limpo = contato.strip()

    if len(razao) < 3:
        raise DatabaseError("Informe a razão social da montadora/fornecedor.")
    if not validar_cnpj(cnpj_limpo):
        raise DatabaseError("CNPJ inválido: verifique os 14 dígitos.")
    if not contato_limpo:
        raise DatabaseError("Informe o nome do contato/representante.")

    try:
        resp = (
            _client(sb)
            .table("fornecedores")
            .insert(
                {
                    "razao_social": razao,
                    "cnpj": cnpj_limpo,
                    "contato": contato_limpo,
                    "telefone": (telefone or "").strip() or None,
                    "email": (email or "").strip() or None,
                }
            )
            .execute()
        )
        return resp.data[0]
    except Exception as exc:
        raise traduzir_erro_banco(exc) from exc


def atualizar_fornecedor(
    fornecedor_id: int,
    *,
    razao_social: str,
    contato: str,
    telefone: str | None = None,
    email: str | None = None,
    ativo: bool = True,
    sb: Client | None = None,
) -> dict[str, Any]:
    razao = razao_social.strip()
    contato_limpo = contato.strip()
    if len(razao) < 3 or not contato_limpo:
        raise DatabaseError("Razão social e contato são obrigatórios.")

    try:
        resp = (
            _client(sb)
            .table("fornecedores")
            .update(
                {
                    "razao_social": razao,
                    "contato": contato_limpo,
                    "telefone": (telefone or "").strip() or None,
                    "email": (email or "").strip() or None,
                    "ativo": ativo,
                }
            )
            .eq("id", fornecedor_id)
            .execute()
        )
        return resp.data[0]
    except Exception as exc:
        raise traduzir_erro_banco(exc) from exc


# =====================================================================
# 3. VEÍCULOS / PÁTIO & FROTA
# =====================================================================

def _validar_dados_veiculo(
    *,
    placa: str,
    chassi: str,
    marca: str,
    modelo: str,
    ano_modelo: int,
    categoria: str,
    custo: float,
    preco_venda: float,
    valor_diaria: float,
) -> dict[str, Any]:
    placa_norm = normalizar_alnum(placa)
    chassi_norm = normalizar_alnum(chassi)

    if not validar_placa(placa_norm):
        raise DatabaseError("Placa inválida. Use formato antigo (ABC1234) ou Mercosul (ABC1D23).")
    if not validar_chassi(chassi_norm):
        raise DatabaseError("Chassi (VIN) inválido: 17 caracteres alfanuméricos, sem as letras I, O ou Q.")
    if not marca.strip() or not modelo.strip():
        raise DatabaseError("Informe marca e modelo do veículo.")
    if not (1950 <= int(ano_modelo) <= 2100):
        raise DatabaseError("Ano do modelo inválido.")
    if categoria not in CATEGORIAS_VEICULO:
        raise DatabaseError("Selecione uma categoria válida.")
    if custo <= 0 or preco_venda <= 0 or valor_diaria <= 0:
        raise DatabaseError("Custo, preço de venda e valor da diária devem ser maiores que zero.")

    return {
        "placa": placa_norm,
        "chassi": chassi_norm,
        "marca": marca.strip(),
        "modelo": modelo.strip(),
        "ano_modelo": int(ano_modelo),
        "categoria": categoria,
        "custo": round(float(custo), 2),
        "preco_venda": round(float(preco_venda), 2),
        "valor_diaria": round(float(valor_diaria), 2),
    }


def listar_veiculos(
    *,
    status: str | None = None,
    somente_ativos: bool = True,
    sb: Client | None = None,
) -> list[dict[str, Any]]:
    try:
        q = _client(sb).table("veiculos").select("*").order("created_at", desc=True)
        if somente_ativos:
            q = q.eq("ativo", True)
        if status:
            q = q.eq("status", status)
        return q.execute().data or []
    except Exception as exc:
        raise traduzir_erro_banco(exc) from exc


def criar_veiculo_manual(
    *,
    placa: str,
    chassi: str,
    marca: str,
    modelo: str,
    ano_modelo: int,
    categoria: str,
    cor: str | None,
    custo: float,
    preco_venda: float,
    valor_diaria: float,
    usuario_email: str,
    sb: Client | None = None,
) -> dict[str, Any]:
    """Cadastro manual de veículo no pátio (sem lançamento de despesa).

    Para compras de frota com integração financeira, use `registrar_aquisicao`.
    """
    dados = _validar_dados_veiculo(
        placa=placa,
        chassi=chassi,
        marca=marca,
        modelo=modelo,
        ano_modelo=ano_modelo,
        categoria=categoria,
        custo=custo,
        preco_venda=preco_venda,
        valor_diaria=valor_diaria,
    )
    dados["cor"] = (cor or "").strip() or None
    dados["status"] = "Disponível"

    client = _client(sb)
    try:
        resp = client.table("veiculos").insert(dados).execute()
        veiculo = resp.data[0]
    except Exception as exc:
        raise traduzir_erro_banco(exc) from exc

    # Registra auditoria de entrada manual no pátio
    executar_rpc(
        "fn_auditar",
        {
            "p_acao": "CADASTRO_VEICULO",
            "p_modulos": ["Pátio"],
            "p_entidade": "veiculos",
            "p_entidade_id": veiculo["id"],
            "p_detalhes": {"placa": veiculo["placa"], "modelo": f"{veiculo['marca']} {veiculo['modelo']}"},
            "p_usuario_email": usuario_email,
        },
        client=client,
    )
    return veiculo


def atualizar_veiculo(
    veiculo_id: int,
    *,
    marca: str,
    modelo: str,
    ano_modelo: int,
    categoria: str,
    cor: str | None,
    custo: float,
    preco_venda: float,
    valor_diaria: float,
    sb: Client | None = None,
) -> dict[str, Any]:
    """Atualiza dados cadastrais/comerciais de um veículo sem burlar a máquina de status."""
    if not marca.strip() or not modelo.strip():
        raise DatabaseError("Marca e modelo são obrigatórios.")
    if custo <= 0 or preco_venda <= 0 or valor_diaria <= 0:
        raise DatabaseError("Valores financeiros devem ser maiores que zero.")

    try:
        resp = (
            _client(sb)
            .table("veiculos")
            .update(
                {
                    "marca": marca.strip(),
                    "modelo": modelo.strip(),
                    "ano_modelo": int(ano_modelo),
                    "categoria": categoria,
                    "cor": (cor or "").strip() or None,
                    "custo": round(float(custo), 2),
                    "preco_venda": round(float(preco_venda), 2),
                    "valor_diaria": round(float(valor_diaria), 2),
                }
            )
            .eq("id", veiculo_id)
            .execute()
        )
        return resp.data[0]
    except Exception as exc:
        raise traduzir_erro_banco(exc) from exc


def alterar_manutencao(
    *,
    veiculo_id: int,
    enviar: bool,
    usuario_email: str,
    sb: Client | None = None,
) -> dict[str, Any]:
    """Transação: move veículo entre `Disponível` e `Manutenção` com auditoria."""
    return executar_rpc(
        "fn_alterar_manutencao",
        {"p_veiculo_id": int(veiculo_id), "p_enviar": bool(enviar), "p_usuario_email": usuario_email},
        client=sb,
    )


def listar_historico_status(veiculo_id: int | None = None, sb: Client | None = None) -> list[dict[str, Any]]:
    try:
        q = _client(sb).table("historico_status_veiculo").select("*").order("created_at", desc=True).limit(100)
        if veiculo_id is not None:
            q = q.eq("veiculo_id", veiculo_id)
        return q.execute().data or []
    except Exception as exc:
        raise traduzir_erro_banco(exc) from exc


# =====================================================================
# 4. AQUISIÇÕES (COMPRAS) · Transação Compras -> Pátio -> Financeiro
# =====================================================================

def registrar_aquisicao(
    *,
    fornecedor_id: int,
    placa: str,
    chassi: str,
    marca: str,
    modelo: str,
    ano_modelo: int,
    categoria: str,
    cor: str | None,
    valor_compra: float,
    preco_venda: float,
    valor_diaria: float,
    nota_fiscal: str,
    data_vencimento: date,
    usuario_email: str,
    sb: Client | None = None,
) -> dict[str, Any]:
    """Transação atômica (PL/pgSQL `fn_registrar_aquisicao`):

    1. Insere o veículo em `veiculos` com status `Disponível`;
    2. Registra a compra em `aquisicoes`;
    3. Lança conta a pagar (`PAGAR` / `AQUISICAO`) em `contas_financeiras`;
    4. Grava trilha de auditoria (`Compras -> Pátio -> Financeiro`).
    """
    dados = _validar_dados_veiculo(
        placa=placa,
        chassi=chassi,
        marca=marca,
        modelo=modelo,
        ano_modelo=ano_modelo,
        categoria=categoria,
        custo=valor_compra,
        preco_venda=preco_venda,
        valor_diaria=valor_diaria,
    )
    if not nota_fiscal.strip():
        raise DatabaseError("Informe o número da nota fiscal.")

    return executar_rpc(
        "fn_registrar_aquisicao",
        {
            "p_fornecedor_id": int(fornecedor_id),
            "p_placa": dados["placa"],
            "p_chassi": dados["chassi"],
            "p_marca": dados["marca"],
            "p_modelo": dados["modelo"],
            "p_ano_modelo": dados["ano_modelo"],
            "p_categoria": dados["categoria"],
            "p_cor": (cor or "").strip() or None,
            "p_valor_compra": dados["custo"],
            "p_preco_venda": dados["preco_venda"],
            "p_valor_diaria": dados["valor_diaria"],
            "p_nota_fiscal": nota_fiscal.strip(),
            "p_data_vencimento": data_vencimento.isoformat(),
            "p_usuario_email": usuario_email,
        },
        client=sb,
    )


def listar_aquisicoes(sb: Client | None = None) -> list[dict[str, Any]]:
    try:
        return (
            _client(sb)
            .table("vw_aquisicoes_detalhadas")
            .select("*")
            .order("created_at", desc=True)
            .execute()
            .data
            or []
        )
    except Exception as exc:
        raise traduzir_erro_banco(exc) from exc


# =====================================================================
# 5. COMERCIAL · Vendas, Locações e Devoluções (Transações RPC)
# =====================================================================

def registrar_venda(
    *,
    cliente_id: int,
    veiculo_id: int,
    valor: float,
    forma_pagamento: str,
    data_vencimento: date,
    usuario_email: str,
    sb: Client | None = None,
) -> dict[str, Any]:
    """Transação atômica (PL/pgSQL `fn_registrar_venda`):

    1. Trava o veículo (`FOR UPDATE`) e exige status `Disponível`;
    2. Altera o veículo para `Vendido` (bloqueando novas operações);
    3. Insere o registro em `operacoes_comerciais` (`tipo = 'VENDA'`);
    4. Lança receita (`RECEBER` / `VENDA`) em `contas_financeiras`;
    5. Grava trilha de auditoria (`Comercial -> Pátio -> Financeiro`).
    """
    if valor <= 0:
        raise DatabaseError("O valor da venda deve ser maior que zero.")

    return executar_rpc(
        "fn_registrar_venda",
        {
            "p_cliente_id": int(cliente_id),
            "p_veiculo_id": int(veiculo_id),
            "p_valor": round(float(valor), 2),
            "p_forma_pagamento": forma_pagamento.strip(),
            "p_data_vencimento": data_vencimento.isoformat(),
            "p_usuario_email": usuario_email,
        },
        client=sb,
    )


def registrar_locacao(
    *,
    cliente_id: int,
    veiculo_id: int,
    qtd_diarias: int,
    data_inicio: date,
    data_vencimento: date,
    usuario_email: str,
    sb: Client | None = None,
) -> dict[str, Any]:
    """Transação atômica (PL/pgSQL `fn_registrar_locacao`):

    1. Trava o veículo (`FOR UPDATE`) e exige status `Disponível`;
    2. Altera o veículo para `Alugado`;
    3. Insere contrato `ATIVA` em `operacoes_comerciais` (`valor_total = diarias * valor_diaria`);
    4. Lança receita inicial (`RECEBER` / `LOCACAO`) em `contas_financeiras`;
    5. Grava trilha de auditoria (`Comercial -> Pátio -> Financeiro`).
    """
    if not (1 <= int(qtd_diarias) <= 365):
        raise DatabaseError("A quantidade de diárias deve estar entre 1 e 365.")

    return executar_rpc(
        "fn_registrar_locacao",
        {
            "p_cliente_id": int(cliente_id),
            "p_veiculo_id": int(veiculo_id),
            "p_qtd_diarias": int(qtd_diarias),
            "p_data_inicio": data_inicio.isoformat(),
            "p_data_vencimento": data_vencimento.isoformat(),
            "p_usuario_email": usuario_email,
        },
        client=sb,
    )


def registrar_devolucao(
    *,
    operacao_id: int,
    data_devolucao: date,
    valor_avarias: float,
    observacoes: str | None,
    data_vencimento: date,
    usuario_email: str,
    sb: Client | None = None,
) -> dict[str, Any]:
    """Transação atômica (PL/pgSQL `fn_registrar_devolucao`):

    1. Trava o contrato `ATIVA` e o veículo `Alugado`;
    2. Calcula multa de atraso (R$ 150,00/dia após data prevista) + avarias;
    3. Encerra o contrato (`status = 'ENCERRADA'`) e retorna o veículo para `Disponível`;
    4. Se houver multa ou avaria, lança receita extra (`RECEBER` / `MULTA_AVARIA`) no financeiro;
    5. Grava trilha de auditoria.
    """
    if valor_avarias < 0:
        raise DatabaseError("O valor de avarias não pode ser negativo.")

    return executar_rpc(
        "fn_registrar_devolucao",
        {
            "p_operacao_id": int(operacao_id),
            "p_data_devolucao": data_devolucao.isoformat(),
            "p_valor_avarias": round(float(valor_avarias), 2),
            "p_observacoes": (observacoes or "").strip() or None,
            "p_data_vencimento": data_vencimento.isoformat(),
            "p_usuario_email": usuario_email,
        },
        client=sb,
    )


def listar_operacoes(
    *,
    tipo: str | None = None,
    status: str | None = None,
    sb: Client | None = None,
) -> list[dict[str, Any]]:
    try:
        q = _client(sb).table("vw_operacoes_detalhadas").select("*").order("created_at", desc=True)
        if tipo:
            q = q.eq("tipo", tipo)
        if status:
            q = q.eq("status", status)
        return q.execute().data or []
    except Exception as exc:
        raise traduzir_erro_banco(exc) from exc


# =====================================================================
# 6. FINANCEIRO (LIVRO-RAZÃO) E AUDITORIA
# =====================================================================

def listar_contas(
    *,
    tipo: str | None = None,
    situacao: str | None = None,
    categoria: str | None = None,
    sb: Client | None = None,
) -> list[dict[str, Any]]:
    try:
        q = _client(sb).table("vw_livro_razao").select("*").order("created_at", desc=True)
        if tipo:
            q = q.eq("tipo", tipo)
        if situacao:
            q = q.eq("situacao", situacao)
        if categoria:
            q = q.eq("categoria", categoria)
        return q.execute().data or []
    except Exception as exc:
        raise traduzir_erro_banco(exc) from exc


def baixar_conta(
    *,
    conta_id: int,
    data_baixa: date,
    usuario_email: str,
    sb: Client | None = None,
) -> dict[str, Any]:
    """Transação: marca conta `PAGAR` como `PAGO` ou `RECEBER` como `RECEBIDO`."""
    return executar_rpc(
        "fn_baixar_conta",
        {
            "p_conta_id": int(conta_id),
            "p_data_baixa": data_baixa.isoformat(),
            "p_usuario_email": usuario_email,
        },
        client=sb,
    )


def listar_auditoria(limite: int = 50, sb: Client | None = None) -> list[dict[str, Any]]:
    try:
        return (
            _client(sb)
            .table("auditoria")
            .select("*")
            .order("created_at", desc=True)
            .limit(limite)
            .execute()
            .data
            or []
        )
    except Exception as exc:
        raise traduzir_erro_banco(exc) from exc


def verificar_consistencia(sb: Client | None = None) -> list[dict[str, Any]]:
    try:
        return _client(sb).table("vw_verificacao_consistencia").select("*").execute().data or []
    except Exception as exc:
        raise traduzir_erro_banco(exc) from exc


# =====================================================================
# 7. CARGA DE DEMONSTRAÇÃO (usa exclusivamente as regras transacionais)
# =====================================================================

def popular_dados_demonstracao(usuario_email: str, sb: Client | None = None) -> dict[str, int]:
    """Popula um cenário realista inicial somente se o banco ainda estiver vazio.

    Todas as operações passam pelas funções RPC reais, garantindo consistência
    entre Pátio, Comercial, Aquisições, Financeiro e Auditoria.
    """
    client = _client(sb)
    if listar_veiculos(somente_ativos=False, sb=client) or listar_clientes(sb=client):
        raise DatabaseError("O banco já possui registros. A carga inicial só roda em base vazia.")

    hoje = date.today()

    clientes = [
        criar_cliente(nome="Ana Beatriz Souza", cpf="52998224725", cnh="10293847561", telefone="(87) 99812-3401", email="ana.souza@email.com", sb=client),
        criar_cliente(nome="Carlos Eduardo Lima", cpf="11144477735", cnh="20394857612", telefone="(87) 99654-1120", email="carlos.lima@email.com", sb=client),
        criar_cliente(nome="Fernanda Oliveira Ramos", cpf="39053344705", cnh="30495867123", telefone="(81) 99123-4455", email="fernanda.ramos@email.com", sb=client),
    ]

    fornecedores = [
        criar_fornecedor(razao_social="Toyota do Brasil Ltda.", cnpj="11222333000181", contato="Ricardo Tanaka", telefone="(11) 4390-5100", sb=client),
        criar_fornecedor(razao_social="Volkswagen do Brasil S.A.", cnpj="11444777000161", contato="Patrícia Weber", telefone="(11) 4347-2355", sb=client),
        criar_fornecedor(razao_social="Stellantis Brasil (Fiat · Jeep)", cnpj="19131243000197", contato="Marco Bianchi", telefone="(31) 2123-4000", sb=client),
    ]

    frota = [
        (fornecedores[0]["id"], "RTA1B23", "9BR1RTA1B23100001", "Toyota", "Corolla XEi 2.0", 2025, "Sedan", "Prata", 118000, 142900, 290, "NF-000101"),
        (fornecedores[0]["id"], "RTA2C34", "9BR1RTA2C34100002", "Toyota", "Hilux SRX 2.8 4x4", 2025, "Picape", "Branco", 245000, 294900, 460, "NF-000102"),
        (fornecedores[1]["id"], "VWB3D45", "9BW1VWB3D45100003", "Volkswagen", "Nivus Highline TSI", 2025, "SUV", "Cinza", 112000, 134900, 260, "NF-000103"),
        (fornecedores[1]["id"], "VWB4E56", "9BW1VWB4E56100004", "Volkswagen", "Polo Highline TSI", 2024, "Hatch", "Preto", 82000, 99900, 195, "NF-000104"),
        (fornecedores[2]["id"], "SFT5F67", "9BD1SFT5F67100005", "Fiat", "Toro Volcano Diesel", 2025, "Picape", "Vermelho", 148000, 174900, 330, "NF-000105"),
        (fornecedores[2]["id"], "SJP6G78", "98M1SJP6G78100006", "Jeep", "Compass Limited T270", 2025, "SUV", "Verde", 176000, 209900, 390, "NF-000106"),
    ]
    aqs = []
    for fid, placa, chassi, marca, modelo, ano, cat, cor, custo, venda, diaria, nf in frota:
        aqs.append(
            registrar_aquisicao(
                fornecedor_id=fid,
                placa=placa,
                chassi=chassi,
                marca=marca,
                modelo=modelo,
                ano_modelo=ano,
                categoria=cat,
                cor=cor,
                valor_compra=custo,
                preco_venda=venda,
                valor_diaria=diaria,
                nota_fiscal=nf,
                data_vencimento=hoje + timedelta(days=30),
                usuario_email=usuario_email,
                sb=client,
            )
        )

    # 1 venda concluída (com baixa recebida)
    venda = registrar_venda(
        cliente_id=clientes[0]["id"],
        veiculo_id=aqs[0]["veiculo_id"],
        valor=142900,
        forma_pagamento="PIX",
        data_vencimento=hoje,
        usuario_email=usuario_email,
        sb=client,
    )
    baixar_conta(conta_id=venda["conta_id"], data_baixa=hoje, usuario_email=usuario_email, sb=client)

    # 1 locação ativa em atraso (pronta para testar Devolução com multa!)
    registrar_locacao(
        cliente_id=clientes[1]["id"],
        veiculo_id=aqs[2]["veiculo_id"],
        qtd_diarias=3,
        data_inicio=hoje - timedelta(days=5),
        data_vencimento=hoje - timedelta(days=5),
        usuario_email=usuario_email,
        sb=client,
    )

    # 1 locação ativa dentro do prazo
    registrar_locacao(
        cliente_id=clientes[2]["id"],
        veiculo_id=aqs[4]["veiculo_id"],
        qtd_diarias=5,
        data_inicio=hoje,
        data_vencimento=hoje,
        usuario_email=usuario_email,
        sb=client,
    )

    # 1 veículo em manutenção
    alterar_manutencao(veiculo_id=aqs[5]["veiculo_id"], enviar=True, usuario_email=usuario_email, sb=client)

    return {"clientes": len(clientes), "fornecedores": len(fornecedores), "veiculos": len(aqs)}
