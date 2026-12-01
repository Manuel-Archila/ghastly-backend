-- V1_12__transactions_is_adjustment.sql
-- Caso de negocio 9 (ajuste de saldo): el movimiento que crea
-- POST /accounts/{id}/adjust corrige un saldo, no es plata que entró ni que
-- se gastó. Antes se contaba como gasto/ingreso del mes en que se hacía (su
-- fecha es siempre "hoy"), así que cuadrar las cuentas el día 1 ensuciaba el
-- mes entero: dashboard, presupuesto, tasa de ahorro, ingreso esperado y
-- anomalías. Ahora queda marcado y `query_filters.exclude_non_flows()` lo
-- deja fuera de todo reporte, igual que a las transferencias. Sí sigue
-- contando para los saldos (el ledger de cada cuenta no pasa por ese filtro).
--
-- Solo lo pone el servidor: ningún schema de entrada lo acepta.

ALTER TABLE transactions ADD COLUMN is_adjustment BOOLEAN NOT NULL DEFAULT false;

-- Las que ya existían: todo gasto/ingreso en una categoría "Ajuste de saldo"
-- (la reservada que usa el ajuste, o una creada a mano con ese nombre para
-- cuadrar saldos con fecha pasada).
UPDATE transactions t
SET is_adjustment = true
FROM categories c
WHERE t.category_id = c.id
  AND c.name = 'Ajuste de saldo'
  AND t.kind IN ('expense', 'income');
