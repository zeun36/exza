import os
import sqlite3
from flask import Flask, render_template, request, session, redirect

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "flowers.db")

# Единственное место, где задаются салоны самовывоза:
SALONS = ["Центральный", "Северный"]

app = Flask(__name__)
app.secret_key = "flowers_secret"


def lower_ru(text):
    return (text or "").casefold()


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.create_function("lower_ru", 1, lower_ru)
    return conn


@app.context_processor
def inject_globals():
    return {
        "salons": SALONS,
        "cart_count": sum(session.get("cart", {}).values()),
    }


# 1. КАТАЛОГ
@app.route("/")
def index():
    search = request.args.get("search", "")
    category = request.args.get("category", "")
    subcategory = request.args.get("subcategory", "")
    size = request.args.get("size", "")
    packaging = request.args.get("packaging", "")
    sort = request.args.get("sort", "")

    if not session.get("user_id"):
        search = category = subcategory = size = packaging = sort = ""

    conn = get_db()
    cursor = conn.cursor()
    query = """
        SELECT positions.*, products.name, products.category,
               products.subcategory, products.description, products.image,
               products.country, products.composition
        FROM positions
        JOIN products ON positions.product_id = products.id
        WHERE (lower_ru(products.name) LIKE ? OR lower_ru(products.description) LIKE ?)
          AND (? = '' OR products.category = ?)
          AND (? = '' OR products.subcategory = ?)
          AND (? = '' OR positions.size = ?)
          AND (? = '' OR positions.packaging = ?)
    """
    if sort == "asc":
        query += " ORDER BY price ASC"
    elif sort == "desc":
        query += " ORDER BY price DESC"
    elif sort == "name":
        query += " ORDER BY lower_ru(name) ASC"
    elif sort == "name_desc":
        query += " ORDER BY lower_ru(name) DESC"

    cursor.execute(query, (
        f"%{search.casefold()}%", f"%{search.casefold()}%",
        category, category, subcategory, subcategory, size, size, packaging, packaging
    ))
    products = cursor.fetchall()
    categories = conn.execute("SELECT DISTINCT category FROM products").fetchall()
    subcategories = conn.execute("SELECT DISTINCT subcategory FROM products").fetchall()
    sizes = conn.execute("SELECT DISTINCT size FROM positions").fetchall()
    packages = conn.execute("SELECT DISTINCT packaging FROM positions").fetchall()
    conn.close()
    return render_template("index.html", products=products, categories=categories,
                           subcategories=subcategories, sizes=sizes, packages=packages)


# 2. ВХОД, РЕГИСТРАЦИЯ, ВЫХОД
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        login_value = request.form.get("login", "").strip()
        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE login = ?", (login_value,)).fetchone()
        conn.close()
        if user:
            session.clear()
            session["user_id"] = user["id"]
            session["name"] = user["name"]
            session["role"] = user["role"]
            return redirect("/")
        return render_template("login.html", error="Пользователь не найден")
    return render_template("login.html", error="")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        login_value = request.form.get("login", "").strip()
        first_name = request.form.get("first_name", "").strip()
        last_name = request.form.get("last_name", "").strip()
        patronymic = request.form.get("patronymic", "").strip()

        if not login_value or not first_name or not last_name:
            return render_template("register.html", error="Заполните логин, имя и фамилию.")

        full_name = " ".join(p for p in (last_name, first_name, patronymic) if p)

        conn = get_db()
        try:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO users (login, name, role, phone, regular) VALUES (?, ?, 'client', '', 0)",
                (login_value, full_name),
            )
            user_id = cursor.lastrowid
            conn.commit()
        except sqlite3.IntegrityError:
            return render_template("register.html", error="Такой логин уже существует.")
        finally:
            conn.close()

        session.clear()
        session["user_id"] = user_id
        session["name"] = full_name
        session["role"] = "client"
        return redirect("/")
    return render_template("register.html", error="")


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


# 3. КОРЗИНА
@app.route("/cart/add/<int:position_id>", methods=["POST"])
def add_cart(position_id):
    if session.get("role") not in ["client", "manager", "admin"]:
        return redirect("/login")

    conn = get_db()
    product = conn.execute("SELECT stock FROM positions WHERE id = ?", (position_id,)).fetchone()
    conn.close()
    cart = session.get("cart", {})
    key = str(position_id)

    if product and cart.get(key, 0) < product["stock"]:
        cart[key] = cart.get(key, 0) + 1
        session["cart"] = cart
    return redirect("/")


