"""销售报表页面（A）：日期区间 + 汇总 + 商品明细，只读。"""

from __future__ import annotations

from datetime import date

from flask import Blueprint, render_template, request

from app.auth import current_employee_session, login_required
from app.common.errors import AppError
from app.common.page_messages import page_message
from app.reports import service

bp = Blueprint("reports", __name__, url_prefix="/reports")


@bp.get("/sales")
@login_required
def sales():
    start = (request.args.get("start") or "").strip()
    end = (request.args.get("end") or "").strip()
    if not start and not end:
        start = end = date.today().isoformat()

    summary, items, error = None, [], None
    if request.args:
        try:
            data = service.sales_report(current_employee_session(), start, end)
            summary, items = data["summary"], data["items"]
        except AppError as err:
            # 页面只显示归类后的提示；原始 SQL 消息留在日志
            error = page_message(err, "sales")

    return render_template(
        "reports/sales.html",
        start=start,
        end=end,
        summary=summary,
        items=items,
        error=error,
    )

@bp.get("/forecast")
@login_required
def forecast():
    from app.auth.dao import fetch_employee_context
    from app.reports.forecast import dashboard

    credentials = current_employee_session()
    employees, roles, permissions = fetch_employee_context(credentials)
    if (not employees or employees[0]["job_code"] != "STORE_MANAGER"
            or not any(r["role_code"] == "store_manager" for r in roles)
            or not any(p["permission_code"] == "sp_sales_report" for p in permissions)):
        raise AppError("E_FORBIDDEN")
    try:
        data = dashboard(credentials, request.args.get("product", ""))
    except (OSError, ValueError, KeyError, IndexError):
        raise AppError("E_INTERNAL") from None
    return render_template("reports/forecast.html", **data), 200, {"Cache-Control": "no-store"}
