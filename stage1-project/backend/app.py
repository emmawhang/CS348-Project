import sqlite3
from pathlib import Path
from contextlib import closing
from datetime import date
import math
import os

from flask import Flask, jsonify, request

app = Flask(__name__)
DATABASE = Path(os.environ.get("COFFEE_SHOP_DATABASE", Path(__file__).with_name("coffee_shop.db")))


ITEM_IDENTIFIERS = {"drink": ("Drink", "drink_id"), "food": ("Food", "food_id")}


def get_db():
    connection = sqlite3.connect(DATABASE, isolation_level="DEFERRED")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database():
    with closing(get_db()) as connection, connection:
        initialize_schema(connection)


def initialize_schema(connection):
    connection.executescript(
        """
        BEGIN IMMEDIATE;
        CREATE TABLE IF NOT EXISTS OrderStatus (
            name TEXT PRIMARY KEY,
            sort_order INTEGER NOT NULL UNIQUE
        );
        CREATE TABLE IF NOT EXISTS ItemType (
            name TEXT PRIMARY KEY,
            label TEXT NOT NULL,
            sort_order INTEGER NOT NULL UNIQUE
        );
        CREATE TABLE IF NOT EXISTS Category (
            category_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        );
        CREATE TABLE IF NOT EXISTS Customer (
            customer_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE
        );
        CREATE TABLE IF NOT EXISTS Drink (
            drink_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            price REAL NOT NULL CHECK (price >= 0),
            category_id INTEGER NOT NULL,
            FOREIGN KEY (category_id) REFERENCES Category(category_id)
        );
        CREATE TABLE IF NOT EXISTS Food (
            food_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            price REAL NOT NULL CHECK (price >= 0),
            category_id INTEGER NOT NULL,
            FOREIGN KEY (category_id) REFERENCES Category(category_id)
        );
        CREATE TABLE IF NOT EXISTS "Order" (
            order_id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER NOT NULL,
            order_date TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            status TEXT NOT NULL DEFAULT 'Placed',
            FOREIGN KEY (customer_id) REFERENCES Customer(customer_id)
        );
        CREATE TABLE IF NOT EXISTS OrderItem (
            order_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            drink_id INTEGER,
            food_id INTEGER,
            quantity INTEGER NOT NULL CHECK (quantity > 0),
            FOREIGN KEY (order_id) REFERENCES "Order"(order_id) ON DELETE CASCADE,
            FOREIGN KEY (drink_id) REFERENCES Drink(drink_id),
            FOREIGN KEY (food_id) REFERENCES Food(food_id),
            CHECK ((drink_id IS NOT NULL AND food_id IS NULL) OR
                   (drink_id IS NULL AND food_id IS NOT NULL))
        );
        """
    )
    connection.executemany(
        "INSERT OR IGNORE INTO OrderStatus (name, sort_order) VALUES (?, ?)",
        [("Placed", 1), ("Ready", 2), ("Completed", 3), ("Cancelled", 4)],
    )
    connection.executemany(
        "INSERT OR IGNORE INTO ItemType (name, label, sort_order) VALUES (?, ?, ?)",
        [("drink", "Drink", 1), ("food", "Food", 2)],
    )
    order_item_columns = {
        row["name"] for row in connection.execute("PRAGMA table_info(OrderItem)")
    }
    if "food_id" not in order_item_columns:
        connection.execute("ALTER TABLE OrderItem RENAME TO OrderItem_old")
        connection.execute(
            """
            CREATE TABLE OrderItem (
                order_item_id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL,
                drink_id INTEGER,
                food_id INTEGER,
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                FOREIGN KEY (order_id) REFERENCES "Order"(order_id) ON DELETE CASCADE,
                FOREIGN KEY (drink_id) REFERENCES Drink(drink_id),
                FOREIGN KEY (food_id) REFERENCES Food(food_id),
                CHECK ((drink_id IS NOT NULL AND food_id IS NULL) OR
                       (drink_id IS NULL AND food_id IS NOT NULL))
            )
            """
        )
        connection.execute(
            """
            INSERT INTO OrderItem (order_item_id, order_id, drink_id, quantity)
            SELECT order_item_id, order_id, drink_id, quantity FROM OrderItem_old
            """
        )
        connection.execute("DROP TABLE OrderItem_old")
    connection.executemany(
        "INSERT INTO Category (name) SELECT ? WHERE NOT EXISTS "
        "(SELECT 1 FROM Category WHERE name = ?)",
        [("Coffee", "Coffee"), ("Tea", "Tea"), ("Pastry", "Pastry")],
    )
    connection.executemany(
        "INSERT OR IGNORE INTO Customer (name, email) VALUES (?, ?)",
        [
            ("Alex Johnson", "alex@example.com"),
            ("Jamie Lee", "jamie@example.com"),
            ("Taylor Smith", "taylor@example.com"),
            ("Morgan Davis", "morgan@example.com"),
            ("Riley Brown", "riley@example.com"),
        ],
    )
    connection.execute("UPDATE Drink SET name = 'Matcha' WHERE name = 'Green Tea'")
    muffin = connection.execute(
        "SELECT drink_id, price, category_id FROM Drink WHERE name = 'Blueberry Muffin'"
    ).fetchone()
    if muffin:
        connection.execute(
            "INSERT OR IGNORE INTO Food (name, price, category_id) VALUES (?, ?, ?)",
            ("Blueberry Muffin", muffin["price"], muffin["category_id"]),
        )
        food = connection.execute(
            "SELECT food_id FROM Food WHERE name = 'Blueberry Muffin'"
        ).fetchone()
        connection.execute(
            "UPDATE OrderItem SET food_id = ?, drink_id = NULL WHERE drink_id = ?",
            (food["food_id"], muffin["drink_id"]),
        )
        connection.execute("DELETE FROM Drink WHERE drink_id = ?", (muffin["drink_id"],))
    for name, price, category in [
        ("Croissant", 4.00, "Pastry"),
        ("Banana Bread", 3.50, "Pastry"),
    ]:
        connection.execute(
            "INSERT INTO Food (name, price, category_id) "
            "SELECT ?, ?, category_id FROM Category WHERE name = ? "
            "AND NOT EXISTS (SELECT 1 FROM Food WHERE name = ?)",
            (name, price, category, name),
        )
    for name, price, category in [("Latte", 4.50, "Coffee"), ("Matcha", 3.25, "Tea")]:
        connection.execute(
            "INSERT INTO Drink (name, price, category_id) "
            "SELECT ?, ?, category_id FROM Category WHERE name = ? "
            "AND NOT EXISTS (SELECT 1 FROM Drink WHERE name = ?)",
            (name, price, category, name),
        )
    connection.execute(
        "DELETE FROM Drink WHERE drink_id NOT IN "
        "(SELECT MIN(drink_id) FROM Drink GROUP BY name) "
        "AND drink_id NOT IN (SELECT drink_id FROM OrderItem WHERE drink_id IS NOT NULL)"
    )
    connection.execute("CREATE INDEX IF NOT EXISTS idx_orderitem_order ON OrderItem(order_id)")
    connection.execute('CREATE INDEX IF NOT EXISTS idx_order_customer ON "Order"(customer_id)')
    if connection.execute("PRAGMA foreign_key_check").fetchone():
        raise sqlite3.IntegrityError("Database contains foreign-key violations.")