@app.route("/cart/change/<int:position_id>", methods=["POST"])
def change_cart(position_id):
    if session.get("role") not in ["client", "manager", "admin"]:
        return redirect("/")
    cart = session.get("cart", {})
    key = str(position_id)
    quantity = request.form.get("quantity", type=int)

    conn = get_db()
    product = conn.execute("SELECT stock FROM positions WHERE id = ?", (position_id,)).fetchone()
    conn.close()
    if key in cart:
        if quantity == 0:
            del cart[key]
        elif product and quantity is not None and 1 <= quantity <= product["stock"]:
            cart[key] = quantity
        else:
            return "Некорректное количество. Вернитесь назад.", 400
        session["cart"] = cart
    return redirect("/cart")


def cart_products(conn):
    items = []
    total = 0
    for position_id, quantity in session.get("cart", {}).items():
        product = conn.execute("""
            SELECT positions.*, products.name FROM positions
            JOIN products ON positions.product_id = products.id
            WHERE positions.id = ?
        """, (position_id,)).fetchone()
        if product:
            item = dict(product)
            item["quantity"] = quantity
            total += item["price"] * quantity
            items.append(item)
    return items, round(total, 2)


def get_discount(conn, user_id, total):
    user = conn.execute("SELECT regular FROM users WHERE id = ?", (user_id,)).fetchone()
    order = conn.execute("""
        SELECT id FROM orders WHERE user_id = ? AND status = 'Выполнен'
    """, (user_id,)).fetchone()
    if order or (user and user["regular"] == 1):
        rule = conn.execute("""
            SELECT percent FROM discounts WHERE threshold <= ?
            ORDER BY threshold DESC LIMIT 1
        """, (total,)).fetchone()
        if rule:
            return round(total * rule["percent"] / 100, 2)
    return 0


@app.route("/cart", methods=["GET", "POST"])
def view_cart():
    if session.get("role") not in ["client", "manager", "admin"]:
        return redirect("/")
    conn = get_db()
    items, total = cart_products(conn)
    customers = conn.execute("SELECT * FROM users WHERE role = 'client'").fetchall()
    zones = conn.execute("SELECT * FROM delivery_rules").fetchall()
    user_id = session["user_id"]
    if session["role"] in ["manager", "admin"]:
        raw_id = request.form.get("user_id", type=int) if request.method == "POST" else request.args.get("user_id", type=int)
        customer = conn.execute("SELECT id FROM users WHERE id = ? AND role = 'client'", (raw_id,)).fetchone()
        if customer:
            user_id = customer["id"]
        elif customers:
            user_id = customers[0]["id"]
        else:
            user_id = None
    discount = get_discount(conn, user_id, total) if user_id else 0
    delivery = None
    error = ""
    if request.method == "POST":
        info = get_delivery(conn, total)
        if info:
            delivery = info[-1]
        else:
            error = "Проверьте данные доставки."
    conn.close()
    return render_template("cart.html", items=items, total=total, delivery=delivery, error=error,
                           discount=discount, customers=customers, zones=zones, user_id=user_id)


def get_delivery(conn, total):
    method = request.form.get("method")
    address = request.form.get("address", "").strip()
    time_slot = request.form.get("time_slot", "").strip()
    salon = request.form.get("salon", "")
    zone = request.form.get("zone", "")
    delivery = 0
    courier_id = None

    if method == "Курьер":
        rule = conn.execute("SELECT * FROM delivery_rules WHERE zone = ?", (zone,)).fetchone()
        courier = conn.execute("SELECT id FROM users WHERE role = 'courier'").fetchone()
        if session.get("role") == "admin" and request.form.get("courier_id"):
            courier = conn.execute("SELECT id FROM users WHERE role = 'courier' AND id = ?",
                                   (request.form.get("courier_id", type=int),)).fetchone()
        if not address or not time_slot or not rule or not courier:
            return None
        if total < rule["free_from"]:
            delivery = rule["cost"]
        courier_id = courier["id"]
        salon = ""
    elif method == "Самовывоз" and salon in SALONS:
        address = time_slot = zone = ""
    else:
        return None

    return method, address, time_slot, salon, zone, courier_id, delivery


