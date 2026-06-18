import sys
import zipfile
from datetime import datetime
from html import escape

import mysql.connector
import pandas as pd

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import *
from PyQt6.QtWidgets import QFileDialog, QHeaderView

# =========================================
# CONFIG
# =========================================
DB_CONFIG = {
    "host": "localhost",
    "user": "root",
    "password": "root",
    "database": "autoservice_tv"
}


def get_connection(show_error=True):
    try:
        return mysql.connector.connect(**DB_CONFIG)
    except Exception as e:
        if show_error:
            QMessageBox.critical(None, "Ошибка БД", f"Не удалось подключиться:\n{str(e)}")
        return None


def fetch_all(query, params=None):
    conn = get_connection()
    if not conn:
        return []
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(query, params or [])
        return cur.fetchall()
    except Exception as e:
        QMessageBox.critical(None, "Ошибка запроса", str(e))
        return []
    finally:
        conn.close()


def table_exists(table_name):
    conn = get_connection(show_error=False)
    if not conn:
        return False
    try:
        cur = conn.cursor()
        cur.execute("SHOW TABLES LIKE %s", (table_name,))
        return cur.fetchone() is not None
    except Exception:
        return False
    finally:
        conn.close()


def table_columns(table_name):
    conn = get_connection(show_error=False)
    if not conn:
        return set()
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(f"SHOW COLUMNS FROM {table_name}")
        return {r["Field"] for r in cur.fetchall()}
    except Exception:
        return set()
    finally:
        conn.close()



def column_info(table_name, column_name):
    conn = get_connection(show_error=False)
    if not conn:
        return None
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute("""
            SELECT COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT
            FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s AND COLUMN_NAME=%s
        """, (DB_CONFIG["database"], table_name, column_name))
        return cur.fetchone()
    except Exception:
        return None
    finally:
        conn.close()


def safe_default_for_column(table_name, column_name, fallback=""):
    info = column_info(table_name, column_name)
    if not info:
        return fallback
    if info.get("COLUMN_DEFAULT") is not None:
        return info.get("COLUMN_DEFAULT")
    column_type = str(info.get("COLUMN_TYPE") or "")
    if column_type.startswith("enum("):
        # Берём первое значение enum, чтобы не получить ошибку Data truncated.
        raw = column_type[5:-1]
        values = []
        current = ""
        in_quote = False
        i = 0
        while i < len(raw):
            ch = raw[i]
            if ch == "'":
                if i + 1 < len(raw) and raw[i + 1] == "'":
                    current += "'"
                    i += 2
                    continue
                in_quote = not in_quote
            elif ch == "," and not in_quote:
                values.append(current)
                current = ""
            else:
                current += ch
            i += 1
        if current or raw.endswith("''"):
            values.append(current)
        if values:
            return values[0]
    return fallback


def fk_children(parent_table):
    conn = get_connection(show_error=False)
    if not conn:
        return []
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute("""
            SELECT TABLE_NAME, COLUMN_NAME, REFERENCED_COLUMN_NAME
            FROM information_schema.KEY_COLUMN_USAGE
            WHERE TABLE_SCHEMA=%s
              AND REFERENCED_TABLE_SCHEMA=%s
              AND REFERENCED_TABLE_NAME=%s
        """, (DB_CONFIG["database"], DB_CONFIG["database"], parent_table))
        return cur.fetchall()
    except Exception:
        return []
    finally:
        conn.close()


def delete_fk_children(cur, parent_table, parent_ids):
    if not parent_ids:
        return
    if not isinstance(parent_ids, (list, tuple, set)):
        parent_ids = [parent_ids]
    children = fk_children(parent_table)
    for child in children:
        table = child["TABLE_NAME"]
        column = child["COLUMN_NAME"]
        ref_col = child["REFERENCED_COLUMN_NAME"]
        if ref_col != "id":
            continue
        placeholders = ",".join(["%s"] * len(parent_ids))
        try:
            cur.execute(f"DELETE FROM `{table}` WHERE `{column}` IN ({placeholders})", tuple(parent_ids))
        except Exception:
            pass

def write_simple_xlsx(path, headers, rows):
    """Создаёт настоящий .xlsx без openpyxl/xlsxwriter.
    Нужен как запасной вариант, если на компьютере не установлены Excel-библиотеки.
    """
    def col_name(n):
        name = ""
        while n:
            n, rem = divmod(n - 1, 26)
            name = chr(65 + rem) + name
        return name

    def cell_xml(row_idx, col_idx, value):
        ref = f"{col_name(col_idx)}{row_idx}"
        if value is None:
            value = ""
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return f'<c r="{ref}"><v>{value}</v></c>'
        return f'<c r="{ref}" t="inlineStr"><is><t>{escape(str(value))}</t></is></c>'

    sheet_rows = []
    all_rows = [headers] + rows
    for r_idx, row in enumerate(all_rows, start=1):
        cells = ''.join(cell_xml(r_idx, c_idx, value) for c_idx, value in enumerate(row, start=1))
        sheet_rows.append(f'<row r="{r_idx}">{cells}</row>')

    sheet_xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' \
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">' \
        f'<sheetData>{"".join(sheet_rows)}</sheetData></worksheet>'
    workbook_xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' \
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" ' \
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">' \
        '<sheets><sheet name="Отчёт" sheetId="1" r:id="rId1"/></sheets></workbook>'
    rels_xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' \
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' \
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>' \
        '</Relationships>'
    wb_rels_xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' \
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' \
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>' \
        '</Relationships>'
    content_types_xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' \
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">' \
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>' \
        '<Default Extension="xml" ContentType="application/xml"/>' \
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>' \
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' \
        '</Types>'

    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', content_types_xml)
        z.writestr('_rels/.rels', rels_xml)
        z.writestr('xl/workbook.xml', workbook_xml)
        z.writestr('xl/_rels/workbook.xml.rels', wb_rels_xml)
        z.writestr('xl/worksheets/sheet1.xml', sheet_xml)


