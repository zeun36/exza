import csv
import os
import re
import sqlite3

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE_DIR, "flowers.db")
IMAGES_DIR = os.path.join(BASE_DIR, "static", "images")
CSV_FILE = os.path.join(BASE_DIR, "tovary.csv")

# ======= ЗАВТРА ПОПРАВЬ НАЗВАНИЯ СТОЛБЦОВ КАК В EXCEL =======
COL = {
    "name": "Наименование",
    "category": "Категория",
    "subcategory": "Подкатегория",
    "country": "Страна",
    "composition": "Состав",
    "description": "Описание",
    "image": "Изображение",
    "size": "Размер",
    "packaging": "Упаковка",
    "price": "Цена",
    "stock": "Количество",
}

SPLIT_VARIANTS = True  # "S, M, L" превратится в 3 позиции

USERS = [
    ("admin",   "Соколов Дмитрий Андреевич",     "admin",   "9165550101", 0),
    ("manager", "Морозова Екатерина Викторовна", "manager", "9165550102", 0),
    ("courier", "Ковалёв Артём Николаевич",      "courier", "9165550103", 0),
    ("client",  "Смирнов Алексей Павлович",      "client",  "9165550104", 1),
    ("client2", "Новикова Ольга Ивановна",       "client",  "9165550105", 0),
]
DISCOUNTS = [(0, 5), (5000, 10)]
DELIVERY_RULES = [("Центр", 350, 5000), ("Окраина", 600, 8000)]
# ============================================================

SCHEMA = """
CREATE TABLE roles (name TEXT PRIMARY KEY NOT NULL);
CREATE TABLE statuses (name TEXT PRIMARY KEY NOT NULL);
CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    login TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL REFERENCES roles(name),
    phone TEXT NOT NULL DEFAULT '',
    regular INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE products (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT,
    subcategory TEXT,
    description TEXT,
    image TEXT,
    country TEXT NOT NULL DEFAULT 'Россия',
    composition TEXT NOT NULL DEFAULT ''
);
CREATE TABLE positions (
    id INTEGER PRIMARY KEY,
    product_id INTEGER REFERENCES products(id),
    size TEXT,
    packaging TEXT,
    price REAL NOT NULL,
    stock INTEGER NOT NULL CHECK(stock >= 0),
    UNIQUE(product_id, size, packaging)
);
CREATE TABLE orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(id),
    order_date TEXT DEFAULT CURRENT_DATE,
    status TEXT NOT NULL DEFAULT 'Новый' REFERENCES statuses(name),
    subtotal REAL,
    discount REAL,
    delivery REAL,
    total REAL,
    method TEXT,
    address TEXT,
    time_slot TEXT,
    salon TEXT,
    zone TEXT,
    courier_id INTEGER REFERENCES users(id)
);
CREATE TABLE order_items (
    id INTEGER PRIMARY KEY,
    order_id INTEGER REFERENCES orders(id),
    position_id INTEGER REFERENCES positions(id),
    quantity INTEGER NOT NULL CHECK(quantity > 0),
    price REAL
);
CREATE TABLE discounts (
    id INTEGER PRIMARY KEY,
    threshold REAL NOT NULL UNIQUE CHECK(threshold >= 0),
    percent REAL NOT NULL CHECK(percent BETWEEN 0 AND 100)
);
CREATE TABLE delivery_rules (
    id INTEGER PRIMARY KEY,
    zone TEXT UNIQUE NOT NULL,
    cost REAL NOT NULL CHECK(cost >= 0),
    free_from REAL NOT NULL CHECK(free_from >= 0)
);
CREATE TABLE stock_log (
    id INTEGER PRIMARY KEY,
    operation_date TEXT DEFAULT CURRENT_TIMESTAMP,
    user_id INTEGER REFERENCES users(id),
    position_id INTEGER REFERENCES positions(id),
    change INTEGER,
    reason TEXT
);
"""


def read_csv(path):
    for enc in ("utf-8-sig", "cp1251"):
        try:
            with open(path, encoding=enc, newline="") as f:
                first = f.readline()
                f.seek(0)
                delim = ";" if first.count(";") >= first.count(",") else ","
                if first.count("\t") > max(first.count(";"), first.count(",")):
                    delim = "\t"
                rows = []
                for row in csv.DictReader(f, delimiter=delim):
                    clean = {(k or "").strip(): (v or "").strip() for k, v in row.items()}
                    if any(clean.values()):
                        rows.append(clean)
                return rows
        except UnicodeDecodeError:
            continue
    raise RuntimeError(f"Не удалось прочитать {path}")


