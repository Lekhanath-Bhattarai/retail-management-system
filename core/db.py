"""Database helpers shared by the service layer."""

from contextlib import contextmanager

from django.db import connection, transaction

# Connection-level setting read by the audit trigger (core_audit_row).
AUDIT_USER_SETTING = "rms.user_id"


def set_audit_user(user_id) -> None:
    """Tell the database which Django user is acting on this connection."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT set_config(%s, %s, false)",
            [AUDIT_USER_SETTING, "" if user_id is None else str(user_id)],
        )


def advisory_lock(namespace: str, key) -> None:
    """Transaction-scoped lock that serializes work on one logical record."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
            [f"rms:{namespace}:{key}"],
        )


@contextmanager
def ledger_transaction():
    """
    Atomic block for any write to the sales/stock ledger.

    Sale consistency is checked by DEFERRABLE constraint triggers. They are
    deferred while the service inserts the sale, its lines, movements and
    payments, then forced to run with SET CONSTRAINTS ALL IMMEDIATE before the
    block ends, so a violation always surfaces here (also inside tests, whose
    outer transaction never commits). Nested calls join the outer block.
    """
    depth = getattr(connection, "_rms_ledger_depth", 0)
    with transaction.atomic():
        if depth == 0:
            with connection.cursor() as cursor:
                cursor.execute("SET CONSTRAINTS ALL DEFERRED")
        connection._rms_ledger_depth = depth + 1
        try:
            yield
            if depth == 0:
                with connection.cursor() as cursor:
                    cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        finally:
            connection._rms_ledger_depth = depth
