import os
import sqlite3

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "flowers.db")

conn = sqlite3.connect(DB_PATH)
cursor = conn.cursor()
cursor.execute("PRAGMA foreign_keys = ON")

cursor.executescript("""
    CREATE TABLE IF NOT EXISTS roles (
        name TEXT PRIMARY KEY NOT NULL
    );
    CREATE TABLE IF NOT EXISTS statuses (
        name TEXT PRIMARY KEY NOT NULL
    );
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY,
        login TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL,
        role TEXT NOT NULL REFERENCES roles(name),
        phone TEXT NOT NULL DEFAULT '',
        regular INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        category TEXT,
        subcategory TEXT,
        description TEXT,
        image TEXT,
        country TEXT NOT NULL DEFAULT 'Россия',
        composition TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS positions (
        id INTEGER PRIMARY KEY,
        product_id INTEGER REFERENCES products(id),
        size TEXT,
        packaging TEXT,
        price REAL NOT NULL,
        stock INTEGER NOT NULL CHECK(stock >= 0),
        UNIQUE(product_id, size, packaging)
    );
    CREATE TABLE IF NOT EXISTS orders (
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
    CREATE TABLE IF NOT EXISTS order_items (
        id INTEGER PRIMARY KEY,
        order_id INTEGER REFERENCES orders(id),
        position_id INTEGER REFERENCES positions(id),
        quantity INTEGER NOT NULL CHECK(quantity > 0),
        price REAL
    );
    CREATE TABLE IF NOT EXISTS discounts (
        id INTEGER PRIMARY KEY,
        threshold REAL NOT NULL UNIQUE CHECK(threshold >= 0),
        percent REAL NOT NULL CHECK(percent BETWEEN 0 AND 100)
    );
    CREATE TABLE IF NOT EXISTS delivery_rules (
        id INTEGER PRIMARY KEY,
        zone TEXT UNIQUE NOT NULL,
        cost REAL NOT NULL CHECK(cost >= 0),
        free_from REAL NOT NULL CHECK(free_from >= 0)
    );
    CREATE TABLE IF NOT EXISTS stock_log (
        id INTEGER PRIMARY KEY,
        operation_date TEXT DEFAULT CURRENT_TIMESTAMP,
        user_id INTEGER REFERENCES users(id),
        position_id INTEGER REFERENCES positions(id),
        change INTEGER,
        reason TEXT
    );
""")

cursor.executescript("""
    INSERT OR IGNORE INTO roles VALUES ('admin'), ('manager'), ('client'), ('courier');
    INSERT OR IGNORE INTO statuses VALUES
        ('Новый'), ('В работе'), ('Готов к выдаче'), ('Выполнен'), ('Отменён');

    INSERT OR IGNORE INTO users (id, login, name, role, phone, regular) VALUES
        (1, 'admin',   'Соколов Дмитрий Андреевич',     'admin',   '9165550101', 0),
        (2, 'manager', 'Морозова Екатерина Викторовна', 'manager', '9165550102', 0),
        (3, 'courier', 'Ковалёв Артём Николаевич',      'courier', '9165550103', 0),
        (4, 'client',  'Смирнов Алексей Павлович',      'client',  '9165550104', 1),
        (5, 'client2', 'Новикова Ольга Ивановна',       'client',  '9165550105', 0);

    INSERT OR IGNORE INTO products (id, name, category, subcategory, description, image, country, composition) VALUES
        (1, 'Красные розы', 'Монобукеты', 'Розы', 'Классический букет', 'roses.png', 'Россия', 'Розы'),
        (2, 'Розовые пионы', 'Монобукеты', 'Пионы', 'Нежный букет', 'peonies.png', 'Россия', 'Пионы'),
        (3, 'Белые тюльпаны', 'Монобукеты', 'Тюльпаны', 'Весенний букет', 'tulips.png', 'Нидерланды', 'Тюльпаны'),
        (4, 'Летний сад', 'Композиции', 'Смешанные', 'Розы и ромашки', 'garden.png', 'Россия', 'Розы, ромашки и зелень'),
        (5, 'Хризантемы', 'Монобукеты', 'Хризантемы', 'Яркий букет', 'chrysanthemums.png', 'Россия', 'Хризантемы');

    INSERT OR IGNORE INTO positions VALUES
        (1, 1, 'S', 'Крафт', 2500, 10),
        (2, 1, 'M', 'Коробка', 3500, 5),
        (3, 2, 'S', 'Крафт', 3000, 8),
        (4, 2, 'L', 'Коробка', 5500, 3),
        (5, 3, 'S', 'Плёнка', 1500, 20),
        (6, 3, 'M', 'Крафт', 2200, 12),
        (7, 4, 'M', 'Коробка', 4200, 7),
        (8, 4, 'L', 'Крафт', 6500, 2),
        (9, 5, 'S', 'Крафт', 1800, 11),
        (10, 5, 'M', 'Плёнка', 2700, 0);

    INSERT OR IGNORE INTO discounts VALUES (1, 0, 5), (2, 5000, 10);
    INSERT OR IGNORE INTO delivery_rules VALUES
        (1, 'Центр', 350, 5000),
        (2, 'Окраина', 600, 8000);
""")

conn.commit()
conn.close()
print("База готова!")