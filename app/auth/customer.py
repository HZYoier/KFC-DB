"""Customer entry, menu and order lookup using existing customer procedures."""
from __future__ import annotations

from hmac import compare_digest

from flask import redirect, render_template, request, session, url_for

from app.auth import customer_service
from app.auth.routes import bp
from app.common.csrf import token
from app.common.errors import AppError
from app.common.page_messages import page_message

_RECENT_ORDER_LIMIT = 8


def _customer_page(template, **context):
    return render_template(f"customer/{template}.html",
                           csrf=token("customer_csrf"), **context)


def _require_token():
    expected = session.get("customer_csrf", "")
    received = request.form.get("csrf", "")
    if not expected or not compare_digest(expected.encode(), received.encode()):
        raise AppError("E_FORBIDDEN")


def _select_mobile(mobile):
    if session.get("customer_mobile") != mobile:
        session.pop("customer_last_order", None)
    session["customer_mobile"] = mobile


def _remember_order(mobile, pickup):
    entry = [mobile, pickup]
    entries = session.get("customer_order_history", [])
    session["customer_order_history"] = [
        entry, *(known for known in entries if known != entry)
    ][:_RECENT_ORDER_LIMIT]


def _lookup_history(mobile):
    mobile = customer_service.validate_mobile(mobile)
    pickups = [pickup for phone, pickup in session.get("customer_order_history", []) if phone == mobile]
    recent = session.get("customer_last_order")
    if recent and mobile == session.get("customer_mobile"):
        code = recent["pickup_code"] or recent["order_no"]
        if code not in pickups:
            pickups.append(code)
    orders = [
        order
        for pickup in pickups[:_RECENT_ORDER_LIMIT]
        for order in customer_service.list_orders(mobile, pickup)
    ]
    return sorted(orders, key=lambda order: order["order_id"], reverse=True)


def _menu(mobile, *, error=None, quantities=None):
    status = error.http_status if error else 200
    message = page_message(error, "menu") if error else None
    if error and error.sql_number == 53001:
        message = "这个手机号还没有顾客档案，请先返回入口注册。"
    if error and error.sql_number == 53002:
        message = "该顾客档案已停用，请联系门店。"
    try:
        products = customer_service.list_products()
    except AppError as err:
        products = []
        if not error:
            status = err.http_status
            message = err.user_message
    return _customer_page(
        "menu", mobile=mobile, products=products, error=message,
        fulfillment=session.get("customer_fulfillment", "PICKUP"),
        address=session.get("customer_delivery_address", ""),
        quantities=quantities or {}, recent=session.get("customer_last_order") if not error else None,
    ), status


@bp.get("/customer")
def customer_home():
    return _customer_page("index", mobile=session.get("customer_mobile", ""),
                          fulfillment=session.get("customer_fulfillment", "PICKUP"),
                          address=session.get("customer_delivery_address", ""))


@bp.post("/customer/continue")
def customer_continue():
    return _enter(register=False)


@bp.post("/customer/register")
def customer_register():
    return _enter(register=True)


def _enter(*, register):
    mobile = request.form.get("mobile", "")
    method = request.form.get("fulfillment", "PICKUP")
    address = request.form.get("delivery_address", "")
    try:
        _require_token()
        mobile = customer_service.validate_mobile(mobile)
        method, validated_address = customer_service.validate_fulfillment(method, address)
        if register and not customer_service.register(mobile):
            raise AppError("E_INTERNAL")
    except AppError as err:
        hint = "外送订单请填写有效的配送地址，最多 200 字。" if method == "DELIVERY" and err.code == "E_INPUT" else None
        return _customer_page("index", mobile=mobile, fulfillment=method, address=address,
                              error=err.user_message, hint=hint), err.http_status
    _select_mobile(mobile)
    session["customer_fulfillment"] = method
    if validated_address is None:
        session.pop("customer_delivery_address", None)
    else:
        session["customer_delivery_address"] = validated_address
    return redirect(url_for("auth.customer_menu"), code=303)


@bp.get("/customer/menu")
def customer_menu():
    mobile = session.get("customer_mobile")
    if not mobile:
        return redirect(url_for("auth.customer_home"))
    return _menu(mobile)


