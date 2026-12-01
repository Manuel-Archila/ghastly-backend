"""Caso de negocio 9: el ajuste de saldo corrige un saldo, no es gasto ni ingreso.

`POST /accounts/{id}/adjust` siempre fecha el movimiento hoy. Si contara como
flujo, cuadrar las cuentas el día 1 ensuciaría el mes entero (dashboard,
presupuesto, ingreso esperado). Sí tiene que mover el saldo y el patrimonio.
"""

import uuid
from typing import Any

from httpx import AsyncClient

from core.timezone import today_in_business_tz
from tests.api.helpers import (
    create_account,
    default_expense_category,
    register_and_login,
    register_and_login_with_device,
)


def _next_month() -> str:
    today = today_in_business_tz()
    year, month = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
    return f"{year:04d}-{month:02d}"


async def _adjust(
    client: AsyncClient, headers: dict[str, str], account_id: uuid.UUID, real_balance_cents: int
) -> dict[str, Any]:
    response = await client.post(
        f"/v1/accounts/{account_id}/adjust",
        json={"real_balance_cents": real_balance_cents, "note": "Cuadre con el banco"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()["data"]
    return data


async def _setup_with_adjustments(client: AsyncClient) -> tuple[dict[str, str], uuid.UUID]:
    """Una cuenta que sube Q1,000 por ajuste y una tarjeta cuya deuda sube Q300."""
    headers = await register_and_login(client)
    checking = await create_account(client, headers, initial_balance_cents=500_000, name="Cheques")
    card = await create_account(
        client, headers, account_type="credit_card", initial_balance_cents=0, name="Tarjeta"
    )
    await _adjust(client, headers, checking, 600_000)  # ingreso de ajuste
    await _adjust(client, headers, card, 30_000)  # gasto de ajuste (más deuda)
    return headers, checking


async def test_adjustment_is_flagged_and_regular_transaction_is_not(client: AsyncClient) -> None:
    headers = await register_and_login(client)
    account_id = await create_account(client, headers, initial_balance_cents=10_000)

    txn = await _adjust(client, headers, account_id, 12_000)
    assert txn["is_adjustment"] is True

    response = await client.post(
        "/v1/transactions",
        json={
            "id": str(uuid.uuid4()),
            "account_id": str(account_id),
            "kind": "expense",
            "category_id": str(await default_expense_category(client, headers)),
            "amount_cents": 1_000,
            "date": today_in_business_tz().isoformat(),
        },
        headers={**headers, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["transaction"]["is_adjustment"] is False


async def test_dashboard_cashflow_ignores_adjustments_but_net_worth_reflects_them(
    client: AsyncClient,
) -> None:
    headers, _ = await _setup_with_adjustments(client)

    response = await client.get("/v1/reports/dashboard", headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]

    assert data["cashflow"] == {"income_cents": 0, "expense_cents": 0, "net_cents": 0}
    assert data["top_categories"] == []
    # El saldo sí se movió: 600_000 en cheques - 30_000 de deuda en la tarjeta.
    assert data["net_worth"]["net_worth_cents"] == 570_000


async def test_by_category_and_stats_ignore_adjustments(client: AsyncClient) -> None:
    headers, checking = await _setup_with_adjustments(client)

    for kind in ("expense", "income"):
        response = await client.get(f"/v1/reports/by-category?kind={kind}", headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["data"]["items"] == []

    response = await client.get("/v1/transactions/stats", headers=headers)
    assert response.status_code == 200, response.text
    stats = response.json()["data"]
    assert stats["total_income_cents"] == 0
    assert stats["total_expense_cents"] == 0

    # El ajuste sigue apareciendo en la lista de movimientos de la cuenta.
    response = await client.get(f"/v1/transactions?account_id={checking}", headers=headers)
    assert [t["is_adjustment"] for t in response.json()["data"]["items"]] == [True]


async def test_budget_does_not_count_adjustment_as_spending(client: AsyncClient) -> None:
    headers, _ = await _setup_with_adjustments(client)
    response = await client.post(
        "/v1/budgets",
        json={"id": str(uuid.uuid4()), "name": "Mensual", "items": []},
        headers=headers,
    )
    assert response.status_code == 200, response.text

    response = await client.get("/v1/budgets/current", headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["unbudgeted"] == []
    assert data["total_spent_cents"] == 0


async def test_expected_income_does_not_count_adjustment(client: AsyncClient) -> None:
    headers, _ = await _setup_with_adjustments(client)

    response = await client.get(
        f"/v1/reports/expected-income?month={_next_month()}", headers=headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["previous_month_cents"] == 0


async def test_adjustment_reaches_sync_as_a_full_transaction(client: AsyncClient) -> None:
    headers, _device = await register_and_login_with_device(client)
    account_id = await create_account(client, headers, initial_balance_cents=10_000)
    txn = await _adjust(client, headers, account_id, 12_000)

    pull = await client.get("/v1/sync/pull?since=0", headers=headers)
    assert pull.status_code == 200, pull.text
    change = next(
        c
        for c in pull.json()["data"]["changes"]
        if c["entity_type"] == "transaction" and c["entity_id"] == txn["id"]
    )
    payload = change["payload"]
    assert payload["is_adjustment"] is True
    assert payload["date"] == today_in_business_tz().isoformat()
    assert payload["category_id"] == txn["category_id"]
    assert payload["currency"] == "GTQ"
    assert payload["amount_cents"] == 2_000
