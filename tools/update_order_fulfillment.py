"""Apply the order-fulfillment changes to an existing v1.0 or v1.1 database."""

import argparse
from contextlib import closing
from pathlib import Path
import re

import pyodbc


ROOT = Path(__file__).resolve().parents[1]
STAGE2_ORDERS = "sql/stage2/11b_order_migration.sql"


def definition(file, kind, name):
    source = (ROOT / file).read_text(encoding="utf-8-sig")
    pattern = rf"(?ms)^(?:CREATE OR ALTER|CREATE|ALTER) ({kind} dbo\.{name}\b.*?)(?=^GO\b)"
    match = re.search(pattern, source)
    if not match:
        raise RuntimeError(f"Missing definition: {file} / {name}")
    return "CREATE OR ALTER " + match[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", required=True)
    parser.add_argument("--database", required=True)
    args = parser.parse_args()
    if any(char in args.server + args.database for char in ";{}"):
        parser.error("Server and database values cannot contain connection-string delimiters.")
    connection = (
        f"DRIVER={{ODBC Driver 18 for SQL Server}};SERVER={args.server};DATABASE={args.database};"
        "Trusted_Connection=yes;TrustServerCertificate=yes;"
    )
    with closing(pyodbc.connect(connection, timeout=5)) as conn:
        if conn.execute("SELECT DB_NAME()").fetchval() != args.database:
            raise RuntimeError("The server selected a different database.")
        versions = {row[0] for row in conn.execute("SELECT version_code FROM dbo.SchemaVersion")}
        if not versions.intersection({"v1.0", "v1.1"}):
            raise RuntimeError("This update requires a migrated v1.0 or v1.1 database.")
        guest_order_file = "sql/stage3/21b_order_programmability.sql" if "v1.1" in versions else STAGE2_ORDERS
        conn.execute("SET XACT_ABORT ON; SET ANSI_NULLS ON; SET QUOTED_IDENTIFIER ON;")
        conn.execute("""IF COL_LENGTH(N'dbo.SalesOrder', N'delivery_address') IS NULL
            ALTER TABLE dbo.SalesOrder ADD delivery_address NVARCHAR(200) NULL;""")
        for file, kind, name in (
            ("sql/stage1/05_order_constraints_crud.sql", "PROCEDURE", "sp_pick_up_order"),
            ("sql/stage1/07b_order_views_queries.sql", "VIEW", "v_pickup_board"),
            (guest_order_file, "PROCEDURE", "sp_customer_place_order"),
            (STAGE2_ORDERS, "PROCEDURE", "sp_customer_list_orders"),
            (STAGE2_ORDERS, "PROCEDURE", "sp_list_my_deliveries"),
            ("sql/stage2/11b_customer_cancel_order.sql", "PROCEDURE", "sp_customer_cancel_order"),
        ):
            conn.execute(definition(file, kind, name))
        conn.execute("""
            REVOKE EXECUTE ON dbo.sp_pick_up_order FROM role_packer;
            GRANT EXECUTE ON dbo.sp_pick_up_order TO role_waiter;
            GRANT EXECUTE ON dbo.sp_customer_cancel_order TO cust_app;

            DECLARE @packer BIGINT = (SELECT business_role_id FROM dbo.BusinessRole WHERE role_code='packer'),
                    @waiter BIGINT = (SELECT business_role_id FROM dbo.BusinessRole WHERE role_code='waiter');
            IF NOT EXISTS (SELECT 1 FROM dbo.RolePermission
                           WHERE business_role_id=@waiter AND permission_code='sp_pick_up_order')
                UPDATE dbo.RolePermission SET business_role_id=@waiter
                WHERE business_role_id=@packer AND permission_code='sp_pick_up_order';
            ELSE
                DELETE dbo.RolePermission
                WHERE business_role_id=@packer AND permission_code='sp_pick_up_order';
            UPDATE dbo.Permission SET permission_name=N'确认自取' WHERE permission_code='sp_pick_up_order';
        """)
        conn.commit()
    print(f"Updated order fulfillment in {args.database}.")


if __name__ == "__main__":
    main()