# =========================================
# CLIENT DIALOG
# =========================================
class ClientDialog(QDialog):
    def __init__(self, client_id=None, parent=None):
        super().__init__(parent)
        self.client_id = client_id
        self.client_columns = table_columns("clients")

        self.setWindowTitle("Новый клиент" if not client_id else "Редактировать клиента")
        self.resize(760, 560)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.name = QLineEdit()
        self.phone = QLineEdit()
        self.email = QLineEdit()
        self.address = QLineEdit()
        self.loyalty = QCheckBox("Да")
        self.notes = QTextEdit()
        self.special = QTextEdit()

        form.addRow("ФИО *", self.name)
        form.addRow("Телефон *", self.phone)
        form.addRow("Email", self.email)
        form.addRow("Адрес", self.address)
        form.addRow("Бонусная программа", self.loyalty)
        form.addRow("Примечания", self.notes)
        if "special_notes" in self.client_columns:
            form.addRow("Особые отметки", self.special)

        layout.addLayout(form)

        btn_row = QHBoxLayout()
        btn_save = QPushButton("Сохранить")
        btn_cancel = QPushButton("Отмена")
        btn_save.clicked.connect(self.save)
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_save)
        btn_row.addWidget(btn_cancel)
        layout.addLayout(btn_row)

        if client_id:
            self.load_data()

    def load_data(self):
        rows = fetch_all("SELECT * FROM clients WHERE id = %s", (self.client_id,))
        if not rows:
            QMessageBox.warning(self, "Ошибка", "Клиент не найден")
            return
        row = rows[0]
        self.name.setText(row.get("full_name") or "")
        self.phone.setText(row.get("phone") or "")
        self.email.setText(row.get("email") or "")
        self.address.setText(row.get("address") or "")
        self.notes.setPlainText(row.get("notes") or "")
        self.special.setPlainText(row.get("special_notes") or "")
        self.loyalty.setChecked(bool(row.get("is_loyalty_member", 0)))

    def save(self):
        name = self.name.text().strip()
        phone = self.phone.text().strip()
        email = self.email.text().strip() or None
        address = self.address.text().strip() or None
        notes = self.notes.toPlainText().strip() or None
        special = self.special.toPlainText().strip() or None
        loyalty = 1 if self.loyalty.isChecked() else 0

        if not name or not phone:
            QMessageBox.warning(self, "Ошибка", "Заполните ФИО и телефон")
            return

        conn = get_connection()
        if not conn:
            return
        cur = conn.cursor()
        try:
            fields = ["full_name", "phone", "email", "address", "notes", "is_loyalty_member"]
            values = [name, phone, email, address, notes, loyalty]
            if "special_notes" in self.client_columns:
                fields.append("special_notes")
                values.append(special)

            # Старые поля segment/loyalty_points/debt больше не выводятся, но при INSERT оставляем безопасные значения,
            # если эти колонки обязательны в старой структуре БД.
            if not self.client_id:
                if "segment" in self.client_columns:
                    fields.append("segment")
                    values.append(safe_default_for_column("clients", "segment", ""))
                if "loyalty_points" in self.client_columns:
                    fields.append("loyalty_points")
                    values.append(0)
                if "total_orders" in self.client_columns:
                    fields.append("total_orders")
                    values.append(0)
                if "total_spent" in self.client_columns:
                    fields.append("total_spent")
                    values.append(0)

            if self.client_id:
                set_sql = ", ".join([f"{f}=%s" for f in fields])
                cur.execute(f"UPDATE clients SET {set_sql} WHERE id=%s", values + [self.client_id])
            else:
                placeholders = ", ".join(["%s"] * len(fields))
                cur.execute(f"INSERT INTO clients ({', '.join(fields)}) VALUES ({placeholders})", values)

            conn.commit()
            QMessageBox.information(self, "Успех", "Клиент сохранён")
            self.accept()
        except Exception as e:
            conn.rollback()
            QMessageBox.critical(self, "Ошибка сохранения", str(e))
        finally:
            conn.close()


