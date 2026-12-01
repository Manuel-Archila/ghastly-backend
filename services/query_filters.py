"""Filtros de query compartidos por todo lo que reporta sobre transacciones.

Hay movimientos que cambian un saldo pero no son plata que entró ni que se
gastó:
- CLAUDE.md regla de negocio 1: las transferencias entre cuentas propias.
- Caso de negocio 9: el ajuste de saldo (`is_adjustment`), que solo corrige
  la diferencia contra el banco — contarlo como gasto o ingreso del mes en
  que se cuadra ensuciaría ese mes entero.

`exclude_non_flows()` es el único lugar que aplica ese filtro — todo query
de reporte, presupuesto o ingreso esperado pasa por aquí. Si escribís un
reporte nuevo y no lo usás, el reporte está mal. Los saldos (el ledger de
cada cuenta) NO pasan por aquí: ahí sí cuenta todo.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Select

from storage.models.transaction import Transaction


def exclude_non_flows(stmt: Select[Any]) -> Select[Any]:
    return stmt.where(Transaction.kind != "transfer", Transaction.is_adjustment.is_(False))