def rows_as_dict(rows):
    return [dict(row) for row in rows]


@app.get("/api/options")
def options():
    connection = get_db()
    result = {
        "statuses": rows_as_dict(connection.execute(
            "SELECT name FROM OrderStatus ORDER BY sort_order"
        )),
        "item_types": rows_as_dict(connection.execute(
            "SELECT name, label FROM ItemType ORDER BY sort_order"
        )),
        "customers": rows_as_dict(connection.execute(
            "SELECT customer_id, name FROM Customer ORDER BY name"
        )),
        "categories": rows_as_dict(connection.execute(
            "SELECT category_id, name FROM Category ORDER BY name"
        )),
        "drinks": rows_as_dict(connection.execute(
            "SELECT drink_id, name, price, category_id FROM Drink ORDER BY name"
        )),
        "foods": rows_as_dict(connection.execute(
            "SELECT food_id, name, price, category_id FROM Food ORDER BY name"
        )),
    }
    connection.close()
    return jsonify(result)


@app.get("/api/menu")
def menu():
    connection = get_db()
    result = {
        "drinks": rows_as_dict(connection.execute(
            "SELECT drink_id, name, price FROM Drink ORDER BY name"
        )),
        "foods": rows_as_dict(connection.execute(
            "SELECT food_id, name, price FROM Food ORDER BY name"
        )),
    }
    connection.close()
    return jsonify(result)


