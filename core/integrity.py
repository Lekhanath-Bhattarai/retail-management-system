"""
Full-database integrity checks, run by `manage.py verify_integrity`
(nightly, and before every backup is trusted). Each check is plain SQL so
it can also be run by hand from psql years from now.
"""

from dataclasses import dataclass, field

from django.db import connection, transaction

# (chain name, table). Chain names are written into every row hash; never rename them.
CHAINS = [
    ("stock_movement", "inventory_stockmovement"),
    ("sale", "sales_sale"),
    ("sale_line", "sales_salelineitem"),
    ("sale_void", "sales_salevoid"),
    ("payment", "sales_payment"),
    ("audit_log", "core_auditlog"),
]

APP_ROLE = "rms_app"
APP_ROLE_FORBIDDEN = [
    # (table, privilege) the runtime role must never hold
    *[(table, priv) for _, table in CHAINS for priv in ("UPDATE", "DELETE", "TRUNCATE")],
    ("core_auditlog", "INSERT"),
    ("core_documentsequence", "INSERT"),
    ("core_documentsequence", "UPDATE"),
    ("core_documentsequence", "DELETE"),
    ("core_fiscalyear", "UPDATE"),
    ("core_fiscalyear", "DELETE"),
]


@dataclass
class IntegrityReport:
    problems: list[str] = field(default_factory=list)
    chain_heads: dict[str, tuple[int, str]] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.problems


def _rows(sql, params=None):
    with connection.cursor() as cursor:
        cursor.execute(sql, params or [])
        return cursor.fetchall()


def check_chains(report: IntegrityReport) -> None:
    for chain, table in CHAINS:
        for seq, problem in _rows("SELECT out_seq, out_problem FROM core_verify_chain(%s, %s::regclass)", [chain, table]):
            report.problems.append(f"[{chain}] row #{seq}: {problem}")
        head = _rows(f"SELECT chain_seq, row_hash FROM {table} ORDER BY chain_seq DESC LIMIT 1")
        report.chain_heads[chain] = head[0] if head else (0, "")
        report.counts[chain] = head[0][0] if head else 0


def check_stock(report: IntegrityReport) -> None:
    for sku, cached, ledger in _rows(
        """
        SELECT p.sku, p.current_stock, coalesce(sum(m.quantity_change), 0)
          FROM inventory_product p
          LEFT JOIN inventory_stockmovement m ON m.product_id = p.id
         GROUP BY p.id
        HAVING p.current_stock <> coalesce(sum(m.quantity_change), 0)
        """
    ):
        report.problems.append(f"[stock] {sku}: stored stock {cached} but ledger total is {ledger}")

    for sku, seq, prev, expected in _rows(
        """
        SELECT sku, chain_seq, previous_quantity, expected FROM (
            SELECT p.sku, m.chain_seq, m.previous_quantity,
                   coalesce(lag(m.new_quantity) OVER (PARTITION BY m.product_id ORDER BY m.chain_seq), 0) AS expected
              FROM inventory_stockmovement m JOIN inventory_product p ON p.id = m.product_id
        ) x WHERE previous_quantity <> expected
        """
    ):
        report.problems.append(
            f"[stock] {sku}: movement #{seq} starts at {prev} but the previous movement ended at {expected}"
        )


def check_sales(report: IntegrityReport) -> None:
    for bill, problem in _rows(
        "SELECT bill_number, p FROM (SELECT bill_number, sales_sale_problems(id) AS p FROM sales_sale) x WHERE p IS NOT NULL"
    ):
        report.problems.append(f"[sale] {bill}: {problem}")


def check_bill_numbers(report: IntegrityReport) -> None:
    for code, count, low, high, counter in _rows(
        """
        SELECT fy.code, count(s.id), min(s.bill_seq), max(s.bill_seq), max(ds.last_value)
          FROM core_fiscalyear fy
          JOIN sales_sale s ON s.fiscal_year_id = fy.id
          LEFT JOIN core_documentsequence ds ON ds.fiscal_year_id = fy.id AND ds.name = 'sale'
         GROUP BY fy.code
        """
    ):
        if low != 1 or high != count:
            report.problems.append(
                f"[bill numbers] FY {code}: {count} bills but numbers run {low}..{high} (gap or duplicate)"
            )
        if counter != high:
            report.problems.append(f"[bill numbers] FY {code}: counter is {counter} but last bill is {high}")


def check_app_role(report: IntegrityReport) -> None:
    if not _rows("SELECT 1 FROM pg_roles WHERE rolname = %s", [APP_ROLE]):
        return
    for table, privilege in APP_ROLE_FORBIDDEN:
        if _rows("SELECT has_table_privilege(%s, %s, %s)", [APP_ROLE, table, privilege])[0][0]:
            report.problems.append(f"[privileges] {APP_ROLE} has {privilege} on {table}")
    if _rows("SELECT has_column_privilege(%s, 'inventory_product', 'current_stock', 'UPDATE')", [APP_ROLE])[0][0]:
        report.problems.append(f"[privileges] {APP_ROLE} can write inventory_product.current_stock")


def verify_all() -> IntegrityReport:
    report = IntegrityReport()
    # One snapshot for every check, so a sale committing mid-run can't cause a false alarm.
    outermost = not connection.in_atomic_block
    with transaction.atomic():
        with connection.cursor() as cursor:
            if outermost:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            cursor.execute("SET LOCAL statement_timeout = 0")
        check_chains(report)
        check_stock(report)
        check_sales(report)
        check_bill_numbers(report)
        check_app_role(report)
    return report
