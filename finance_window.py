import sys
from datetime import datetime
from decimal import Decimal

import mysql.connector
from mysql.connector import Error

from PyQt6.QtCore import QDate, Qt
from PyQt6.QtGui import QTextDocument
from PyQt6.QtPrintSupport import QPrinter
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QHBoxLayout,
    QGridLayout, QDialog, QLineEdit, QComboBox, QMessageBox,
    QDateEdit, QHeaderView, QFileDialog, QCompleter
)

DB_CONFIG = {
    "host": "127.0.0.1",
    "user": "root",
    "password": "root",
    "database": "autoservice_tv",
    "port": 3306,
    "use_pure": True
}

def get_connection():
    try:
        return mysql.connector.connect(**DB_CONFIG)

    except Exception as error:
        import traceback

        print("=" * 50)
        print(traceback.format_exc())
        print("=" * 50)

        QMessageBox.critical(
            None,
            "Ошибка БД",
            f"{type(error).__name__}\n\n{error}"
        )
        return None

def fetch_all(query, params=None):
    connection = get_connection()
    if connection is None:
        return []

    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(query, params or ())
        result = cursor.fetchall()
        cursor.close()
        return result
    except Error as error:
        QMessageBox.critical(None, "Ошибка БД", f"Ошибка выполнения запроса:\n{error}")
        return []
    finally:
        connection.close()


def fetch_one(query, params=None):
    connection = get_connection()
    if connection is None:
        return None

    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(query, params or ())
        result = cursor.fetchone()
        cursor.close()
        return result
    except Error as error:
        QMessageBox.critical(None, "Ошибка БД", f"Ошибка выполнения запроса:\n{error}")
        return None
    finally:
        connection.close()


def check_user(login, password):
    return fetch_one("""
        SELECT
            users.id,
            users.username,
            roles.name AS role,
            employees.full_name
        FROM users
        JOIN roles ON users.role_id = roles.id
        LEFT JOIN employees ON users.employee_id = employees.id
        WHERE users.username = %s
          AND users.password_hash = SHA2(%s, 256)
          AND (employees.is_active = 1 OR employees.is_active IS NULL)
    """, (login, password))


def get_clients():
    return fetch_all("""
        SELECT id, full_name
        FROM clients
        ORDER BY full_name
    """)


def get_cars():
    return fetch_all("""
        SELECT
            cars.id,
            cars.client_id,
            cars.brand,
            cars.model,
            cars.plate_number,
            clients.full_name AS client_name
        FROM cars
        JOIN clients ON cars.client_id = clients.id
        ORDER BY clients.full_name, cars.brand, cars.model
    """)


def get_services():
    return fetch_all("""
        SELECT id, name, price
        FROM services
        ORDER BY name
    """)


def get_parts():
    return fetch_all("""
        SELECT
            parts.id,
            parts.name,
            parts.sale_price AS price,
            COALESCE(SUM(stock.quantity - stock.reserved_quantity), 0) AS available_quantity
        FROM parts
        LEFT JOIN stock ON stock.part_id = parts.id
        GROUP BY parts.id, parts.name, parts.sale_price
        ORDER BY parts.name
    """)


def get_orders_without_invoice():
    return fetch_all("""
        SELECT
            orders.id,
            orders.order_number,
            clients.full_name AS client_name,
            CONCAT(cars.brand, ' ', cars.model, ', ', COALESCE(cars.plate_number, '')) AS car_name,
            orders.total_amount,
            orders.status
        FROM orders
        JOIN clients ON orders.client_id = clients.id
        JOIN cars ON orders.car_id = cars.id
        LEFT JOIN invoices ON invoices.order_id = orders.id
        WHERE invoices.id IS NULL
        ORDER BY orders.id DESC
    """)


def get_next_invoice_number():
    row = fetch_one("SELECT COUNT(*) + 1 AS next_number FROM invoices")
    next_number = int(row["next_number"]) if row else 1
    return f"СЧ-{next_number:04d}"


def get_next_order_number():
    row = fetch_one("SELECT COUNT(*) + 1 AS next_number FROM orders")
    next_number = int(row["next_number"]) if row else 1
    return f"ЗН-{next_number:04d}"


def get_invoices(search_text="", status="Все"):
    query = """
        SELECT
            invoices.id,
            invoices.invoice_number,
            orders.order_number,
            clients.full_name AS client,
            CONCAT(cars.brand, ' ', cars.model, ', ', COALESCE(cars.plate_number, '')) AS car,
            DATE_FORMAT(invoices.invoice_date, '%d.%m.%Y') AS date_created,
            invoices.total,
            invoices.paid,
            invoices.status
        FROM invoices
        JOIN orders ON invoices.order_id = orders.id
        JOIN clients ON orders.client_id = clients.id
        JOIN cars ON orders.car_id = cars.id
        WHERE 1 = 1
    """

    params = []

    if search_text:
        query += """
            AND (
                clients.full_name LIKE %s
                OR orders.order_number LIKE %s
                OR invoices.invoice_number LIKE %s
            )
        """
        like_text = f"%{search_text}%"
        params.extend([like_text, like_text, like_text])

    if status != "Все":
        query += " AND invoices.status = %s"
        params.append(status)

    query += " ORDER BY invoices.id DESC"

    return fetch_all(query, params)