@bp.post("/customer/order")
def customer_order():
    mobile = session.get("customer_mobile")
    if not mobile:
        return redirect(url_for("auth.customer_home"), code=303)
    quantities = {}
    try:
        _require_token()
        for key, values in request.form.lists():
            if not key.startswith("qty_"):
                continue
            product_id = key[4:]
            if not product_id.isascii() or not product_id.isdecimal() or len(values) != 1:
                raise AppError("E_INPUT")
            quantity = values[0].strip() or "0"
            if not quantity.isascii() or not quantity.isdecimal() or len(quantity) > 10:
                raise AppError("E_INPUT")
            quantities[product_id] = quantity
        items = "\n".join(f"{pid} {qty}" for pid, qty in quantities.items() if int(qty))
        if session.get("customer_fulfillment") == "DELIVERY":
            rows = customer_service.place_order(
                mobile, items, "DELIVERY", session.get("customer_delivery_address", ""),
            )
        else:
            rows = customer_service.place_order(mobile, items)
    except AppError as err:
        return _menu(mobile, error=err, quantities=quantities)
    if not rows:
        return _menu(mobile, error=AppError("E_INTERNAL"), quantities=quantities)
    order = rows[0]
    session["customer_last_order"] = {
        "order_id": order.get("order_id"),
        "order_no": str(order["order_no"]),
        "pickup_code": order["pickup_code"],
        "total_amount": str(order["total_amount"]),
    }
    _remember_order(mobile, order["pickup_code"] or order["order_no"])
    return redirect(url_for("auth.customer_menu"), code=303)


@bp.route("/customer/orders", methods=["GET", "POST"])
def customer_list_orders():
    mobile = session.get("customer_mobile", "")
    pickup = ""
    if request.method == "POST":
        mobile = request.form.get("mobile", "")
        if request.form.get("view") != "history":
            pickup = request.form.get("pickup", "")
    elif request.args.get("latest") == "1" and session.get("customer_last_order") and mobile:
        recent = session["customer_last_order"]
        pickup = recent["pickup_code"] or recent["order_no"]
    elif not mobile:
        return _customer_page("orders", mobile=mobile, pickup=pickup)
    try:
        if request.method == "POST":
            _require_token()
        if not pickup.strip():
            return _order_result(mobile, "", _lookup_history(mobile), history=True)
        rows = customer_service.list_orders(mobile, pickup)
        if request.headers.get("X-Queue-Refresh") != "1":
            for order in rows:
                _remember_order(mobile.strip(), order["pickup_code"] or order["order_no"])
    except AppError as err:
        return _customer_page("orders", mobile=mobile, pickup=pickup, error=err.user_message), err.http_status
    return _order_result(mobile, pickup, rows)


def _order_result(mobile, pickup, rows, *, history=False, error=None, hint=None):
    response = render_template(
        "customer/orders.html", csrf=token("customer_csrf"),
        mobile=mobile, pickup=pickup, orders=rows, history=history,
        error=error.user_message if error else None, hint=hint,
    )
    return response, error.http_status if error else 200, {"Cache-Control": "no-store"}


@bp.post("/customer/orders/cancel")
def customer_cancel_order():
    mobile = request.form.get("mobile", "")
    pickup = request.form.get("pickup", "")
    history = request.form.get("view") == "history"
    try:
        _require_token()
        customer_service.cancel_order(mobile, pickup)
    except AppError as err:
        if err.sql_number == 53002:
            try:
                rows = _lookup_history(mobile) if history else customer_service.list_orders(mobile, pickup)
            except AppError:
                rows = []
            return _order_result(mobile, "" if history else pickup, rows, history=history, error=err,
                                 hint="顾客只能取消待付款的订单。已付款订单请联系门店。")
        return _customer_page("orders", mobile=mobile, pickup=pickup, error=err.user_message), err.http_status
    try:
        rows = _lookup_history(mobile) if history else customer_service.list_orders(mobile, pickup)
    except AppError as err:
        return _customer_page("orders", mobile=mobile, pickup=pickup, error=err.user_message), err.http_status
    return _order_result(mobile, "" if history else pickup, rows, history=history)