@app.get("/api/orders")
def orders():
    filters = []
    values = []
    if request.args.get("customer_id"):
        filters.append("o.customer_id = ?")
        values.append(request.args["customer_id"])
    if request.args.get("category_id"):
        filters.append("(d.category_id = ? OR f.category_id = ?)")
        values.append(request.args["category_id"])
        values.append(request.args["category_id"])
    if request.args.get("status"):
        filters.append("o.status = ?")
        values.append(request.args["status"])
    for parameter, operator in (("date_from", ">="), ("date_to", "<=")):
        value = request.args.get(parameter)
        if value:
            try:
                date.fromisoformat(value)
            except ValueError:
                return jsonify({"error": "Dates must use YYYY-MM-DD."}), 400
            filters.append(f"date(o.order_date) {operator} ?")
            values.append(value)
    if request.args.get("date_from") and request.args.get("date_to"):
        if request.args["date_from"] > request.args["date_to"]:
            return jsonify({"error": "Start date must not exceed end date."}), 400
    totals = {}
    for parameter in ("min_total", "max_total"):
        if request.args.get(parameter):
            try:
                value = float(request.args[parameter])
                if not math.isfinite(value) or value < 0:
                    raise ValueError
                totals[parameter] = value
            except ValueError:
                return jsonify({"error": "Totals must be finite nonnegative numbers."}), 400
    if totals.get("min_total", 0) > totals.get("max_total", float("inf")):
        return jsonify({"error": "Minimum total must not exceed maximum total."}), 400
    having = []
    for parameter, operator in (("min_total", ">="), ("max_total", "<=")):
        if parameter in totals:
            having.append(f"ROUND(SUM(COALESCE(d.price, f.price) * oi.quantity), 2) {operator} ?")
            values.append(totals[parameter])
    having_clause = f"HAVING {' AND '.join(having)}" if having else ""
    where_clause = f"WHERE {' AND '.join(filters)}" if filters else ""
    connection = get_db()
    result = connection.execute(
        f"""
        SELECT o.order_id, o.order_date, o.status, o.customer_id,
               MAX(oi.drink_id) AS drink_id, MAX(oi.food_id) AS food_id,
               c.name AS customer_name,
               GROUP_CONCAT(COALESCE(d.name, f.name), ', ') AS item_name,
               SUM(oi.quantity) AS quantity,
               ROUND(SUM(COALESCE(d.price, f.price) * oi.quantity), 2) AS total
        FROM "Order" o
        JOIN Customer c ON c.customer_id = o.customer_id
        JOIN OrderItem oi ON oi.order_id = o.order_id
        LEFT JOIN Drink d ON d.drink_id = oi.drink_id
        LEFT JOIN Food f ON f.food_id = oi.food_id
        {where_clause}
        GROUP BY o.order_id
        {having_clause}
        ORDER BY o.order_id DESC
        """,
        values,
    ).fetchall()
    connection.close()
    return jsonify(rows_as_dict(result))


def validate_order(connection, data):
    if not isinstance(data, dict):
        raise ValueError("An order object is required.")
    try:
        customer_id = int(data["customer_id"])
        item_id = int(data["item_id"])
        quantity = int(data["quantity"])
        if isinstance(data["quantity"], bool) or float(data["quantity"]) != quantity or quantity <= 0:
            raise ValueError
    except (KeyError, TypeError, ValueError, OverflowError):
        raise ValueError("Select a customer and item, and enter a positive whole-number quantity.")
    item_type = data.get("item_type")
    status = data.get("status")
    if not isinstance(item_type, str) or item_type not in ITEM_IDENTIFIERS:
        raise ValueError("Select a valid item type.")
    if not isinstance(status, str) or not connection.execute("SELECT 1 FROM OrderStatus WHERE name = ?", (status,)).fetchone():
        raise ValueError("Select a valid status.")
    if not connection.execute("SELECT 1 FROM Customer WHERE customer_id = ?", (customer_id,)).fetchone():
        raise ValueError("Customer does not exist.")
    table, column = ITEM_IDENTIFIERS[item_type]
    if not connection.execute(f"SELECT 1 FROM {table} WHERE {column} = ?", (item_id,)).fetchone():
        raise ValueError("Item does not exist.")
    return customer_id, status, column, item_id, quantity


@app.post("/api/orders")
def create_order():
    data = request.get_json(silent=True)
    if isinstance(data, dict):
        data = {**data, "status": "Placed"}
    try:
        with closing(get_db()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            customer_id, status, column, item_id, quantity = validate_order(connection, data)
            cursor = connection.execute(
                'INSERT INTO "Order" (customer_id, status) VALUES (?, ?)',
                (customer_id, status),
            )
            connection.execute(
                f"INSERT INTO OrderItem (order_id, {column}, quantity) VALUES (?, ?, ?)",
                (cursor.lastrowid, item_id, quantity),
            )
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    return jsonify({"message": "Order created", "order_id": cursor.lastrowid}), 201


class MissingOrderItemError(Exception):
    pass


@app.put("/api/orders/<int:order_id>")
def update_order(order_id):
    data = request.get_json(silent=True)
    try:
        with closing(get_db()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            if not connection.execute('SELECT 1 FROM "Order" WHERE order_id = ?', (order_id,)).fetchone():
                return jsonify({"error": "Order not found."}), 404
            customer_id, status, column, item_id, quantity = validate_order(connection, data)
            connection.execute(
                'UPDATE "Order" SET customer_id = ?, status = ? WHERE order_id = ?',
                (customer_id, status, order_id),
            )
            cursor = connection.execute(
                "UPDATE OrderItem SET drink_id = ?, food_id = ?, quantity = ? WHERE order_id = ?",
                (item_id if column == "drink_id" else None,
                 item_id if column == "food_id" else None, quantity, order_id),
            )
            if not cursor.rowcount:
                raise MissingOrderItemError
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    except MissingOrderItemError:
        return jsonify({"error": "Order has no items."}), 409
    return jsonify({"message": "Order updated"})


@app.delete("/api/orders/<int:order_id>")
def delete_order(order_id):
    with closing(get_db()) as connection:
        with connection:
            cursor = connection.execute('DELETE FROM "Order" WHERE order_id = ?', (order_id,))
        if not cursor.rowcount:
            return jsonify({"error": "Order not found."}), 404
    return jsonify({"message": "Order deleted"})


@app.cli.command("init-db")
def init_db_command():
    initialize_database()


if __name__ == "__main__":
    initialize_database()
    app.run(debug=True)