def create_invoice_for_existing_order(order_id):
    order = fetch_one("""
        SELECT id, total_amount
        FROM orders
        WHERE id = %s
    """, (order_id,))

    if order is None:
        QMessageBox.warning(None, "Ошибка", "Заказ-наряд не найден")
        return None

    existing_invoice = fetch_one("""
        SELECT id
        FROM invoices
        WHERE order_id = %s
    """, (order_id,))

    if existing_invoice:
        QMessageBox.warning(None, "Ошибка", "Для выбранного заказ-наряда уже создан счет")
        return None

    connection = get_connection()
    if connection is None:
        return None

    try:
        cursor = connection.cursor()
        invoice_number = get_next_invoice_number()

        cursor.execute("""
            INSERT INTO invoices
            (order_id, invoice_number, invoice_date, total, paid, status)
            VALUES (%s, %s, CURDATE(), %s, 0, 'Не оплачен')
        """, (order_id, invoice_number, order["total_amount"]))

        invoice_id = cursor.lastrowid
        connection.commit()
        return invoice_id

    except Error as error:
        connection.rollback()
        QMessageBox.critical(None, "Ошибка БД", f"Не удалось создать счет:\n{error}")
        return None

    finally:
        cursor.close()
        connection.close()


def create_order_and_invoice(client_id, car_id, order_number, selected_services, selected_parts):
    connection = get_connection()
    if connection is None:
        return None

    try:
        cursor = connection.cursor()

        services_total = sum(Decimal(str(service["price"])) for service in selected_services)
        parts_total = sum(Decimal(str(part["price"])) for part in selected_parts)
        total = services_total + parts_total

        if not order_number:
            order_number = get_next_order_number()

        cursor.execute("""
            INSERT INTO orders
            (client_id, car_id, order_number, order_date, status, description, total_amount)
            VALUES (%s, %s, %s, NOW(), 'Готов', 'Заказ-наряд создан через финансовый модуль', %s)
        """, (client_id, car_id, order_number, total))

        order_id = cursor.lastrowid

        for service in selected_services:
            cursor.execute("""
                INSERT INTO order_services (order_id, service_id, quantity, price)
                VALUES (%s, %s, %s, %s)
            """, (order_id, service["id"], 1, service["price"]))

        for part in selected_parts:
            cursor.execute("""
                INSERT INTO order_parts (order_id, part_id, quantity, price)
                VALUES (%s, %s, %s, %s)
            """, (order_id, part["id"], 1, part["price"]))

        if selected_parts:
            document_number = f"РХ-{order_id:04d}"

            cursor.execute("""
                INSERT INTO outgoing
                (document_number, order_id, outgoing_date, notes)
                VALUES (%s, %s, CURDATE(), %s)
            """, (document_number, order_id, f"Выдача запчастей по заказ-наряду {order_number}"))

            outgoing_id = cursor.lastrowid

            for part in selected_parts:
                cursor.execute("""
                    INSERT INTO outgoing_items (outgoing_id, part_id, quantity, price)
                    VALUES (%s, %s, %s, %s)
                """, (outgoing_id, part["id"], 1, part["price"]))

                cursor.execute("""
                    UPDATE stock
                    SET quantity = quantity - 1
                    WHERE part_id = %s AND quantity > 0
                    ORDER BY quantity DESC
                    LIMIT 1
                """, (part["id"],))

        invoice_number = get_next_invoice_number()

        cursor.execute("""
            INSERT INTO invoices
            (order_id, invoice_number, invoice_date, total, paid, status)
            VALUES (%s, %s, CURDATE(), %s, 0, 'Не оплачен')
        """, (order_id, invoice_number, total))

        invoice_id = cursor.lastrowid

        connection.commit()
        return invoice_id

    except Error as error:
        connection.rollback()
        QMessageBox.critical(None, "Ошибка БД", f"Не удалось создать заказ-наряд и счет:\n{error}")
        return None

    finally:
        cursor.close()
        connection.close()


def get_invoice_details(invoice_id):
    invoice = fetch_one("""
        SELECT
            invoices.id,
            invoices.invoice_number,
            orders.order_number AS `order`,
            clients.full_name AS client,
            CONCAT(cars.brand, ' ', cars.model, ', ', COALESCE(cars.plate_number, '')) AS car,
            invoices.total,
            invoices.paid,
            invoices.status
        FROM invoices
        JOIN orders ON invoices.order_id = orders.id
        JOIN clients ON orders.client_id = clients.id
        JOIN cars ON orders.car_id = cars.id
        WHERE invoices.id = %s
    """, (invoice_id,))

    if invoice is None:
        return None

    invoice["works"] = fetch_all("""
        SELECT services.name, order_services.price
        FROM invoices
        JOIN orders ON invoices.order_id = orders.id
        JOIN order_services ON order_services.order_id = orders.id
        JOIN services ON order_services.service_id = services.id
        WHERE invoices.id = %s
    """, (invoice_id,))

    invoice["parts"] = fetch_all("""
        SELECT parts.name, order_parts.price
        FROM invoices
        JOIN orders ON invoices.order_id = orders.id
        JOIN order_parts ON order_parts.order_id = orders.id
        JOIN parts ON order_parts.part_id = parts.id
        WHERE invoices.id = %s
    """, (invoice_id,))

    return invoice