# 4. ЗАКАЗ
@app.route("/checkout", methods=["POST"])
def checkout():
    if session.get("role") not in ["client", "manager", "admin"]:
        return redirect("/")

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("BEGIN IMMEDIATE")
    items, total = cart_products(conn)
    user_id = session["user_id"]
    if session["role"] in ["manager", "admin"]:
        user_id = request.form.get("user_id", type=int)
        cursor.execute("SELECT id FROM users WHERE id = ? AND role = 'client'", (user_id,))
        if not cursor.fetchone():
            conn.close()
            return "Выберите клиента (сначала зарегистрируйте его через /register).", 400

    if not items:
        conn.close()
        return redirect("/cart")
    for item in items:
        if not 1 <= item["quantity"] <= item["stock"]:
            conn.close()
            return "Недостаточно товара на складе. Вернитесь в корзину.", 400

    discount = get_discount(conn, user_id, total)
    delivery_info = get_delivery(conn, total)
    if not delivery_info:
        conn.close()
        return "Проверьте адрес, интервал, зону или салон.", 400
    method, address, time_slot, salon, zone, courier_id, delivery = delivery_info

    final_price = round(total - discount + delivery, 2)
    cursor.execute("""
        INSERT INTO orders (user_id, subtotal, discount, delivery, total,
                            method, address, time_slot, salon, zone, courier_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (user_id, total, discount, delivery, final_price,
          method, address, time_slot, salon, zone, courier_id))

    order_id = cursor.lastrowid
    for item in items:
        cursor.execute("""
            INSERT INTO order_items (order_id, position_id, quantity, price)
            VALUES (?, ?, ?, ?)
        """, (order_id, item["id"], item["quantity"], item["price"]))
        cursor.execute("UPDATE positions SET stock = stock - ? WHERE id = ?",
                       (item["quantity"], item["id"]))

    conn.commit()
    conn.close()
    session["cart"] = {}
    return redirect("/orders")


# 5. СПИСОК ЗАКАЗОВ
@app.route("/orders")
def orders():
    if not session.get("user_id"):
        return redirect("/login")
    conn = get_db()
    cursor = conn.cursor()
    query = """
        SELECT orders.*, users.name FROM orders
        JOIN users ON orders.user_id = users.id
        WHERE orders.status LIKE ? AND orders.order_date LIKE ? AND lower_ru(users.name) LIKE ?
          AND (? = '' OR orders.order_date >= ?) AND (? = '' OR orders.order_date <= ?)
    """
    start = request.args.get("start", "")
    end = request.args.get("end", "")
    search = request.args.get("search", "").casefold()
    params = [f"%{request.args.get('status', '')}%",
              f"%{request.args.get('date', '')}%", f"%{search}%",
              start, start, end, end]
    if session["role"] == "client":
        query += " AND orders.user_id = ?"
        params.append(session["user_id"])
    elif session["role"] == "courier":
        query += " AND orders.courier_id = ?"
        params.append(session["user_id"])
    cursor.execute(query + " ORDER BY orders.id DESC", params)
    orders_rows = cursor.fetchall()
    conn.close()
    if request.args.get("export") == "1":
        if session["role"] != "admin":
            return "Нет доступа", 403
        rows = [["Номер", "Дата", "Клиент", "Статус", "Товары", "Скидка", "Доставка", "Итого"]]
        for o in orders_rows:
            rows.append([o["id"], o["order_date"], o["name"], o["status"], o["subtotal"],
                         o["discount"], o["delivery"], o["total"]])
        return export_csv("orders.csv", rows)
    return render_template("orders.html", orders=orders_rows)


@app.route("/orders/<int:order_id>")
def order_detail(order_id):
    if not session.get("user_id"):
        return redirect("/login")
    conn = get_db()
    order = conn.execute("""
        SELECT orders.*, users.name, users.phone FROM orders JOIN users ON orders.user_id = users.id
        WHERE orders.id = ?
    """, (order_id,)).fetchone()
    items = conn.execute("""
        SELECT order_items.*, products.name, positions.size, positions.packaging
        FROM order_items JOIN positions ON order_items.position_id = positions.id
        JOIN products ON positions.product_id = products.id
        WHERE order_id = ?
    """, (order_id,)).fetchall()
    conn.close()
    if not order:
        return "Заказ не найден", 404
    if session["role"] == "client" and order["user_id"] != session["user_id"]:
        return "Нет доступа", 403
    if session["role"] == "courier" and order["courier_id"] != session["user_id"]:
        return "Нет доступа", 403
    return render_template("order.html", order=order, items=items)


# 6. СТАТУСЫ И ОТМЕНА
@app.route("/orders/<int:order_id>/status", methods=["POST"])
def change_status(order_id):
    role = session.get("role")
    if not role:
        return redirect("/login")

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("BEGIN IMMEDIATE")
    order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if not order:
        conn.close()
        return "Заказ не найден", 404

    status = request.form.get("status")
    current = order["status"]
    next_status = {"Новый": "В работе", "В работе": "Готов к выдаче",
                   "Готов к выдаче": "Выполнен"}

    allowed = False
    if role in ["admin", "manager"]:
        allowed = next_status.get(current) == status
    elif role == "courier" and order["courier_id"] == session["user_id"]:
        allowed = current == "Готов к выдаче" and status == "Выполнен"

    if current == "Новый" and status == "Отменён":
        allowed = role in ["admin", "manager"] or (
            role == "client" and order["user_id"] == session["user_id"]
        )
        if allowed:
            items = conn.execute("SELECT * FROM order_items WHERE order_id = ?", (order_id,)).fetchall()
            for item in items:
                cursor.execute("UPDATE positions SET stock = stock + ? WHERE id = ?",
                               (item["quantity"], item["position_id"]))

    if allowed and status in ["В работе", "Готов к выдаче", "Выполнен", "Отменён"]:
        cursor.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
        if status == "Выполнен":
            cursor.execute("UPDATE users SET regular = 1 WHERE id = ?", (order["user_id"],))
    conn.commit()
    conn.close()
    return redirect("/orders")


@app.route("/orders/<int:order_id>/delete", methods=["POST"])
def delete_order(order_id):
    if session.get("role") not in ["admin", "manager"]:
        return "Нет доступа", 403
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("BEGIN IMMEDIATE")
    order = conn.execute("SELECT status FROM orders WHERE id = ?", (order_id,)).fetchone()
    if order and order["status"] == "Отменён":
        cursor.execute("DELETE FROM order_items WHERE order_id = ?", (order_id,))
        cursor.execute("DELETE FROM orders WHERE id = ?", (order_id,))
        conn.commit()
    conn.close()
    return redirect("/orders")


# 7. РЕДАКТИРОВАНИЕ НОВОГО ЗАКАЗА
@app.route("/orders/<int:order_id>/edit", methods=["GET", "POST"])
def edit_order(order_id):
    if session.get("role") != "admin":
        return "Нет доступа", 403
    conn = get_db()
    cursor = conn.cursor()
    if request.method == "POST":
        cursor.execute("BEGIN IMMEDIATE")
    order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if not order or order["status"] != "Новый":
        conn.close()
        return "Редактировать можно только новый заказ.", 400
    items = conn.execute("""
        SELECT order_items.*, products.name, positions.size, positions.packaging, positions.stock
        FROM order_items JOIN positions ON order_items.position_id = positions.id
        JOIN products ON positions.product_id = products.id WHERE order_id = ?
    """, (order_id,)).fetchall()

    if request.method == "POST":
        for item in items:
            quantity = request.form.get(f"quantity_{item['id']}", type=int)
            if quantity is None or not 0 <= quantity <= item["stock"] + item["quantity"]:
                conn.close()
                return "Некорректное количество.", 400
            change = item["quantity"] - quantity
            cursor.execute("UPDATE positions SET stock = stock + ? WHERE id = ?",
                           (change, item["position_id"]))
            if quantity == 0:
                cursor.execute("DELETE FROM order_items WHERE id = ?", (item["id"],))
            else:
                cursor.execute("UPDATE order_items SET quantity = ? WHERE id = ?", (quantity, item["id"]))

        position_id = request.form.get("new_position", type=int)
        if position_id:
            quantity = request.form.get("new_quantity", type=int)
            product = conn.execute("SELECT * FROM positions WHERE id = ?", (position_id,)).fetchone()
            existing = conn.execute("SELECT id FROM order_items WHERE order_id = ? AND position_id = ?",
                                    (order_id, position_id)).fetchone()
            if not product or existing or quantity is None or not 1 <= quantity <= product["stock"]:
                conn.close()
                return "Проверьте новую позицию. Если она уже есть, измените её количество.", 400
            cursor.execute("INSERT INTO order_items (order_id, position_id, quantity, price) VALUES (?, ?, ?, ?)",
                           (order_id, position_id, quantity, product["price"]))
            cursor.execute("UPDATE positions SET stock = stock - ? WHERE id = ?", (quantity, position_id))

        total = conn.execute("SELECT SUM(price * quantity) FROM order_items WHERE order_id = ?", (order_id,)).fetchone()[0]
        user_id = request.form.get("user_id", type=int)
        customer = conn.execute("SELECT id FROM users WHERE id = ? AND role = 'client'", (user_id,)).fetchone()
        if total is None or not customer:
            conn.close()
            return "Заказ не может быть пустым. Выберите клиента.", 400
        discount = get_discount(conn, user_id, total)
        info = get_delivery(conn, total)
        if not info:
            conn.close()
            return "Проверьте способ получения.", 400
        method, address, time_slot, salon, zone, courier_id, delivery = info
        cursor.execute("""
            UPDATE orders SET user_id = ?, subtotal = ?, discount = ?, delivery = ?, total = ?,
                method = ?, address = ?, time_slot = ?, salon = ?, zone = ?, courier_id = ?
            WHERE id = ?
        """, (user_id, total, discount, delivery, round(total - discount + delivery, 2),
              method, address, time_slot, salon, zone, courier_id, order_id))
        conn.commit()
        conn.close()
        return redirect(f"/orders/{order_id}")

    customers = conn.execute("SELECT * FROM users WHERE role = 'client'").fetchall()
    couriers = conn.execute("SELECT * FROM users WHERE role = 'courier'").fetchall()
    zones = conn.execute("SELECT * FROM delivery_rules").fetchall()
    positions = conn.execute("""
        SELECT positions.*, products.name FROM positions JOIN products ON positions.product_id = products.id
        WHERE positions.stock > 0
    """).fetchall()
    conn.close()
    return render_template("edit.html", order=order, items=items, customers=customers,
                           zones=zones, couriers=couriers, positions=positions)


# 8. ОСТАТКИ, СПРАВОЧНИКИ, ОТЧЁТ
@app.route("/admin", methods=["GET", "POST"])
def admin():
    if session.get("role") != "admin":
        return "Нет доступа", 403
    conn = get_db()
    cursor = conn.cursor()
    if request.method == "POST":
        position_id = request.form.get("position_id", type=int)
        change = request.form.get("change", type=int)
        reason = request.form.get("reason", "").strip()
        cursor.execute("BEGIN IMMEDIATE")
        product = conn.execute("SELECT stock FROM positions WHERE id = ?", (position_id,)).fetchone()
        if not product or change is None or not change or product["stock"] + change < 0 or not reason:
            conn.close()
            return "Проверьте количество и причину.", 400
        cursor.execute("UPDATE positions SET stock = stock + ? WHERE id = ?", (change, position_id))
        cursor.execute("""
            INSERT INTO stock_log (user_id, position_id, change, reason) VALUES (?, ?, ?, ?)
        """, (session["user_id"], position_id, change, reason))
        conn.commit()
    positions = conn.execute("""
        SELECT positions.*, products.name FROM positions JOIN products ON positions.product_id = products.id
    """).fetchall()
    journal = conn.execute("""
        SELECT stock_log.*, users.name, products.name AS product, positions.size, positions.packaging
        FROM stock_log JOIN users ON stock_log.user_id = users.id
        JOIN positions ON stock_log.position_id = positions.id
        JOIN products ON positions.product_id = products.id
        ORDER BY stock_log.id DESC
    """).fetchall()
    discounts = conn.execute("SELECT * FROM discounts").fetchall()
    zones = conn.execute("SELECT * FROM delivery_rules").fetchall()
    conn.close()
    return render_template("admin.html", positions=positions, journal=journal,
                           discounts=discounts, zones=zones)


@app.route("/admin/rules", methods=["POST"])
def save_rule():
    if session.get("role") != "admin":
        return "Нет доступа", 403
    rule_id = request.form.get("id", type=int)
    kind = request.form.get("kind")
    action = request.form.get("action")
    conn = get_db()
    cursor = conn.cursor()

    try:
        if kind == "discount":
            threshold = request.form.get("threshold", type=float)
            percent = request.form.get("percent", type=float)
            if action == "delete":
                cursor.execute("DELETE FROM discounts WHERE id = ?", (rule_id,))
            elif threshold is None or percent is None or not 0 <= threshold <= 1e9 or not 0 <= percent <= 100:
                return "Проверьте порог и процент.", 400
            elif rule_id:
                cursor.execute("UPDATE discounts SET threshold = ?, percent = ? WHERE id = ?", (threshold, percent, rule_id))
            else:
                cursor.execute("INSERT INTO discounts (threshold, percent) VALUES (?, ?)", (threshold, percent))
        elif kind == "delivery":
            zone = request.form.get("zone", "").strip()
            cost = request.form.get("cost", type=float)
            free_from = request.form.get("free_from", type=float)
            if action == "delete":
                cursor.execute("DELETE FROM delivery_rules WHERE id = ?", (rule_id,))
            elif not zone or cost is None or free_from is None or not 0 <= cost <= 1e9 or not 0 <= free_from <= 1e9:
                return "Проверьте зону и стоимость.", 400
            elif rule_id:
                cursor.execute("UPDATE delivery_rules SET zone = ?, cost = ?, free_from = ? WHERE id = ?",
                               (zone, cost, free_from, rule_id))
            else:
                cursor.execute("INSERT INTO delivery_rules (zone, cost, free_from) VALUES (?, ?, ?)", (zone, cost, free_from))
        else:
            return "Неизвестный справочник.", 400
        conn.commit()
    except sqlite3.IntegrityError:
        return "Такая зона или порог уже существует.", 400
    finally:
        conn.close()
    return redirect("/admin")


@app.route("/report")
def report():
    if session.get("role") not in ["manager", "admin"]:
        return "Нет доступа", 403
    start = request.args.get("start") or "2000-01-01"
    end = request.args.get("end") or "2099-12-31"
    if start > end:
        return "Дата начала позже даты окончания.", 400
    conn = get_db()
    summary = conn.execute("""
        SELECT COUNT(*) AS count, COALESCE(SUM(total), 0) AS revenue,
               COALESCE(SUM(discount), 0) AS discounts, COALESCE(SUM(delivery), 0) AS delivery
        FROM orders WHERE status = 'Выполнен' AND order_date BETWEEN ? AND ?
    """, (start, end)).fetchone()
    top = conn.execute("""
        SELECT products.name, positions.size, positions.packaging, SUM(order_items.quantity) AS quantity
        FROM order_items JOIN orders ON order_items.order_id = orders.id
        JOIN positions ON order_items.position_id = positions.id
        JOIN products ON positions.product_id = products.id
        WHERE orders.status = 'Выполнен' AND orders.order_date BETWEEN ? AND ?
        GROUP BY positions.id ORDER BY quantity DESC LIMIT 5
    """, (start, end)).fetchall()
    conn.close()

    if request.args.get("export") == "1":
        rows = [["Начало", start, "Конец", end],
                ["Заказы", "Выручка", "Скидки", "Доставка"], list(summary),
                ["Букет", "Размер", "Упаковка", "Количество"]]
        for item in top:
            rows.append(list(item))
        return export_csv("report.csv", rows)

    return render_template("report.html", summary=summary, top=top, start=start, end=end)


def export_csv(filename, rows):
    import csv
    import io
    from flask import Response
    file = io.StringIO()
    writer = csv.writer(file, delimiter=";")
    for row in rows:
        cells = []
        for value in row:
            if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
                value = "'" + value
            cells.append(value)
        writer.writerow(cells)
    return Response("\ufeff" + file.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=" + filename})


if __name__ == "__main__":
    app.run(debug=True)