def to_float(text):
    s = str(text or "").strip().replace("\xa0", "").replace(" ", "").replace(",", ".")
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    return float(m.group(0)) if m else 0.0


def to_int(text):
    return int(round(to_float(text)))


def find_image(raw):
    if not raw:
        return ""
    candidates = [raw.strip()]
    if ";" in raw:
        candidates.append(raw.split(";")[0].strip())
    if os.path.isdir(IMAGES_DIR):
        files = {f.lower(): f for f in os.listdir(IMAGES_DIR)}
        for cand in candidates:
            base = os.path.basename(cand.replace("\\", "/"))
            if base.lower() in files:
                return files[base.lower()]
            for ext in (".png", ".jpg", ".jpeg", ".webp"):
                if (base + ext).lower() in files:
                    return files[(base + ext).lower()]
    return os.path.basename(candidates[-1].replace("\\", "/"))


def split_vals(text):
    if not text:
        return ["Стандарт"]
    if not SPLIT_VARIANTS:
        return [text.strip()]
    parts = [p.strip() for p in re.split(r"[,;]", text) if p.strip()]
    return parts or ["Стандарт"]


def main():
    if not os.path.exists(CSV_FILE):
        print(f"Не найден {CSV_FILE} — сохрани лист товаров из Excel как CSV UTF-8.")
        return

    rows = read_csv(CSV_FILE)
    print(f"Строк в CSV: {len(rows)}")
    if rows:
        print("Столбцы в CSV:", list(rows[0].keys()))

    if os.path.exists(DB):
        os.remove(DB)

    conn = sqlite3.connect(DB)
    conn.execute("PRAGMA foreign_keys = ON")
    cur = conn.cursor()
    cur.executescript(SCHEMA)

    cur.executemany("INSERT INTO roles VALUES (?)", [("admin",), ("manager",), ("client",), ("courier",)])
    cur.executemany("INSERT INTO statuses VALUES (?)", [("Новый",), ("В работе",), ("Готов к выдаче",), ("Выполнен",), ("Отменён",)])
    cur.executemany("INSERT INTO users (login, name, role, phone, regular) VALUES (?, ?, ?, ?, ?)", USERS)
    cur.executemany("INSERT INTO discounts (threshold, percent) VALUES (?, ?)", DISCOUNTS)
    cur.executemany("INSERT INTO delivery_rules (zone, cost, free_from) VALUES (?, ?, ?)", DELIVERY_RULES)

    prod_ids = {}
    dups = 0
    for r in rows:
        name = r.get(COL["name"], "")
        if not name:
            continue
        if name not in prod_ids:
            cur.execute(
                """INSERT INTO products (name, category, subcategory, description, image, country, composition)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    name,
                    r.get(COL["category"], ""),
                    r.get(COL["subcategory"], ""),
                    r.get(COL["description"], ""),
                    find_image(r.get(COL["image"], "")),
                    r.get(COL["country"], ""),
                    r.get(COL["composition"], ""),
                ),
            )
            prod_ids[name] = cur.lastrowid

        price = to_float(r.get(COL["price"], "0"))
        stock = max(0, to_int(r.get(COL["stock"], "0")))
        for sz in split_vals(r.get(COL["size"], "")):
            for pk in split_vals(r.get(COL["packaging"], "")):
                try:
                    cur.execute(
                        "INSERT INTO positions (product_id, size, packaging, price, stock) VALUES (?, ?, ?, ?, ?)",
                        (prod_ids[name], sz, pk, price, stock),
                    )
                except sqlite3.IntegrityError:
                    dups += 1

    conn.commit()

    p_cnt = cur.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    pos_cnt = cur.execute("SELECT COUNT(*) FROM positions").fetchone()[0]
    print(f"База готова! Товаров: {p_cnt}, позиций: {pos_cnt}.")
    if dups:
        print(f"Пропущено дублей позиций: {dups}")

    disk = set(os.listdir(IMAGES_DIR)) if os.path.isdir(IMAGES_DIR) else set()
    missing = [(n, img) for n, img in cur.execute("SELECT name, image FROM products").fetchall() if not img or img not in disk]
    if missing:
        print(f"[ВНИМАНИЕ] Не найдены картинки ({len(missing)}):")
        for n, img in missing:
            print(f"  - «{n}» -> «{img}»")
        used = {img for (img,) in cur.execute("SELECT image FROM products").fetchall() if img in disk}
        unused = sorted(disk - used)
        if unused:
            print("Неиспользованные файлы в static/images/:", unused[:30])
    else:
        print("Все картинки найдены в static/images/! ✅")

    conn.close()


if __name__ == "__main__":
    main()