def register_payment_in_db(invoice_id, payment_sum, payment_type, payment_date):
    connection = get_connection()
    if connection is None:
        return False

    try:
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT total, paid
            FROM invoices
            WHERE id = %s
        """, (invoice_id,))

        invoice = cursor.fetchone()

        if invoice is None:
            return False

        total = Decimal(str(invoice["total"]))
        paid = Decimal(str(invoice["paid"]))
        payment_sum_decimal = Decimal(str(payment_sum))

        new_paid = paid + payment_sum_decimal
        new_status = "Частично оплачен" if new_paid < total else "Оплачен"

        cursor.execute("""
            INSERT INTO payments (invoice_id, amount, payment_date, payment_type)
            VALUES (%s, %s, %s, %s)
        """, (invoice_id, payment_sum_decimal, payment_date, payment_type))

        cursor.execute("""
            UPDATE invoices
            SET paid = %s, status = %s
            WHERE id = %s
        """, (new_paid, new_status, invoice_id))

        connection.commit()
        return True

    except Error as error:
        connection.rollback()
        QMessageBox.critical(None, "Ошибка БД", f"Не удалось зарегистрировать оплату:\n{error}")
        return False

    finally:
        cursor.close()
        connection.close()


def get_payments_report():
    return fetch_all("""
        SELECT
            invoices.invoice_number,
            orders.order_number,
            clients.full_name AS client,
            payments.amount,
            DATE_FORMAT(payments.payment_date, '%d.%m.%Y') AS payment_date,
            payments.payment_type
        FROM payments
        JOIN invoices ON payments.invoice_id = invoices.id
        JOIN orders ON invoices.order_id = orders.id
        JOIN clients ON orders.client_id = clients.id
        ORDER BY payments.payment_date DESC, payments.id DESC
    """)


def get_unpaid_invoices():
    return fetch_all("""
        SELECT
            invoices.id,
            invoices.invoice_number,
            orders.order_number,
            clients.full_name AS client,
            invoices.total,
            invoices.paid,
            invoices.total - invoices.paid AS debt
        FROM invoices
        JOIN orders ON invoices.order_id = orders.id
        JOIN clients ON orders.client_id = clients.id
        WHERE invoices.status != 'Оплачен'
        ORDER BY debt DESC
    """)


def apply_light_theme(app):
    app.setStyleSheet("""
        QWidget {
            background-color: #f5f5f5;
            color: #222222;
            font-size: 14px;
            font-family: Segoe UI;
        }

        QLabel {
            color: #222222;
        }

        QLineEdit, QComboBox, QDateEdit {
            background-color: #ffffff;
            color: #222222;
            border: 1px solid #cfcfcf;
            border-radius: 8px;
            padding: 6px;
        }

        QLineEdit:focus,
        QComboBox:focus,
        QDateEdit:focus {
            border: 2px solid #2563EB;
        }

        QPushButton {
            background-color: #2563EB;
            color: white;
            border: none;
            border-radius: 8px;
            padding: 8px 14px;
            font-weight: bold;
        }

        QPushButton:hover {
            background-color: #3B82F6;
        }

        QPushButton:pressed {
            background-color: #1D4ED8;
        }

        QPushButton:disabled {
            background-color: #cccccc;
            color: #666666;
        }

        QTableWidget {
            background-color: #ffffff;
            color: #222222;
            border: 1px solid #dcdcdc;
            gridline-color: #e5e5e5;
            selection-background-color: #BFDBFE;
            selection-color: #000000;
        }

        QHeaderView::section {
            background-color: #EFF6FF;
            color: #222222;
            padding: 8px;
            border: 1px solid #d6d6d6;
            font-weight: bold;
        }

        QMessageBox {
            background-color: #ffffff;
        }
    """)


def generate_receipt_pdf(invoice, payment_sum, payment_type, file_path):
    current_datetime = datetime.now().strftime("%d.%m.%Y %H:%M")

    works_rows = ""
    for work in invoice["works"]:
        works_rows += f"""
        <tr>
            <td>{work["name"]}</td>
            <td>{work["price"]} руб.</td>
        </tr>
        """

    parts_rows = ""
    for part in invoice["parts"]:
        parts_rows += f"""
        <tr>
            <td>{part["name"]}</td>
            <td>{part["price"]} руб.</td>
        </tr>
        """

    debt = float(invoice["total"]) - float(invoice["paid"])

    html = f"""
    <html>
    <head>
        <meta charset="UTF-8">
        <style>
            body {{
                font-family: Arial;
                font-size: 12pt;
            }}

            h1 {{
                text-align: center;
            }}

            table {{
                width: 100%;
                border-collapse: collapse;
                margin-top: 10px;
            }}

            th, td {{
                border: 1px solid black;
                padding: 6px;
            }}

            .info {{
                margin-bottom: 8px;
            }}

            .total {{
                font-weight: bold;
                margin-top: 12px;
            }}
        </style>
    </head>
    <body>
        <h1>Чек об оплате</h1>

        <p class="info"><b>Автосервис:</b> «ТВ»</p>
        <p class="info"><b>Адрес:</b> г. Москва, ул. Соловьиная Роща, д. 16</p>
        <p class="info"><b>Дата формирования:</b> {current_datetime}</p>

        <p class="info"><b>Номер счета:</b> {invoice["invoice_number"]}</p>
        <p class="info"><b>Заказ-наряд:</b> {invoice["order"]}</p>
        <p class="info"><b>Клиент:</b> {invoice["client"]}</p>
        <p class="info"><b>Автомобиль:</b> {invoice["car"]}</p>

        <h3>Выполненные работы</h3>
        <table>
            <tr>
                <th>Наименование работы</th>
                <th>Стоимость</th>
            </tr>
            {works_rows}
        </table>

        <h3>Использованные запасные части</h3>
        <table>
            <tr>
                <th>Наименование запчасти</th>
                <th>Стоимость</th>
            </tr>
            {parts_rows}
        </table>

        <p class="total">Итоговая сумма счета: {invoice["total"]} руб.</p>
        <p class="total">Сумма текущей оплаты: {payment_sum} руб.</p>
        <p class="total">Всего оплачено: {invoice["paid"]} руб.</p>
        <p class="total">Остаток задолженности: {debt} руб.</p>

        <p><b>Тип оплаты:</b> {payment_type}</p>
        <p><b>Статус счета:</b> {invoice["status"]}</p>

        <br><br>
        <p>Спасибо за обращение в автосервис «ТВ»!</p>
        <p>Подпись сотрудника: __________________________</p>
    </body>
    </html>
    """

    document = QTextDocument()
    document.setHtml(html)

    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(file_path)

    document.print(printer)


class LoginWindow(QDialog):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("Авторизация")
        self.setFixedSize(360, 230)
        self.role = None
        self.full_name = None

        self.title_label = QLabel("Вход в систему")
        self.login_input = QLineEdit()
        self.password_input = QLineEdit()

        self.login_input.setPlaceholderText("Логин")
        self.password_input.setPlaceholderText("Пароль")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)

        self.login_button = QPushButton("Войти")

        layout = QVBoxLayout()
        layout.addWidget(self.title_label)
        layout.addWidget(self.login_input)
        layout.addWidget(self.password_input)
        layout.addWidget(self.login_button)

        self.setLayout(layout)

        self.login_button.clicked.connect(self.check_login)

    def check_login(self):
        login = self.login_input.text().strip()
        password = self.password_input.text().strip()

        if not login or not password:
            QMessageBox.warning(self, "Ошибка", "Введите логин и пароль")
            return

        user = check_user(login, password)

        if user:
            if user["role"] not in ("admin", "accountant"):
                QMessageBox.warning(
                    self,
                    "Доступ запрещен",
                    "Вход в финансовый модуль разрешен только администратору и бухгалтеру"
                )
                return

            self.role = user["role"]
            self.full_name = user["full_name"] or user["username"]
            self.accept()

        else:
            QMessageBox.warning(self, "Ошибка", "Неверный логин или пароль")


class CreateInvoiceWindow(QDialog):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("Создание счета")
        self.setFixedSize(950, 720)

        self.selected_services = []
        self.selected_parts = []

        self.clients = get_clients()
        self.cars = get_cars()
        self.services = get_services()
        self.parts = get_parts()
        self.orders_without_invoice = get_orders_without_invoice()

        self.mode_input = QComboBox()
        self.mode_input.addItems([
            "Создать счет по существующему заказ-наряду",
            "Создать новый заказ-наряд и счет"
        ])

        self.existing_order_input = QComboBox()
        self.load_orders_without_invoice()

        self.client_input = QComboBox()
        self.client_input.setEditable(True)
        self.client_input.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)

        for client in self.clients:
            self.client_input.addItem(client["full_name"], client["id"])

        client_completer = QCompleter([client["full_name"] for client in self.clients])
        client_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        client_completer.setFilterMode(Qt.MatchFlag.MatchContains)
        client_completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.client_input.setCompleter(client_completer)

        self.car_input = QComboBox()
        self.load_cars_for_client()

        self.order_input = QLineEdit()
        self.order_input.setPlaceholderText("Например: ЗН-0004. Можно оставить пустым.")

        self.service_input = QComboBox()
        for service in self.services:
            self.service_input.addItem(
                f"{service['name']} — {service['price']} руб.",
                service
            )

        self.part_input = QComboBox()
        for part in self.parts:
            self.part_input.addItem(
                f"{part['name']} — {part['price']} руб. | Остаток: {part['available_quantity']}",
                part
            )

        self.add_service_button = QPushButton("Добавить услугу")
        self.remove_service_button = QPushButton("Удалить услугу")

        self.add_part_button = QPushButton("Добавить запчасть")
        self.remove_part_button = QPushButton("Удалить запчасть")

        self.services_table = QTableWidget()
        self.services_table.setColumnCount(2)
        self.services_table.setHorizontalHeaderLabels(["Услуга", "Стоимость"])
        self.services_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)

        self.parts_table = QTableWidget()
        self.parts_table.setColumnCount(2)
        self.parts_table.setHorizontalHeaderLabels(["Запчасть", "Стоимость"])
        self.parts_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)

        self.total_label = QLabel("Итоговая сумма: 0 руб.")

        self.save_button = QPushButton("Создать счет")
        self.cancel_button = QPushButton("Отмена")

        main_layout = QVBoxLayout()

        mode_layout = QGridLayout()
        mode_layout.addWidget(QLabel("Режим:"), 0, 0)
        mode_layout.addWidget(self.mode_input, 0, 1)
        mode_layout.addWidget(QLabel("Существующий заказ-наряд:"), 1, 0)
        mode_layout.addWidget(self.existing_order_input, 1, 1)
        main_layout.addLayout(mode_layout)

        form_layout = QGridLayout()
        form_layout.addWidget(QLabel("Клиент:"), 0, 0)
        form_layout.addWidget(self.client_input, 0, 1)
        form_layout.addWidget(QLabel("Автомобиль:"), 1, 0)
        form_layout.addWidget(self.car_input, 1, 1)
        form_layout.addWidget(QLabel("Номер заказ-наряда:"), 2, 0)
        form_layout.addWidget(self.order_input, 2, 1)
        main_layout.addLayout(form_layout)

        service_layout = QHBoxLayout()
        service_layout.addWidget(QLabel("Услуга:"))
        service_layout.addWidget(self.service_input)
        service_layout.addWidget(self.add_service_button)
        service_layout.addWidget(self.remove_service_button)

        main_layout.addLayout(service_layout)
        main_layout.addWidget(QLabel("Выбранные услуги"))
        main_layout.addWidget(self.services_table)

        part_layout = QHBoxLayout()
        part_layout.addWidget(QLabel("Запчасть:"))
        part_layout.addWidget(self.part_input)
        part_layout.addWidget(self.add_part_button)
        part_layout.addWidget(self.remove_part_button)

        main_layout.addLayout(part_layout)
        main_layout.addWidget(QLabel("Выбранные запасные части"))
        main_layout.addWidget(self.parts_table)

        main_layout.addWidget(self.total_label)

        button_layout = QHBoxLayout()
        button_layout.addWidget(self.save_button)
        button_layout.addWidget(self.cancel_button)
        main_layout.addLayout(button_layout)

        self.setLayout(main_layout)

        self.mode_input.currentIndexChanged.connect(self.update_mode_visibility)
        self.client_input.currentIndexChanged.connect(self.load_cars_for_client)
        self.client_input.lineEdit().editingFinished.connect(self.load_cars_for_client)

        self.add_service_button.clicked.connect(self.add_service)
        self.remove_service_button.clicked.connect(self.remove_service)
        self.add_part_button.clicked.connect(self.add_part)
        self.remove_part_button.clicked.connect(self.remove_part)
        self.save_button.clicked.connect(self.create_invoice)
        self.cancel_button.clicked.connect(self.close)

        self.update_mode_visibility()

    def load_orders_without_invoice(self):
        self.existing_order_input.clear()

        if not self.orders_without_invoice:
            self.existing_order_input.addItem("Нет заказ-нарядов без счета", None)
            return

        for order in self.orders_without_invoice:
            text = (
                f"{order['order_number']} | {order['client_name']} | "
                f"{order['car_name']} | {order['total_amount']} руб."
            )
            self.existing_order_input.addItem(text, order["id"])

    def get_selected_client_id(self):
        current_text = self.client_input.currentText().strip().lower()

        for client in self.clients:
            if client["full_name"].lower() == current_text:
                return client["id"]

        return self.client_input.currentData()

    def update_mode_visibility(self):
        use_existing = self.mode_input.currentIndex() == 0

        self.existing_order_input.setEnabled(use_existing)

        self.client_input.setEnabled(not use_existing)
        self.car_input.setEnabled(not use_existing)
        self.order_input.setEnabled(not use_existing)
        self.service_input.setEnabled(not use_existing)
        self.part_input.setEnabled(not use_existing)
        self.add_service_button.setEnabled(not use_existing)
        self.remove_service_button.setEnabled(not use_existing)
        self.add_part_button.setEnabled(not use_existing)
        self.remove_part_button.setEnabled(not use_existing)
        self.services_table.setEnabled(not use_existing)
        self.parts_table.setEnabled(not use_existing)

        if use_existing:
            self.total_label.setText("Сумма будет взята из выбранного заказ-наряда")
        else:
            self.update_total()

    def load_cars_for_client(self):
        if not hasattr(self, "car_input"):
            return

        self.car_input.clear()
        client_id = self.get_selected_client_id()

        for car in self.cars:
            if car["client_id"] == client_id:
                self.car_input.addItem(
                    f"{car['brand']} {car['model']}, {car['plate_number']}",
                    car["id"]
                )

    def add_service(self):
        service = self.service_input.currentData()
        if service:
            self.selected_services.append(service)
            self.update_services_table()
            self.update_total()

    def remove_service(self):
        row = self.services_table.currentRow()

        if row == -1:
            QMessageBox.warning(self, "Ошибка", "Выберите услугу для удаления")
            return

        self.selected_services.pop(row)
        self.update_services_table()
        self.update_total()

    def add_part(self):
        index = self.part_input.currentIndex()
        part = self.part_input.currentData()

        if not part:
            return

        available = int(part["available_quantity"])

        if available <= 0:
            QMessageBox.warning(self, "Ошибка", "Данной запчасти нет на складе")
            return

        self.selected_parts.append(part)
        part["available_quantity"] -= 1

        self.part_input.setItemText(
            index,
            f"{part['name']} — {part['price']} руб. | Остаток: {part['available_quantity']}"
        )

        self.update_parts_table()
        self.update_total()

    def remove_part(self):
        row = self.parts_table.currentRow()

        if row == -1:
            QMessageBox.warning(self, "Ошибка", "Выберите запчасть для удаления")
            return

        removed_part = self.selected_parts.pop(row)

        for i in range(self.part_input.count()):
            combo_part = self.part_input.itemData(i)

            if combo_part["id"] == removed_part["id"]:
                combo_part["available_quantity"] += 1

                self.part_input.setItemText(
                    i,
                    f"{combo_part['name']} — {combo_part['price']} руб. | Остаток: {combo_part['available_quantity']}"
                )
                break

        self.update_parts_table()
        self.update_total()

    def update_services_table(self):
        self.services_table.setRowCount(len(self.selected_services))

        for row, service in enumerate(self.selected_services):
            self.services_table.setItem(row, 0, QTableWidgetItem(service["name"]))
            self.services_table.setItem(row, 1, QTableWidgetItem(str(service["price"])))

    def update_parts_table(self):
        self.parts_table.setRowCount(len(self.selected_parts))

        for row, part in enumerate(self.selected_parts):
            self.parts_table.setItem(row, 0, QTableWidgetItem(part["name"]))
            self.parts_table.setItem(row, 1, QTableWidgetItem(str(part["price"])))

    def calculate_total(self):
        services_sum = sum(float(service["price"]) for service in self.selected_services)
        parts_sum = sum(float(part["price"]) for part in self.selected_parts)
        return services_sum + parts_sum

    def update_total(self):
        total = self.calculate_total()
        self.total_label.setText(f"Итоговая сумма: {total} руб.")

    def create_invoice(self):
        use_existing = self.mode_input.currentIndex() == 0

        if use_existing:
            order_id = self.existing_order_input.currentData()

            if not order_id:
                QMessageBox.warning(self, "Ошибка", "Нет доступного заказ-наряда для создания счета")
                return

            invoice_id = create_invoice_for_existing_order(order_id)

        else:
            client_id = self.get_selected_client_id()
            car_id = self.car_input.currentData()
            order_number = self.order_input.text().strip()

            if not client_id:
                QMessageBox.warning(self, "Ошибка", "Выберите клиента из списка")
                return

            if not car_id:
                QMessageBox.warning(self, "Ошибка", "Выберите автомобиль")
                return

            if not self.selected_services and not self.selected_parts:
                QMessageBox.warning(self, "Ошибка", "Добавьте хотя бы одну услугу или запчасть")
                return

            invoice_id = create_order_and_invoice(
                client_id,
                car_id,
                order_number,
                self.selected_services,
                self.selected_parts
            )

        if invoice_id:
            QMessageBox.information(self, "Успешно", "Счет успешно создан")
            self.close()
        else:
            QMessageBox.warning(self, "Ошибка", "Не удалось создать счет")


class PaymentWindow(QDialog):
    def __init__(self, invoice):
        super().__init__()

        self.invoice = invoice

        self.setWindowTitle("Регистрация оплаты")
        self.setFixedSize(480, 340)

        debt = float(self.invoice["total"]) - float(self.invoice["paid"])

        self.info_label = QLabel(
            f"Счет: {self.invoice['invoice_number']}\n"
            f"Заказ-наряд: {self.invoice['order']}\n"
            f"Клиент: {self.invoice['client']}\n"
            f"Итоговая сумма: {self.invoice['total']} руб.\n"
            f"Оплачено: {self.invoice['paid']} руб.\n"
            f"Остаток задолженности: {debt} руб."
        )

        self.amount_input = QLineEdit()
        self.amount_input.setPlaceholderText("Введите сумму оплаты")

        self.payment_type_input = QComboBox()
        self.payment_type_input.addItems([
            "Наличный расчет",
            "Безналичный расчет",
            "Карта",
            "Перевод"
        ])

        self.date_input = QDateEdit()
        self.date_input.setDate(QDate.currentDate())
        self.date_input.setCalendarPopup(True)

        self.save_button = QPushButton("Зарегистрировать оплату и создать PDF-чек")
        self.cancel_button = QPushButton("Отмена")

        layout = QGridLayout()

        layout.addWidget(self.info_label, 0, 0, 1, 2)

        layout.addWidget(QLabel("Сумма оплаты:"), 1, 0)
        layout.addWidget(self.amount_input, 1, 1)

        layout.addWidget(QLabel("Тип оплаты:"), 2, 0)
        layout.addWidget(self.payment_type_input, 2, 1)

        layout.addWidget(QLabel("Дата оплаты:"), 3, 0)
        layout.addWidget(self.date_input, 3, 1)

        button_layout = QHBoxLayout()
        button_layout.addWidget(self.save_button)
        button_layout.addWidget(self.cancel_button)

        layout.addLayout(button_layout, 4, 0, 1, 2)
        self.setLayout(layout)

        self.save_button.clicked.connect(self.register_payment)
        self.cancel_button.clicked.connect(self.close)

    def register_payment(self):
        try:
            payment_sum = float(self.amount_input.text())
        except ValueError:
            QMessageBox.warning(self, "Ошибка", "Введите корректную сумму оплаты")
            return

        debt = float(self.invoice["total"]) - float(self.invoice["paid"])

        if payment_sum <= 0:
            QMessageBox.warning(self, "Ошибка", "Сумма оплаты должна быть больше нуля")
            return

        if payment_sum > debt:
            QMessageBox.warning(self, "Ошибка", "Сумма оплаты не может превышать задолженность")
            return

        payment_type = self.payment_type_input.currentText()
        payment_date = self.date_input.date().toString("yyyy-MM-dd")

        success = register_payment_in_db(
            self.invoice["id"],
            payment_sum,
            payment_type,
            payment_date
        )

        if not success:
            QMessageBox.warning(self, "Ошибка", "Не удалось зарегистрировать оплату")
            return

        updated_invoice = get_invoice_details(self.invoice["id"])

        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить чек",
            f"check_{self.invoice['invoice_number']}.pdf",
            "PDF Files (*.pdf)"
        )

        if file_path:
            generate_receipt_pdf(updated_invoice, payment_sum, payment_type, file_path)
            QMessageBox.information(self, "Успешно", "Оплата зарегистрирована, PDF-чек сохранен")
        else:
            QMessageBox.information(self, "Успешно", "Оплата зарегистрирована без сохранения PDF-чека")

        self.close()


class ReportsWindow(QDialog):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("Отчеты")
        self.setFixedSize(900, 520)

        self.report_type = QComboBox()
        self.report_type.addItems([
            "Отчет по оплатам",
            "Список неоплаченных счетов"
        ])

        self.create_button = QPushButton("Сформировать отчет")

        self.table = QTableWidget()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)

        layout = QVBoxLayout()

        filter_layout = QHBoxLayout()
        filter_layout.addWidget(QLabel("Тип отчета:"))
        filter_layout.addWidget(self.report_type)
        filter_layout.addWidget(self.create_button)

        layout.addLayout(filter_layout)
        layout.addWidget(self.table)

        self.setLayout(layout)

        self.create_button.clicked.connect(self.load_report)

    def load_report(self):
        if self.report_type.currentText() == "Отчет по оплатам":
            self.load_payments_report()
        else:
            self.load_unpaid_report()

    def load_payments_report(self):
        rows = get_payments_report()

        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels([
            "№ счета",
            "Заказ-наряд",
            "Клиент",
            "Сумма оплаты",
            "Дата",
            "Тип оплаты"
        ])

        self.table.setRowCount(len(rows))

        for row, payment in enumerate(rows):
            self.table.setItem(row, 0, QTableWidgetItem(payment["invoice_number"]))
            self.table.setItem(row, 1, QTableWidgetItem(payment["order_number"]))
            self.table.setItem(row, 2, QTableWidgetItem(payment["client"]))
            self.table.setItem(row, 3, QTableWidgetItem(str(payment["amount"])))
            self.table.setItem(row, 4, QTableWidgetItem(payment["payment_date"]))
            self.table.setItem(row, 5, QTableWidgetItem(payment["payment_type"]))

    def load_unpaid_report(self):
        rows = get_unpaid_invoices()

        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels([
            "№ счета",
            "Заказ-наряд",
            "Клиент",
            "Итоговая сумма",
            "Оплачено",
            "Задолженность"
        ])

        self.table.setRowCount(len(rows))

        for row, invoice in enumerate(rows):
            self.table.setItem(row, 0, QTableWidgetItem(invoice["invoice_number"]))
            self.table.setItem(row, 1, QTableWidgetItem(invoice["order_number"]))
            self.table.setItem(row, 2, QTableWidgetItem(invoice["client"]))
            self.table.setItem(row, 3, QTableWidgetItem(str(invoice["total"])))
            self.table.setItem(row, 4, QTableWidgetItem(str(invoice["paid"])))
            self.table.setItem(row, 5, QTableWidgetItem(str(invoice["debt"])))


class MainWindow(QMainWindow):
    def __init__(self, role, full_name):
        super().__init__()

        self.role = role
        self.full_name = full_name

        self.setWindowTitle(f"Автосервис ТВ — финансовый учет | {self.full_name} ({self.role})")
        self.setMinimumSize(1200, 680)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Поиск по клиенту, счету или номеру заказ-наряда")

        self.status_filter = QComboBox()
        self.status_filter.addItems([
            "Все",
            "Не оплачен",
            "Частично оплачен",
            "Оплачен"
        ])

        self.table = QTableWidget()
        self.table.setColumnCount(9)
        self.table.setHorizontalHeaderLabels([
            "ID",
            "№ счета",
            "Клиент",
            "Автомобиль",
            "Заказ-наряд",
            "Дата",
            "Сумма",
            "Оплачено",
            "Статус"
        ])

        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)

        self.create_invoice_button = QPushButton("Создать счет")
        self.payment_button = QPushButton("Зарегистрировать оплату")
        self.reports_button = QPushButton("Отчеты")
        self.refresh_button = QPushButton("Обновить")

        top_layout = QHBoxLayout()
        top_layout.addWidget(QLabel("Поиск:"))
        top_layout.addWidget(self.search_input)
        top_layout.addWidget(QLabel("Статус:"))
        top_layout.addWidget(self.status_filter)

        button_layout = QHBoxLayout()
        button_layout.addWidget(self.create_invoice_button)
        button_layout.addWidget(self.payment_button)
        button_layout.addWidget(self.reports_button)
        button_layout.addWidget(self.refresh_button)

        main_layout = QVBoxLayout()
        main_layout.addLayout(top_layout)
        main_layout.addWidget(QLabel("Список счетов"))
        main_layout.addWidget(self.table)
        main_layout.addLayout(button_layout)

        container = QWidget()
        container.setLayout(main_layout)
        self.setCentralWidget(container)

        self.search_input.textChanged.connect(self.load_invoices)
        self.status_filter.currentTextChanged.connect(self.load_invoices)

        self.create_invoice_button.clicked.connect(self.open_create_invoice_window)
        self.payment_button.clicked.connect(self.open_payment_window)
        self.reports_button.clicked.connect(self.open_reports_window)
        self.refresh_button.clicked.connect(self.load_invoices)

        self.apply_role_permissions()
        self.load_invoices()

    def apply_role_permissions(self):
        if self.role != "admin":
            self.create_invoice_button.setEnabled(False)

        if self.role not in ("admin", "accountant"):
            self.payment_button.setEnabled(False)

    def load_invoices(self):
        search_text = self.search_input.text().strip()
        selected_status = self.status_filter.currentText()

        invoices = get_invoices(search_text, selected_status)

        self.table.setRowCount(len(invoices))

        for row, invoice in enumerate(invoices):
            self.table.setItem(row, 0, QTableWidgetItem(str(invoice["id"])))
            self.table.setItem(row, 1, QTableWidgetItem(invoice["invoice_number"]))
            self.table.setItem(row, 2, QTableWidgetItem(invoice["client"]))
            self.table.setItem(row, 3, QTableWidgetItem(invoice["car"]))
            self.table.setItem(row, 4, QTableWidgetItem(invoice["order_number"]))
            self.table.setItem(row, 5, QTableWidgetItem(invoice["date_created"]))
            self.table.setItem(row, 6, QTableWidgetItem(str(invoice["total"])))
            self.table.setItem(row, 7, QTableWidgetItem(str(invoice["paid"])))
            self.table.setItem(row, 8, QTableWidgetItem(invoice["status"]))

    def get_selected_invoice(self):
        selected_row = self.table.currentRow()

        if selected_row == -1:
            QMessageBox.warning(self, "Ошибка", "Выберите счет в таблице")
            return None

        invoice_id = int(self.table.item(selected_row, 0).text())
        invoice = get_invoice_details(invoice_id)

        if invoice is None:
            QMessageBox.warning(self, "Ошибка", "Счет не найден")
            return None

        return invoice

    def open_create_invoice_window(self):
        window = CreateInvoiceWindow()
        window.exec()
        self.load_invoices()

    def open_payment_window(self):
        invoice = self.get_selected_invoice()

        if invoice is None:
            return

        if invoice["status"] == "Оплачен":
            QMessageBox.information(self, "Информация", "Данный счет уже полностью оплачен")
            return

        window = PaymentWindow(invoice)
        window.exec()
        self.load_invoices()

    def open_reports_window(self):
        window = ReportsWindow()
        window.exec()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    apply_light_theme(app)

    login_window = LoginWindow()

    if login_window.exec() == QDialog.DialogCode.Accepted:
        main_window = MainWindow(login_window.role, login_window.full_name)
        main_window.show()
        sys.exit(app.exec())