# =========================================
# CLIENT CARD DIALOG
# =========================================
class ClientCardDialog(QDialog):
    def __init__(self, client_id, parent=None):
        super().__init__(parent)
        self.client_id = client_id
        self.setWindowTitle("Карточка клиента")
        self.resize(1300, 850)

        main_layout = QVBoxLayout(self)

        info_group = QGroupBox("Информация о клиенте")
        form = QFormLayout()
        self.lbl_name = QLabel()
        self.lbl_phone = QLabel()
        self.lbl_email = QLabel()
        self.lbl_bonus = QLabel()
        for lbl in [self.lbl_name, self.lbl_phone, self.lbl_email, self.lbl_bonus]:
            lbl.setStyleSheet("font-size: 15px; font-weight: bold;")
        form.addRow("ФИО:", self.lbl_name)
        form.addRow("Телефон:", self.lbl_phone)
        form.addRow("Email:", self.lbl_email)
        form.addRow("Бонусная программа:", self.lbl_bonus)
        info_group.setLayout(form)
        main_layout.addWidget(info_group)

        cars_group = QGroupBox("Автомобили клиента")
        cars_layout = QVBoxLayout(cars_group)
        self.cars_table = QTableWidget()
        self.cars_table.setColumnCount(5)
        self.cars_table.setHorizontalHeaderLabels(["Марка", "Модель", "Гос. номер", "Год", "Пробег"])
        self.cars_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        cars_layout.addWidget(self.cars_table)
        main_layout.addWidget(cars_group)

        hist_group = QGroupBox("История ремонтов")
        hist_layout = QVBoxLayout(hist_group)
        self.hist_table = QTableWidget()
        self.hist_table.setColumnCount(8)
        self.hist_table.setHorizontalHeaderLabels(["Дата", "Заказ", "Авто", "Работы", "Запчасти", "Сумма", "Статус", "Мастер"])
        self.hist_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        hist_layout.addWidget(self.hist_table)
        main_layout.addWidget(hist_group)

        notes_group = QGroupBox("Примечания")
        notes_form = QFormLayout(notes_group)
        self.notes_edit = QTextEdit()
        self.special_edit = QTextEdit()
        self.special_edit.setStyleSheet("background-color: #fefce8;")
        notes_form.addRow("Общие примечания:", self.notes_edit)
        notes_form.addRow("Особые отметки:", self.special_edit)
        main_layout.addWidget(notes_group)

        btn_layout = QHBoxLayout()
        btn_edit = QPushButton("Редактировать клиента")
        btn_save = QPushButton("Сохранить примечания")
        btn_delete = QPushButton("Удалить клиента")
        btn_delete.setStyleSheet("background-color: #b91c1c; color: white;")
        btn_edit.clicked.connect(self.edit_client)
        btn_save.clicked.connect(self.save_notes)
        btn_delete.clicked.connect(self.delete_client)
        btn_layout.addWidget(btn_edit)
        btn_layout.addWidget(btn_save)
        btn_layout.addWidget(btn_delete)
        main_layout.addLayout(btn_layout)

        self.load_data()

    def load_data(self):
        rows = fetch_all("SELECT * FROM clients WHERE id=%s", (self.client_id,))
        if not rows:
            return
        client = rows[0]
        self.lbl_name.setText(client.get("full_name") or "")
        self.lbl_phone.setText(client.get("phone") or "")
        self.lbl_email.setText(client.get("email") or "—")
        self.lbl_bonus.setText("Да" if client.get("is_loyalty_member") else "Нет")
        self.notes_edit.setPlainText(client.get("notes") or "")
        self.special_edit.setPlainText(client.get("special_notes") or "")

        cars = fetch_all("SELECT brand, model, plate_number, year, mileage FROM cars WHERE client_id=%s ORDER BY brand, model", (self.client_id,))
        self.cars_table.setRowCount(len(cars))
        for i, car in enumerate(cars):
            vals = [car.get("brand"), car.get("model"), car.get("plate_number"), car.get("year"), car.get("mileage")]
            for j, val in enumerate(vals):
                self.cars_table.setItem(i, j, QTableWidgetItem(str(val if val is not None else "—")))

        history = fetch_all("""
            SELECT
                o.id AS order_id,
                DATE_FORMAT(o.order_date, '%Y-%m-%d %H:%i') AS order_date,
                o.order_number,
                CONCAT(ca.brand, ' ', ca.model, ' ', ca.plate_number) AS car,
                GROUP_CONCAT(DISTINCT s.name SEPARATOR ', ') AS services,
                GROUP_CONCAT(DISTINCT p.name SEPARATOR ', ') AS parts,
                o.total_amount,
                o.status,
                COALESCE(e.full_name, '—') AS master
            FROM orders o
            JOIN cars ca ON ca.id = o.car_id
            LEFT JOIN employees e ON e.id = o.master_id
            LEFT JOIN order_services os ON os.order_id = o.id
            LEFT JOIN services s ON s.id = os.service_id
            LEFT JOIN order_parts op ON op.order_id = o.id
            LEFT JOIN parts p ON p.id = op.part_id
            WHERE o.client_id=%s
            GROUP BY o.id
            ORDER BY o.order_date DESC
        """, (self.client_id,))
        self.hist_table.setRowCount(len(history))
        for i, r in enumerate(history):
            vals = [r.get("order_date"), r.get("order_number"), r.get("car"), r.get("services") or "—",
                    r.get("parts") or "—", f"{float(r.get('total_amount') or 0):.2f} ₽", r.get("status"), r.get("master")]
            for j, val in enumerate(vals):
                self.hist_table.setItem(i, j, QTableWidgetItem(str(val)))

    def edit_client(self):
        dlg = ClientDialog(self.client_id, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.load_data()

    def save_notes(self):
        cols = table_columns("clients")
        conn = get_connection()
        if not conn:
            return
        cur = conn.cursor()
        try:
            if "special_notes" in cols:
                cur.execute("UPDATE clients SET notes=%s, special_notes=%s WHERE id=%s",
                            (self.notes_edit.toPlainText(), self.special_edit.toPlainText(), self.client_id))
            else:
                cur.execute("UPDATE clients SET notes=%s WHERE id=%s", (self.notes_edit.toPlainText(), self.client_id))
            conn.commit()
            QMessageBox.information(self, "Успех", "Примечания сохранены")
            self.accept()
        except Exception as e:
            conn.rollback()
            QMessageBox.critical(self, "Ошибка", str(e))
        finally:
            conn.close()

    def delete_client(self):
        if QMessageBox.question(self, "Удаление", "Удалить клиента полностью?\n\nБудут удалены его записи, автомобили и связанные заказ-наряды.") != QMessageBox.StandardButton.Yes:
            return
        parent = self.parent()
        if parent and hasattr(parent, "delete_client_from_db"):
            if parent.delete_client_from_db(self.client_id):
                self.accept()
        else:
            QMessageBox.warning(self, "Ошибка", "Удаление доступно из основного окна")


# =========================================
# CAR DIALOG
# =========================================
class CarDialog(QDialog):
    def __init__(self, car_id=None, parent=None):
        super().__init__(parent)
        self.car_id = car_id
        self.setWindowTitle("Новый автомобиль" if not car_id else "Редактировать автомобиль")
        self.resize(720, 420)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.client_combo = QComboBox()
        self.brand = QLineEdit()
        self.model = QLineEdit()
        self.plate = QLineEdit()
        self.year = QSpinBox()
        self.year.setRange(1950, datetime.now().year + 1)
        self.year.setValue(datetime.now().year)
        self.mileage = QSpinBox()
        self.mileage.setRange(0, 2_000_000)
        self.mileage.setSuffix(" км")

        form.addRow("Клиент *", self.client_combo)
        form.addRow("Марка *", self.brand)
        form.addRow("Модель *", self.model)
        form.addRow("Гос. номер *", self.plate)
        form.addRow("Год", self.year)
        form.addRow("Пробег", self.mileage)
        layout.addLayout(form)

        btn_row = QHBoxLayout()
        btn_save = QPushButton("Сохранить")
        btn_cancel = QPushButton("Отмена")
        btn_save.clicked.connect(self.save)
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_save)
        btn_row.addWidget(btn_cancel)
        layout.addLayout(btn_row)

        self.load_clients()
        if car_id:
            self.load_data()

    def load_clients(self):
        self.client_combo.clear()
        rows = fetch_all("SELECT id, full_name FROM clients ORDER BY full_name")
        for r in rows:
            self.client_combo.addItem(r["full_name"], r["id"])

    def load_data(self):
        rows = fetch_all("SELECT * FROM cars WHERE id=%s", (self.car_id,))
        if not rows:
            QMessageBox.warning(self, "Ошибка", "Автомобиль не найден")
            return
        r = rows[0]
        index = self.client_combo.findData(r.get("client_id"))
        if index >= 0:
            self.client_combo.setCurrentIndex(index)
        self.brand.setText(r.get("brand") or "")
        self.model.setText(r.get("model") or "")
        self.plate.setText(r.get("plate_number") or "")
        self.year.setValue(int(r.get("year") or datetime.now().year))
        self.mileage.setValue(int(r.get("mileage") or 0))

    def save(self):
        if not self.client_combo.currentData() or not self.brand.text().strip() or not self.model.text().strip() or not self.plate.text().strip():
            QMessageBox.warning(self, "Ошибка", "Заполните клиента, марку, модель и гос. номер")
            return

        conn = get_connection()
        if not conn:
            return
        cur = conn.cursor()
        try:
            vals = (self.client_combo.currentData(), self.brand.text().strip(), self.model.text().strip(),
                    self.plate.text().strip().upper(), self.year.value(), self.mileage.value())
            if self.car_id:
                cur.execute("""
                    UPDATE cars SET client_id=%s, brand=%s, model=%s, plate_number=%s, year=%s, mileage=%s
                    WHERE id=%s
                """, vals + (self.car_id,))
            else:
                cur.execute("""
                    INSERT INTO cars (client_id, brand, model, plate_number, year, mileage)
                    VALUES (%s, %s, %s, %s, %s, %s)
                """, vals)
            conn.commit()
            QMessageBox.information(self, "Успех", "Автомобиль сохранён")
            self.accept()
        except Exception as e:
            conn.rollback()
            QMessageBox.critical(self, "Ошибка сохранения", str(e))
        finally:
            conn.close()


