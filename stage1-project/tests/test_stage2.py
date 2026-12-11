"""Run with: python -m unittest discover -s tests -v (from stage1-project)."""
import importlib.util
import os
import sqlite3
from contextlib import closing
from unittest.mock import patch
from pathlib import Path
import tempfile
import unittest


class Stage2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.previous_database = os.environ.get('COFFEE_SHOP_DATABASE')
        os.environ['COFFEE_SHOP_DATABASE'] = str(Path(cls.temp.name) / 'test.db')
        spec = importlib.util.spec_from_file_location('coffee_app', Path(__file__).parents[1] / 'backend' / 'app.py')
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)
        cls.module.initialize_database()
        cls.client = cls.module.app.test_client()

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()
        if cls.previous_database is None:
            os.environ.pop('COFFEE_SHOP_DATABASE', None)
        else:
            os.environ['COFFEE_SHOP_DATABASE'] = cls.previous_database

    def setUp(self):
        db = self.module.get_db()
        db.execute('DELETE FROM "Order"')
        db.commit()
        db.close()
        self.options = self.client.get('/api/options').get_json()
        self.drink = self.options['drinks'][0]
        self.payload = dict(customer_id=self.options['customers'][0]['customer_id'], item_type='drink', item_id=self.drink['drink_id'], quantity=2, status='Placed')

    def create(self):
        response = self.client.post('/api/orders', json=self.payload)
        self.assertEqual(response.status_code, 201)
        return response.get_json()['order_id']

    def test_crud_and_report_before_after(self):
        self.assertEqual(self.client.get('/api/orders').get_json(), [])
        oid = self.create()
        row = self.client.get('/api/orders').get_json()[0]
        self.assertEqual(row['total'], round(self.drink['price'] * 2, 2))
        food = self.options['foods'][0]
        update = dict(self.payload, item_type='food', item_id=food['food_id'], quantity=3, status='Ready')
        self.assertEqual(self.client.put(f'/api/orders/{oid}', json=update).status_code, 200)
        row = self.client.get('/api/orders?status=Ready').get_json()[0]
        self.assertEqual(row['status'], 'Ready')
        self.assertEqual(row['food_id'], food['food_id'])
        self.assertEqual(row['total'], round(food['price'] * 3, 2))
        self.assertEqual(self.client.get('/api/orders?status=Placed').get_json(), [])
        self.assertEqual(self.client.delete(f'/api/orders/{oid}').status_code, 200)
        self.assertEqual(self.client.get('/api/orders').get_json(), [])
        db = self.module.get_db()
        self.assertEqual(db.execute('SELECT COUNT(*) FROM OrderItem').fetchone()[0], 0)
        self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])
        db.close()

    def test_combined_ranges_and_filters(self):
        self.create()
        row = self.client.get('/api/orders').get_json()[0]
        query = dict(customer_id=self.payload['customer_id'], category_id=self.drink['category_id'], status='Placed', date_from=row['order_date'][:10], date_to=row['order_date'][:10], min_total=row['total'], max_total=row['total'])
        self.assertEqual(len(self.client.get('/api/orders', query_string=query).get_json()), 1)
        query['min_total'] = row['total'] + 1
        query.pop('max_total')
        self.assertEqual(self.client.get('/api/orders', query_string=query).get_json(), [])
        self.assertEqual(self.client.get('/api/orders?date_to=2000-01-01').get_json(), [])

    def test_invalid_input_does_not_write(self):
        for change in ({'quantity': 0}, {'quantity': 1.5}, {'item_id': 999999}, {'customer_id': 999999}, {'item_type': 'invalid'}):
            self.assertEqual(self.client.post('/api/orders', json=dict(self.payload, **change)).status_code, 400)
        self.assertEqual(self.client.get('/api/orders').get_json(), [])
        for query in ('min_total=NaN', 'min_total=-1', 'min_total=10&max_total=1', 'date_from=invalid', 'date_from=2026-02-02&date_to=2026-01-01'):
            self.assertEqual(self.client.get('/api/orders?' + query).status_code, 400)
        self.assertEqual(self.client.delete('/api/orders/999999').status_code, 404)
        self.assertEqual(self.client.put('/api/orders/999999', json=self.payload).status_code, 404)

    def test_new_orders_always_start_placed(self):
        for supplied_status in (None, 'Placed', 'Ready', 'Completed', 'invalid', ''):
            with self.subTest(status=supplied_status):
                payload = dict(self.payload)
                payload.pop('status')
                if supplied_status is not None:
                    payload['status'] = supplied_status
                response = self.client.post('/api/orders', json=payload)
                self.assertEqual(response.status_code, 201)
                oid = response.get_json()['order_id']
                db = self.module.get_db()
                self.assertEqual(db.execute('SELECT status FROM "Order" WHERE order_id = ?', (oid,)).fetchone()['status'], 'Placed')
                db.close()
        rows = self.client.get('/api/orders?status=Placed').get_json()
        self.assertEqual(len(rows), 6)
        self.assertEqual(self.client.get('/api/orders?status=Ready').get_json(), [])
        oid = rows[0]['order_id']
        self.assertEqual(self.client.put(f'/api/orders/{oid}', json=dict(self.payload, status='invalid')).status_code, 400)
        self.assertEqual(len(self.client.get('/api/orders?status=Placed').get_json()), 6)

    def test_dropdowns_follow_database(self):
        db = self.module.get_db()
        try:
            db.execute("INSERT INTO Customer (name, email) VALUES ('Demo DB Customer', 'db-demo@example.com')")
            db.execute("INSERT INTO OrderStatus VALUES ('Demo Status', 99)")
            db.commit()
            options = self.client.get('/api/options').get_json()
            self.assertTrue(any(c['name'] == 'Demo DB Customer' for c in options['customers']))
            self.assertIn({'name': 'Demo Status'}, options['statuses'])
            self.assertEqual(len(options['item_types']), 2)
        finally:
            db.execute("DELETE FROM Customer WHERE email = 'db-demo@example.com'")
            db.execute("DELETE FROM OrderStatus WHERE name = 'Demo Status'")
            db.commit()
            db.close()

    def test_report_and_writes_handle_sql_punctuation(self):
        order_id = self.create()
        punctuation = "Customer's \"choice\"; --"
        for field in ('status', 'customer_id', 'category_id'):
            with self.subTest(field=field):
                response = self.client.get('/api/orders', query_string={field: punctuation})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.get_json(), [])
        for field in ('date_from', 'date_to', 'min_total', 'max_total'):
            with self.subTest(field=field):
                self.assertEqual(self.client.get('/api/orders', query_string={field: punctuation}).status_code, 400)
        for field in ('customer_id', 'item_id', 'item_type', 'quantity', 'status'):
            with self.subTest(field=field):
                payload = dict(self.payload, **{field: punctuation})
                response = self.client.put(f'/api/orders/{order_id}', json=payload)
                self.assertEqual(response.status_code, 400)
                if field != 'status':
                    self.assertEqual(self.client.post('/api/orders', json=payload).status_code, 400)
        self.assertEqual(self.client.delete('/api/orders/1%27').status_code, 404)
        with closing(self.module.get_db()) as db, db:
            db.execute("INSERT INTO OrderStatus VALUES (?, ?)", (punctuation, 99))
        try:
            response = self.client.put(f'/api/orders/{order_id}', json=dict(self.payload, status=punctuation))
            self.assertEqual(response.status_code, 200)
            rows = self.client.get('/api/orders', query_string={'status': punctuation}).get_json()
            self.assertEqual([row['order_id'] for row in rows], [order_id])
            self.assertEqual(len(self.client.get('/api/orders').get_json()), 1)
        finally:
            with closing(self.module.get_db()) as db, db:
                db.execute("DELETE FROM OrderStatus WHERE name = ?", (punctuation,))

    def test_order_item_failures_rollback_each_operation(self):
        order_id = self.create()
        for operation in ('INSERT', 'UPDATE', 'DELETE'):
            with self.subTest(operation=operation):
                with closing(self.module.get_db()) as db, db:
                    db.execute(f"""
                        CREATE TRIGGER fail_item BEFORE {operation} ON OrderItem
                        BEGIN SELECT RAISE(ABORT, 'forced item failure'); END
                    """)
                    before = self.order_state(db)
                try:
                    with patch.dict(self.module.app.config, TESTING=True):
                        with self.assertRaisesRegex(sqlite3.IntegrityError, 'forced item failure'):
                            if operation == 'INSERT':
                                self.client.post('/api/orders', json=self.payload)
                            elif operation == 'UPDATE':
                                self.client.put(f'/api/orders/{order_id}', json=dict(self.payload, status='Ready'))
                            else:
                                self.client.delete(f'/api/orders/{order_id}')
                    with closing(self.module.get_db()) as db:
                        self.assertEqual(self.order_state(db), before)
                        self.assertEqual(db.execute('PRAGMA foreign_keys').fetchone()[0], 1)
                        self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])
                finally:
                    with closing(self.module.get_db()) as db, db:
                        db.execute('DROP TRIGGER fail_item')

    def order_state(self, db):
        return (
            [tuple(row) for row in db.execute('SELECT * FROM "Order" ORDER BY order_id')],
            [tuple(row) for row in db.execute('SELECT * FROM OrderItem ORDER BY order_item_id')],
        )

    def test_missing_item_rolls_back_header_update(self):
        order_id = self.create()
        with closing(self.module.get_db()) as db, db:
            db.execute('DELETE FROM OrderItem WHERE order_id = ?', (order_id,))
            before = self.order_state(db)
        response = self.client.put(f'/api/orders/{order_id}', json=dict(self.payload, status='Ready'))
        self.assertEqual(response.status_code, 409)
        with closing(self.module.get_db()) as db:
            self.assertEqual(self.order_state(db), before)

    def test_concurrent_delete_and_update_use_committed_state(self):
        order_id = self.create()
        with closing(self.module.get_db()) as writer:
            writer.execute('BEGIN IMMEDIATE')
            writer.execute('DELETE FROM "Order" WHERE order_id = ?', (order_id,))
            with closing(self.module.get_db()) as reader:
                orders, items = self.order_state(reader)
                self.assertEqual((len(orders), len(items)), (1, 1))

            get_db = self.module.get_db

            def short_timeout_connection():
                connection = get_db()
                connection.execute('PRAGMA busy_timeout = 20')
                return connection

            with patch.object(self.module, 'get_db', side_effect=short_timeout_connection):
                with patch.dict(self.module.app.config, TESTING=True):
                    with self.assertRaises(sqlite3.OperationalError) as error:
                        self.client.put(f'/api/orders/{order_id}', json=self.payload)
                    self.assertEqual(error.exception.sqlite_errorcode, sqlite3.SQLITE_BUSY)
            writer.commit()
        self.assertEqual(self.client.put(f'/api/orders/{order_id}', json=self.payload).status_code, 404)
        with closing(self.module.get_db()) as db:
            self.assertEqual(self.order_state(db), ([], []))

    def test_customer_report_and_cascade_use_indexes(self):
        statements = []
        get_db = self.module.get_db

        def traced_connection():
            connection = get_db()
            connection.set_trace_callback(statements.append)
            return connection

        self.create()
        with patch.object(self.module, 'get_db', side_effect=traced_connection):
            response = self.client.get('/api/orders', query_string={'customer_id': self.payload['customer_id']})
            self.assertEqual(len(response.get_json()), 1)
        report = next(sql for sql in statements if 'JOIN OrderItem' in sql)

        with closing(get_db()) as db:
            def plan(sql, args=()):
                return [row['detail'] for row in db.execute('EXPLAIN QUERY PLAN ' + sql, args)]

            report_plan = plan(report)
            self.assertTrue(any('idx_order_customer' in row for row in report_plan), report_plan)
            self.assertTrue(any('idx_orderitem_order' in row for row in report_plan), report_plan)
            cascade_plan = plan('DELETE FROM "Order" WHERE order_id = ?', (1,))
            self.assertTrue(any('idx_orderitem_order' in row
                                for row in cascade_plan), cascade_plan)


if __name__ == '__main__':
    unittest.main()
