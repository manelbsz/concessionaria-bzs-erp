# core/validators.py
"""Validadores e formatadores puros (sem dependência de Streamlit ou banco)."""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal

CATEGORIAS_VEICULO: tuple[str, ...] = (
    "Hatch",
    "Sedan",
    "SUV",
    "Picape",
    "Utilitário",
    "Esportivo",
    "Elétrico",
)

STATUS_VEICULO: tuple[str, ...] = (
    "Disponível",
    "Alugado",
    "Vendido",
    "Manutenção",
)

FORMAS_PAGAMENTO: tuple[str, ...] = (
    "PIX",
    "Transferência (TED)",
    "Cartão de Crédito",
    "Financiamento Bancário",
    "Boleto Bancário",
)

MULTA_ATRASO_POR_DIA: float = 150.00
TAXA_AVARIA_PADRAO: float = 2500.00

_RE_PLACA = re.compile(r"^[A-Z]{3}[0-9][A-Z0-9][0-9]{2}$")
# Padrão ISO 3779 para VIN (17 caracteres alfanuméricos, sem I, O e Q)
_RE_CHASSI = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")


def somente_digitos(valor: str | None) -> str:
    return re.sub(r"\D", "", str(valor or ""))


def normalizar_alnum(valor: str | None) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", str(valor or "")).upper()


def _dv_cpf(base: str) -> int:
    peso = len(base) + 1
    soma = sum(int(d) * (peso - i) for i, d in enumerate(base))
    resto = (soma * 10) % 11
    return 0 if resto == 10 else resto


def validar_cpf(cpf: str) -> bool:
    """Valida CPF com 11 dígitos e dígitos verificadores oficiais."""
    c = somente_digitos(cpf)
    if len(c) != 11 or len(set(c)) == 1:
        return False
    d1 = _dv_cpf(c[:9])
    d2 = _dv_cpf(c[:9] + str(d1))
    return c.endswith(f"{d1}{d2}")


def _dv_cnpj(base: str, pesos: tuple[int, ...]) -> int:
    soma = sum(int(d) * p for d, p in zip(base, pesos))
    resto = soma % 11
    return 0 if resto < 2 else 11 - resto


def validar_cnpj(cnpj: str) -> bool:
    """Valida CNPJ com 14 dígitos e dígitos verificadores oficiais."""
    c = somente_digitos(cnpj)
    if len(c) != 14 or len(set(c)) == 1:
        return False
    p1 = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
    p2 = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
    d1 = _dv_cnpj(c[:12], p1)
    d2 = _dv_cnpj(c[:12] + str(d1), p2)
    return c.endswith(f"{d1}{d2}")


def validar_cnh(cnh: str) -> bool:
    return len(somente_digitos(cnh)) == 11


def validar_placa(placa: str) -> bool:
    return bool(_RE_PLACA.match(normalizar_alnum(placa)))


def validar_chassi(chassi: str) -> bool:
    return bool(_RE_CHASSI.match(normalizar_alnum(chassi)))


def formatar_cpf(cpf: str | None) -> str:
    c = somente_digitos(cpf)
    if len(c) != 11:
        return str(cpf or "")
    return f"{c[:3]}.{c[3:6]}.{c[6:9]}-{c[9:]}"


def formatar_cnpj(cnpj: str | None) -> str:
    c = somente_digitos(cnpj)
    if len(c) != 14:
        return str(cnpj or "")
    return f"{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:]}"


def formatar_brl(valor: float | int | Decimal | None) -> str:
    v = float(valor or 0)
    texto = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {texto}"


def formatar_data(valor: date | datetime | str | None) -> str:
    if not valor:
        return "—"
    if isinstance(valor, datetime):
        return valor.strftime("%d/%m/%Y %H:%M")
    if isinstance(valor, date):
        return valor.strftime("%d/%m/%Y")
    s = str(valor)
    try:
        if len(s) == 10:
            return date.fromisoformat(s).strftime("%d/%m/%Y")
        return datetime.fromisoformat(s.replace("Z", "+00:00")).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return s