# =========================================
# ORDER DIALOG
# =========================================
class OrderDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.services_data = []
        self.parts_data = []
        self.has_discount = False

        self.setWindowTitle("Новый заказ-наряд")
        self.resize(1300, 850)
        main_layout = QVBoxLayout(self)

        form_group = QGroupBox("Основные данные")
        form = QFormLayout(form_group)
        self.client_combo = QComboBox()
        self.car_combo = QComboBox()
        self.master_combo = QComboBox()
        self.status_combo = QComboBox()
        self.status_combo.addItems(["Новый", "В работе", "Готов", "Выдан", "Отменен"])
        self.description = QTextEdit()
        self.description.setMaximumHeight(70)
        form.addRow("Клиент *", self.client_combo)
        form.addRow("Автомобиль *", self.car_combo)
        form.addRow("Мастер", self.master_combo)
        form.addRow("Статус", self.status_combo)
        form.addRow("Описание", self.description)
        main_layout.addWidget(form_group)

        service_group = QGroupBox("Услуги")
        s_layout = QHBoxLayout(service_group)
        self.service_combo = QComboBox()
        btn_add_s = QPushButton("Добавить услугу")
        btn_add_s.clicked.connect(self.add_service)
        s_layout.addWidget(self.service_combo)
        s_layout.addWidget(btn_add_s)
        main_layout.addWidget(service_group)
        self.service_list = QListWidget()
        main_layout.addWidget(self.service_list)

        parts_group = QGroupBox("Запчасти")
        p_layout = QHBoxLayout(parts_group)
        self.part_combo = QComboBox()
        btn_add_p = QPushButton("Добавить запчасть")
        btn_add_p.clicked.connect(self.add_part)
        p_layout.addWidget(self.part_combo)
        p_layout.addWidget(btn_add_p)
        main_layout.addWidget(parts_group)
        self.parts_list = QListWidget()
        main_layout.addWidget(self.parts_list)

        totals_group = QGroupBox("Итоговая сумма")
        totals_layout = QVBoxLayout(totals_group)
        self.subtotal_lbl = QLabel("Сумма: 0.00 ₽")
        self.discount_lbl = QLabel("Скидка 3%: 0.00 ₽")
        self.total_lbl = QLabel("Итого: 0.00 ₽")
        for lbl in (self.subtotal_lbl, self.discount_lbl, self.total_lbl):
            lbl.setStyleSheet("font-size: 17px; font-weight: bold;")
            totals_layout.addWidget(lbl)
        main_layout.addWidget(totals_group)

        btn_layout = QHBoxLayout()
        btn_save = QPushButton("Создать заказ-наряд")
        btn_cancel = QPushButton("Отмена")
        btn_save.clicked.connect(self.save_order)
        btn_cancel.clicked.connect(self.reject)
        btn_layout.addWidget(btn_save)
        btn_layout.addWidget(btn_cancel)
        main_layout.addLayout(btn_layout)

        self.client_combo.currentIndexChanged.connect(self.on_client_change)
        self.load_combos()

    def load_combos(self):
        self.client_combo.clear()
        self.master_combo.clear()
        self.service_combo.clear()
        self.part_combo.clear()

        for r in fetch_all("SELECT id, full_name FROM clients ORDER BY full_name"):
            self.client_combo.addItem(r["full_name"], r["id"])

        for r in fetch_all("""
            SELECT e.id, e.full_name FROM employees e
            JOIN users u ON u.employee_id=e.id
            JOIN roles r ON r.id=u.role_id
            WHERE r.name='master'
            ORDER BY e.full_name
        """):
            self.master_combo.addItem(r["full_name"], r["id"])

        self.master_combo.insertItem(0, "—", None)
        self.master_combo.setCurrentIndex(0)

        for r in fetch_all("SELECT id, name, price FROM services ORDER BY name"):
            self.service_combo.addItem(f"{r['name']} — {float(r['price']):.2f} ₽",
                                       {"id": r["id"], "name": r["name"], "price": float(r["price"] or 0)})

        for r in fetch_all("SELECT id, name, sale_price FROM parts ORDER BY name"):
            self.part_combo.addItem(f"{r['name']} — {float(r['sale_price']):.2f} ₽",
                                    {"id": r["id"], "name": r["name"], "price": float(r["sale_price"] or 0)})
        self.on_client_change()

    def on_client_change(self):
        client_id = self.client_combo.currentData()
        self.car_combo.clear()
        if not client_id:
            return
        for r in fetch_all("SELECT id, CONCAT(brand,' ',model,' — ',plate_number) AS txt FROM cars WHERE client_id=%s", (client_id,)):
            self.car_combo.addItem(r["txt"], r["id"])
        rows = fetch_all("SELECT is_loyalty_member FROM clients WHERE id=%s", (client_id,))
        self.has_discount = bool(rows and rows[0].get("is_loyalty_member"))
        self.update_totals()

    def add_service(self):
        data = self.service_combo.currentData()
        if data:
            self.services_data.append(data)
            self.service_list.addItem(f"✅ {data['name']} — {data['price']:.2f} ₽")
            self.update_totals()

    def add_part(self):
        data = self.part_combo.currentData()
        if data:
            self.parts_data.append(data)
            self.parts_list.addItem(f"🔧 {data['name']} — {data['price']:.2f} ₽")
            self.update_totals()

    def update_totals(self):
        subtotal = sum(s["price"] for s in self.services_data) + sum(p["price"] for p in self.parts_data)
        discount = subtotal * 0.03 if self.has_discount else 0
        total = subtotal - discount
        self.subtotal_lbl.setText(f"Сумма без скидки: {subtotal:.2f} ₽")
        self.discount_lbl.setText(f"Скидка 3%: -{discount:.2f} ₽")
        self.total_lbl.setText(f"Итого к оплате: {total:.2f} ₽")

    def save_order(self):
        if not self.client_combo.currentData() or not self.car_combo.currentData():
            QMessageBox.warning(self, "Ошибка", "Выберите клиента и автомобиль")
            return
        if not self.services_data and not self.parts_data:
            QMessageBox.warning(self, "Ошибка", "Добавьте хотя бы одну услугу или запчасть")
            return

        conn = get_connection()
        if not conn:
            return
        cur = conn.cursor()
        try:
            subtotal = sum(s["price"] for s in self.services_data) + sum(p["price"] for p in self.parts_data)
            discount = subtotal * 0.03 if self.has_discount else 0
            total = subtotal - discount
            order_number = f"ЗН-{datetime.now().strftime('%Y%m%d%H%M%S')}"

            cur.execute("""
                INSERT INTO orders (client_id, car_id, master_id, order_number, status, description, total_amount)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, (self.client_combo.currentData(), self.car_combo.currentData(), self.master_combo.currentData(),
                  order_number, self.status_combo.currentText(), self.description.toPlainText(), total))
            order_id = cur.lastrowid

            for s in self.services_data:
                cur.execute("INSERT INTO order_services (order_id, service_id, quantity, price) VALUES (%s,%s,1,%s)",
                            (order_id, s["id"], s["price"]))
            for p in self.parts_data:
                cur.execute("INSERT INTO order_parts (order_id, part_id, quantity, price) VALUES (%s,%s,1,%s)",
                            (order_id, p["id"], p["price"]))

            conn.commit()
            QMessageBox.information(self, "Успех", f"Заказ {order_number} создан")
            self.accept()
        except Exception as e:
            conn.rollback()
            QMessageBox.critical(self, "Ошибка", str(e))
        finally:
            conn.close()


# =========================================
# ORDER DETAILS DIALOG
# =========================================
class OrderDetailsDialog(QDialog):
    def __init__(self, order_id, parent=None):
        super().__init__(parent)
        self.order_id = order_id
        self.setWindowTitle("Подробности заказ-наряда")
        self.resize(1050, 720)
        layout = QVBoxLayout(self)

        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setStyleSheet("font-size: 15px; font-weight: bold;")
        layout.addWidget(self.info)

        tabs = QTabWidget()
        services_tab = QWidget()
        parts_tab = QWidget()
        s_layout = QVBoxLayout(services_tab)
        p_layout = QVBoxLayout(parts_tab)
        self.services_table = QTableWidget()
        self.services_table.setColumnCount(4)
        self.services_table.setHorizontalHeaderLabels(["Услуга", "Кол-во", "Цена", "Сумма"])
        self.services_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.parts_table = QTableWidget()
        self.parts_table.setColumnCount(4)
        self.parts_table.setHorizontalHeaderLabels(["Запчасть", "Кол-во", "Цена", "Сумма"])
        self.parts_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        s_layout.addWidget(self.services_table)
        p_layout.addWidget(self.parts_table)
        tabs.addTab(services_tab, "Работы")
        tabs.addTab(parts_tab, "Запчасти")
        layout.addWidget(tabs)

        btn_close = QPushButton("Закрыть")
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close)
        self.load_data()

    def load_data(self):
        rows = fetch_all("""
            SELECT o.order_number, DATE_FORMAT(o.order_date, '%Y-%m-%d %H:%i') AS order_date,
                   cl.full_name AS client, cl.phone,
                   CONCAT(ca.brand, ' ', ca.model, ' ', ca.plate_number) AS car,
                   COALESCE(e.full_name, '—') AS master,
                   o.status, o.total_amount, COALESCE(o.description, '') AS description
            FROM orders o
            JOIN clients cl ON cl.id=o.client_id
            JOIN cars ca ON ca.id=o.car_id
            LEFT JOIN employees e ON e.id=o.master_id
            WHERE o.id=%s
        """, (self.order_id,))
        if not rows:
            QMessageBox.warning(self, "Ошибка", "Заказ-наряд не найден")
            return
        r = rows[0]
        self.info.setText(
            f"Заказ: {r.get('order_number')} | Дата: {r.get('order_date')} | Статус: {r.get('status')}\n"
            f"Клиент: {r.get('client')} | Телефон: {r.get('phone')}\n"
            f"Авто: {r.get('car')} | Мастер: {r.get('master')}\n"
            f"Итого: {float(r.get('total_amount') or 0):.2f} ₽\n"
            f"Описание: {r.get('description') or '—'}"
        )

        services = fetch_all("""
            SELECT s.name, os.quantity, os.price, os.quantity * os.price AS total
            FROM order_services os
            JOIN services s ON s.id=os.service_id
            WHERE os.order_id=%s
            ORDER BY s.name
        """, (self.order_id,))
        self.services_table.setRowCount(len(services))
        for i, row in enumerate(services):
            vals = [row.get('name'), row.get('quantity'), f"{float(row.get('price') or 0):.2f} ₽", f"{float(row.get('total') or 0):.2f} ₽"]
            for j, val in enumerate(vals):
                self.services_table.setItem(i, j, QTableWidgetItem(str(val)))

        parts = fetch_all("""
            SELECT p.name, op.quantity, op.price, op.quantity * op.price AS total
            FROM order_parts op
            JOIN parts p ON p.id=op.part_id
            WHERE op.order_id=%s
            ORDER BY p.name
        """, (self.order_id,))
        self.parts_table.setRowCount(len(parts))
        for i, row in enumerate(parts):
            vals = [row.get('name'), row.get('quantity'), f"{float(row.get('price') or 0):.2f} ₽", f"{float(row.get('total') or 0):.2f} ₽"]
            for j, val in enumerate(vals):
                self.parts_table.setItem(i, j, QTableWidgetItem(str(val)))


# =========================================
# MAIN APPLICATION WINDOW
# =========================================
class AutoServiceApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Автосервис ТВ — Клиенты, авто и отчёты")
        self.showMaximized()
        self.init_ui()
        self.apply_style()
        self.refresh_all()

        self.top_refresh_timer = QTimer(self)
        self.top_refresh_timer.timeout.connect(self.load_top_clients)
        self.top_refresh_timer.start(5000)

    def init_ui(self):
        """Главное окно без авторизации и без вложенной вкладки 'Главное меню'."""
        self.main_tabs = QTabWidget()
        self.main_tabs.currentChanged.connect(self.on_main_tab_changed)
        self.main_tabs.addTab(self.create_clients_tab(), "👥 Клиенты")
        self.main_tabs.addTab(self.create_cars_tab(), "🚗 Авто")
        self.main_tabs.addTab(self.create_reports_tab(), "📊 Отчёты")
        self.setCentralWidget(self.main_tabs)

    def on_main_tab_changed(self):
        self.refresh_all()

    def refresh_all(self):
        for method in [self.load_clients, self.load_cars, self.load_report_filters, self.load_top_clients]:
            try:
                method()
            except Exception:
                pass

    # ==================== КЛИЕНТЫ ====================
    def create_clients_tab(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        top = QHBoxLayout()
        self.client_search = QLineEdit()
        self.client_search.setPlaceholderText("Поиск клиента по ФИО или телефону...")
        self.client_search.textChanged.connect(self.load_clients)
        btn_new = QPushButton("Добавить клиента")
        btn_edit = QPushButton("Редактировать клиента")
        btn_card = QPushButton("Открыть карточку")
        btn_delete = QPushButton("Удалить клиента")
        btn_delete.setStyleSheet("background-color: #b91c1c; color: white;")
        btn_new.clicked.connect(self.add_client)
        btn_edit.clicked.connect(self.edit_selected_client)
        btn_card.clicked.connect(self.open_client_card)
        btn_delete.clicked.connect(self.delete_selected_client)
        top.addWidget(self.client_search)
        top.addWidget(btn_new)
        top.addWidget(btn_edit)
        top.addWidget(btn_card)
        top.addWidget(btn_delete)
        layout.addLayout(top)

        self.client_table = QTableWidget()
        self.client_table.setColumnCount(6)
        self.client_table.setHorizontalHeaderLabels(["ID", "ФИО", "Телефон", "Email", "Бонусная программа", "Заказов"])
        self.client_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.client_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.client_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.client_table.itemDoubleClicked.connect(self.open_client_card)
        layout.addWidget(self.client_table)
        return w

    def selected_client_id(self):
        row = self.client_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "Ошибка", "Выберите клиента")
            return None
        return int(self.client_table.item(row, 0).text())

    def load_clients(self):
        text = self.client_search.text().strip() if hasattr(self, "client_search") else ""
        rows = fetch_all("""
            SELECT c.id, c.full_name, c.phone, c.email, c.is_loyalty_member, COUNT(o.id) AS total_orders
            FROM clients c
            LEFT JOIN orders o ON o.client_id=c.id
            WHERE c.full_name LIKE %s OR c.phone LIKE %s OR COALESCE(c.email, '') LIKE %s
            GROUP BY c.id
            ORDER BY c.full_name
        """, (f"%{text}%", f"%{text}%", f"%{text}%"))
        self.client_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            vals = [r["id"], r["full_name"], r["phone"], r.get("email") or "—",
                    "Да" if r.get("is_loyalty_member") else "Нет", r.get("total_orders", 0)]
            for j, val in enumerate(vals):
                self.client_table.setItem(i, j, QTableWidgetItem(str(val)))

    def add_client(self):
        dlg = ClientDialog(parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh_all()

    def edit_selected_client(self):
        client_id = self.selected_client_id()
        if client_id is None:
            return
        dlg = ClientDialog(client_id, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh_all()

    def open_client_card(self):
        client_id = self.selected_client_id()
        if client_id is None:
            return
        dlg = ClientCardDialog(client_id, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh_all()

    def delete_selected_client(self):
        client_id = self.selected_client_id()
        if client_id is None:
            return
        msg = "Удалить выбранного клиента?\n\nБудут удалены его записи, автомобили и связанные заказ-наряды."
        if QMessageBox.question(self, "Удаление", msg) != QMessageBox.StandardButton.Yes:
            return
        if self.delete_client_from_db(client_id):
            self.refresh_all()

    def delete_client_from_db(self, client_id):
        conn = get_connection()
        if not conn:
            return False
        cur = conn.cursor()
        try:
            # Сначала удаляем все записи, которые ссылаются на клиента напрямую
            # через внешние ключи, например appointments.client_id.
            delete_fk_children(cur, "clients", [client_id])

            if table_exists("orders"):
                cur.execute("SELECT id FROM orders WHERE client_id=%s", (client_id,))
                order_ids = [row[0] for row in cur.fetchall()]
                for order_id in order_ids:
                    self.delete_order_children(cur, order_id)
                    delete_fk_children(cur, "orders", [order_id])
                cur.execute("DELETE FROM orders WHERE client_id=%s", (client_id,))

            if table_exists("cars"):
                cur.execute("SELECT id FROM cars WHERE client_id=%s", (client_id,))
                car_ids = [row[0] for row in cur.fetchall()]
                if car_ids:
                    delete_fk_children(cur, "cars", car_ids)
                cur.execute("DELETE FROM cars WHERE client_id=%s", (client_id,))

            cur.execute("DELETE FROM clients WHERE id=%s", (client_id,))
            conn.commit()
            QMessageBox.information(self, "Удаление", "Клиент удалён")
            return True
        except Exception as e:
            conn.rollback()
            QMessageBox.critical(self, "Ошибка удаления", str(e))
            return False
        finally:
            conn.close()

    def delete_order_children(self, cur, order_id):
        for table in ["order_services", "order_parts", "invoices", "payments"]:
            if table_exists(table):
                try:
                    cur.execute(f"DELETE FROM `{table}` WHERE order_id=%s", (order_id,))
                except Exception:
                    pass
        delete_fk_children(cur, "orders", [order_id])

    # ==================== АВТО ====================
    def create_cars_tab(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        top = QHBoxLayout()
        self.car_search = QLineEdit()
        self.car_search.setPlaceholderText("Поиск по клиенту, марке, модели или гос. номеру...")
        self.car_search.textChanged.connect(self.load_cars)
        btn_add = QPushButton("Добавить авто")
        btn_edit = QPushButton("Редактировать авто")
        btn_delete = QPushButton("Удалить авто")
        btn_delete.setStyleSheet("background-color: #b91c1c; color: white;")
        btn_add.clicked.connect(self.add_car)
        btn_edit.clicked.connect(self.edit_selected_car)
        btn_delete.clicked.connect(self.delete_selected_car)
        top.addWidget(self.car_search)
        top.addWidget(btn_add)
        top.addWidget(btn_edit)
        top.addWidget(btn_delete)
        layout.addLayout(top)

        self.car_table = QTableWidget()
        self.car_table.setColumnCount(7)
        self.car_table.setHorizontalHeaderLabels(["ID", "Клиент", "Марка", "Модель", "Гос. номер", "Год", "Пробег"])
        self.car_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.car_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.car_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.car_table.itemDoubleClicked.connect(self.edit_selected_car)
        layout.addWidget(self.car_table)
        return w

    def selected_car_id(self):
        row = self.car_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "Ошибка", "Выберите автомобиль")
            return None
        return int(self.car_table.item(row, 0).text())

    def load_cars(self):
        text = self.car_search.text().strip() if hasattr(self, "car_search") else ""
        rows = fetch_all("""
            SELECT ca.id, cl.full_name, ca.brand, ca.model, ca.plate_number, ca.year, ca.mileage
            FROM cars ca
            JOIN clients cl ON cl.id=ca.client_id
            WHERE cl.full_name LIKE %s OR ca.brand LIKE %s OR ca.model LIKE %s OR ca.plate_number LIKE %s
            ORDER BY cl.full_name, ca.brand, ca.model
        """, (f"%{text}%", f"%{text}%", f"%{text}%", f"%{text}%"))
        self.car_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            vals = [r["id"], r["full_name"], r["brand"], r["model"], r["plate_number"], r["year"], r.get("mileage") or 0]
            for j, val in enumerate(vals):
                self.car_table.setItem(i, j, QTableWidgetItem(str(val)))

    def add_car(self):
        dlg = CarDialog(parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh_all()

    def edit_selected_car(self):
        car_id = self.selected_car_id()
        if car_id is None:
            return
        dlg = CarDialog(car_id, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh_all()

    def delete_selected_car(self):
        car_id = self.selected_car_id()
        if car_id is None:
            return
        msg = "Удалить выбранный автомобиль?\n\nБудут удалены связанные записи и заказ-наряды по этому авто."
        if QMessageBox.question(self, "Удаление", msg) != QMessageBox.StandardButton.Yes:
            return
        conn = get_connection()
        if not conn:
            return
        cur = conn.cursor()
        try:
            delete_fk_children(cur, "cars", [car_id])
            if table_exists("orders"):
                cur.execute("SELECT id FROM orders WHERE car_id=%s", (car_id,))
                order_ids = [row[0] for row in cur.fetchall()]
                for order_id in order_ids:
                    self.delete_order_children(cur, order_id)
                    delete_fk_children(cur, "orders", [order_id])
                cur.execute("DELETE FROM orders WHERE car_id=%s", (car_id,))
            cur.execute("DELETE FROM cars WHERE id=%s", (car_id,))
            conn.commit()
            self.refresh_all()
            QMessageBox.information(self, "Удаление", "Автомобиль удалён")
        except Exception as e:
            conn.rollback()
            QMessageBox.critical(self, "Ошибка удаления", str(e))
        finally:
            conn.close()

    # Вкладка истории ремонтов удалена из главного меню по требованию.

    # ==================== ОТЧЁТЫ ====================
    def create_reports_tab(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        tabs = QTabWidget()
        tabs.addTab(self.full_repair_report(), "📄 Общий отчёт")
        tabs.addTab(self.top_clients_report(), "🏆 ТОП клиентов")
        layout.addWidget(tabs)
        return w

    def full_repair_report(self):
        w = QWidget()
        layout = QVBoxLayout(w)

        filters = QHBoxLayout()
        self.report_client_combo = QComboBox()
        self.report_car_combo = QComboBox()
        self.report_client_combo.currentIndexChanged.connect(self.on_report_client_changed)
        btn_load = QPushButton("Сформировать отчёт")
        btn_details = QPushButton("Подробности выбранного заказа")
        btn_export = QPushButton("Экспорт в Excel")
        btn_load.clicked.connect(self.load_full_report)
        btn_details.clicked.connect(self.open_selected_report_order)
        btn_export.clicked.connect(self.export_full_report_excel)
        filters.addWidget(QLabel("Клиент:"))
        filters.addWidget(self.report_client_combo)
        filters.addWidget(QLabel("Авто:"))
        filters.addWidget(self.report_car_combo)
        filters.addWidget(btn_load)
        filters.addWidget(btn_details)
        filters.addWidget(btn_export)
        layout.addLayout(filters)

        self.report_table = QTableWidget()
        self.report_table.setColumnCount(10)
        self.report_table.setHorizontalHeaderLabels(["ID", "Дата", "№ заказа", "Клиент", "Авто", "Работы", "Запчасти", "Сумма", "Статус", "Описание"])
        self.report_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.report_table.setColumnHidden(0, True)
        self.report_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.report_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.report_table.itemDoubleClicked.connect(self.open_selected_report_order)
        layout.addWidget(self.report_table)
        self.load_report_filters()
        return w

    def load_report_filters(self):
        if not hasattr(self, "report_client_combo"):
            return
        current_client = self.report_client_combo.currentData()
        self.report_client_combo.blockSignals(True)
        self.report_client_combo.clear()
        self.report_client_combo.addItem("Все клиенты", None)
        for r in fetch_all("SELECT id, full_name FROM clients ORDER BY full_name"):
            self.report_client_combo.addItem(r["full_name"], r["id"])
        if current_client is not None:
            idx = self.report_client_combo.findData(current_client)
            if idx >= 0:
                self.report_client_combo.setCurrentIndex(idx)
        self.report_client_combo.blockSignals(False)
        self.on_report_client_changed()

    def on_report_client_changed(self):
        if not hasattr(self, "report_car_combo"):
            return
        client_id = self.report_client_combo.currentData()
        current_car = self.report_car_combo.currentData()
        self.report_car_combo.clear()
        self.report_car_combo.addItem("Все автомобили", None)
        if client_id:
            rows = fetch_all("SELECT id, CONCAT(brand,' ',model,' — ',plate_number) AS car FROM cars WHERE client_id=%s ORDER BY brand, model", (client_id,))
        else:
            rows = fetch_all("""
                SELECT ca.id, CONCAT(ca.brand,' ',ca.model,' — ',ca.plate_number,' / ',cl.full_name) AS car
                FROM cars ca JOIN clients cl ON cl.id=ca.client_id
                ORDER BY cl.full_name, ca.brand, ca.model
            """)
        for r in rows:
            self.report_car_combo.addItem(r["car"], r["id"])
        if current_car is not None:
            idx = self.report_car_combo.findData(current_car)
            if idx >= 0:
                self.report_car_combo.setCurrentIndex(idx)

    def report_rows(self):
        client_id = self.report_client_combo.currentData()
        car_id = self.report_car_combo.currentData()
        query = """
            SELECT
                o.id AS order_id,
                DATE_FORMAT(o.order_date, '%Y-%m-%d %H:%i') AS order_date,
                o.order_number,
                cl.full_name AS client,
                CONCAT(ca.brand, ' ', ca.model, ' ', ca.plate_number) AS car,
                GROUP_CONCAT(DISTINCT s.name SEPARATOR ', ') AS services,
                GROUP_CONCAT(DISTINCT p.name SEPARATOR ', ') AS parts,
                o.total_amount,
                o.status,
                COALESCE(o.description, '') AS description
            FROM orders o
            JOIN clients cl ON cl.id=o.client_id
            JOIN cars ca ON ca.id=o.car_id
            LEFT JOIN order_services os ON os.order_id=o.id
            LEFT JOIN services s ON s.id=os.service_id
            LEFT JOIN order_parts op ON op.order_id=o.id
            LEFT JOIN parts p ON p.id=op.part_id
            WHERE 1=1
        """
        params = []
        if client_id:
            query += " AND o.client_id=%s"
            params.append(client_id)
        if car_id:
            query += " AND o.car_id=%s"
            params.append(car_id)
        query += " GROUP BY o.id ORDER BY o.order_date DESC"
        return fetch_all(query, params)

    def load_full_report(self):
        rows = self.report_rows()
        self.report_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            vals = [r.get("order_id"), r.get("order_date"), r.get("order_number"), r.get("client"), r.get("car"),
                    r.get("services") or "—", r.get("parts") or "—", f"{float(r.get('total_amount') or 0):.2f} ₽",
                    r.get("status"), r.get("description")]
            for j, val in enumerate(vals):
                self.report_table.setItem(i, j, QTableWidgetItem(str(val)))

    def open_selected_report_order(self):
        row = self.report_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "Ошибка", "Выберите заказ-наряд в таблице отчёта")
            return
        item = self.report_table.item(row, 0)
        if not item:
            QMessageBox.warning(self, "Ошибка", "Не удалось определить заказ-наряд")
            return
        dlg = OrderDetailsDialog(int(item.text()), self)
        dlg.exec()

    def export_full_report_excel(self):
        rows = self.report_rows()
        if not rows:
            QMessageBox.warning(self, "Экспорт", "Нет данных для экспорта")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить отчёт", "otchet_po_remontam.xlsx", "Excel (*.xlsx)")
        if not path:
            return
        if not path.lower().endswith(".xlsx"):
            path += ".xlsx"
        headers = ["Дата", "№ заказа", "Клиент", "Авто", "Работы", "Запчасти", "Сумма", "Статус", "Описание"]
        data_rows = []
        for r in rows:
            data_rows.append([
                r.get("order_date"),
                r.get("order_number"),
                r.get("client"),
                r.get("car"),
                r.get("services") or "—",
                r.get("parts") or "—",
                float(r.get("total_amount") or 0),
                r.get("status"),
                r.get("description")
            ])
        try:
            try:
                pd.DataFrame(data_rows, columns=headers).to_excel(path, index=False, engine="xlsxwriter")
            except Exception:
                write_simple_xlsx(path, headers, data_rows)
            QMessageBox.information(self, "Экспорт", f"Отчёт сохранён:\n{path}")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка экспорта", str(e))

    def top_clients_report(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        info = QLabel("Таблица обновляется автоматически каждые 5 секунд и после изменений в клиентах, авто или заказах.")
        layout.addWidget(info)
        self.top_table = QTableWidget()
        self.top_table.setColumnCount(4)
        self.top_table.setHorizontalHeaderLabels(["Клиент", "Сумма заказов", "Кол-во заказов", "Средний чек"])
        self.top_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.top_table)
        return w

    def load_top_clients(self):
        if not hasattr(self, "top_table"):
            return
        rows = fetch_all("""
            SELECT c.full_name, COALESCE(SUM(o.total_amount), 0) AS total, COUNT(o.id) AS cnt,
                   COALESCE(AVG(o.total_amount), 0) AS avg_sum
            FROM clients c
            JOIN orders o ON o.client_id=c.id
            GROUP BY c.id
            ORDER BY total DESC
            LIMIT 20
        """)
        self.top_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            vals = [r["full_name"], f"{float(r['total']):.2f} ₽", str(r["cnt"]), f"{float(r['avg_sum']):.2f} ₽"]
            for j, val in enumerate(vals):
                self.top_table.setItem(i, j, QTableWidgetItem(str(val)))

    def apply_style(self):
        style = """
            QMainWindow, QWidget { background-color: #f8fafc; color: #1e2937; font-size: 14px; }
            QTabBar::tab { padding: 12px 20px; }
            QTabBar::tab:selected { background: #1e40af; color: white; }
            QTableWidget { background: white; border: 1px solid #cbd5e1; gridline-color: #e2e8f0; }
            QHeaderView::section {
                background-color: #1e40af;
                color: white;
                padding: 10px;
                font-weight: bold;
            }
            QPushButton {
                background-color: #2563eb;
                color: white;
                border-radius: 6px;
                padding: 10px 16px;
            }
            QPushButton:hover { background-color: #1d4ed8; }
            QLineEdit, QComboBox, QTextEdit, QSpinBox {
                background: white;
                border: 1px solid #cbd5e1;
                border-radius: 5px;
                padding: 6px;
            }
            QGroupBox {
                font-weight: bold;
                border: 1px solid #cbd5e1;
                border-radius: 8px;
                margin-top: 10px;
                padding: 10px;
            }
        """
        self.setStyleSheet(style)


# =========================================
# ЗАПУСК ПРИЛОЖЕНИЯ
# =========================================
if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    window = AutoServiceApp()
    window.show()

    print("=" * 60)
    print("🚀 Автосервис ТВ запущен!")
    print("Логин: admin")
    print("Пароль: admin123")
    print("=" * 60)

    sys.exit(app.exec())
