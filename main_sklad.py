"""
Автосервис "ТВ" - Система учета запчастей и складского хозяйства
Версия 3.1 (исправлен справочник запчастей)
"""

import sys
import csv
import os
import shutil
from datetime import datetime
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem,
    QMessageBox, QDialog, QFormLayout, QComboBox, QSpinBox, QDoubleSpinBox,
    QTextEdit, QDateEdit, QHeaderView, QAbstractItemView, QFileDialog,
    QScrollArea, QGridLayout, QFrame, QSplitter, QGroupBox
)
from PyQt6.QtCore import Qt, QDate, QSize
from PyQt6.QtGui import QColor, QPixmap
import pymysql
from pymysql.cursors import DictCursor

# Импорт сгенерированного UI класса
from main_window import Ui_MainWindow

# Конфигурация подключения к БД
DB_CONFIG = {
    'host': 'localhost',
    'user': 'root',
    'password': 'root',
    'database': 'autoservice_tv',
    'charset': 'utf8mb4',
    'cursorclass': DictCursor
}

db_connection = None
current_user = None


if getattr(sys, 'frozen', False):
    # Запуск из скомпилированного exe (PyInstaller)
    BASE_DIR = os.path.dirname(sys.executable)
else:
    # Запуск из исходников
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

PHOTOS_DIR = os.path.join(BASE_DIR, "part_photos")


def ensure_photos_dir():
    if not os.path.exists(PHOTOS_DIR):
        os.makedirs(PHOTOS_DIR)


def connect_db():
    global db_connection
    try:
        if db_connection is None or not db_connection.open:
            db_connection = pymysql.connect(**DB_CONFIG)
        return db_connection
    except Exception as e:
        QMessageBox.critical(None, "Ошибка подключения к БД",
                             f"Не удалось подключиться к базе данных:\n{str(e)}")
        return None


def get_valid_user_id(cursor):
    """
    Возвращает корректный id пользователя для внешнего ключа user_id.
    Ошибка MySQL 1452 часто возникает, когда в inventory/incoming/outgoing
    передается employee_id вместо users.id или пустое значение.
    """
    candidates = []
    if current_user:
        for key in ('id', 'user_id'):
            value = current_user.get(key)
            if value not in (None, ''):
                candidates.append(value)

        employee_id = current_user.get('employee_id')
        if employee_id not in (None, ''):
            cursor.execute("SELECT id FROM users WHERE employee_id = %s LIMIT 1", (employee_id,))
            row = cursor.fetchone()
            if row:
                candidates.append(row['id'])

    for user_id in candidates:
        cursor.execute("SELECT id FROM users WHERE id = %s LIMIT 1", (user_id,))
        row = cursor.fetchone()
        if row:
            return row['id']

    cursor.execute("SELECT id FROM users ORDER BY id LIMIT 1")
    row = cursor.fetchone()
    return row['id'] if row else None


def get_default_cell_id(cursor):
    """
    Возвращает существующую ячейку склада.
    Если ячеек нет, создает базовую A-01, чтобы не получить ошибку FK 1452.
    """
    cursor.execute("SELECT id FROM warehouse_cells ORDER BY id LIMIT 1")
    row = cursor.fetchone()
    if row:
        return row['id']

    cursor.execute(
        "INSERT INTO warehouse_cells (cell_code, description) VALUES (%s, %s)",
        ('A-01', 'Стеллаж A, полка 1')
    )
    return cursor.lastrowid


class LoginDialog(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Авторизация - Автосервис ТВ")
        self.setModal(True)
        self.setFixedSize(400, 250)

        layout = QVBoxLayout()
        title = QLabel("Автосервис 'ТВ'")
        title.setStyleSheet("font-size: 20px; font-weight: bold; margin: 10px;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        subtitle = QLabel("Система учета запчастей")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(subtitle)

        form_layout = QFormLayout()
        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("Введите логин")
        form_layout.addRow("Логин:", self.username_input)

        self.password_input = QLineEdit()
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_input.setPlaceholderText("Введите пароль")
        form_layout.addRow("Пароль:", self.password_input)
        layout.addLayout(form_layout)

        btn_layout = QHBoxLayout()
        self.login_btn = QPushButton("Вход")
        self.login_btn.clicked.connect(self.check_login)
        self.login_btn.setStyleSheet("background-color: #4CAF50; color: white; padding: 8px;")
        cancel_btn = QPushButton("Отмена")
        cancel_btn.clicked.connect(self.reject)

        btn_layout.addWidget(self.login_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)
        self.setLayout(layout)

        self.username_input.setText("admin")
        self.password_input.setText("admin123")

    def check_login(self):
        global current_user
        username = self.username_input.text().strip()
        password = self.password_input.text().strip()

        if not username or not password:
            QMessageBox.warning(self, "Ошибка", "Введите логин и пароль")
            return

        conn = connect_db()
        if not conn:
            return

        try:
            with conn.cursor() as cursor:
                sql = """
                    SELECT u.*, r.name as role_name, e.full_name
                    FROM users u
                    JOIN roles r ON u.role_id = r.id
                    LEFT JOIN employees e ON u.employee_id = e.id
                    WHERE u.username = %s AND u.password_hash = SHA2(%s, 256) AND e.is_active = 1
                """
                cursor.execute(sql, (username, password))
                user = cursor.fetchone()
                if user:
                    role_name = user['role_name']
                    if role_name not in ('admin', 'storekeeper'):
                        QMessageBox.warning(self, "Доступ запрещён",
                                            f"Роль '{role_name}' не имеет доступа к модулю учёта запчастей.\n"
                                            "Вход разрешён только администратору и кладовщику.")
                        return
                    current_user = user
                    self.accept()
                else:
                    QMessageBox.warning(self, "Ошибка", "Неверный логин или пароль")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Ошибка авторизации: {str(e)}")


class ProductCard(QFrame):
    def __init__(self, part_data, on_edit=None, on_delete=None, parent=None):
        super().__init__(parent)
        self.part_data = part_data
        self.part_id = part_data.get('id')
        self.on_edit = on_edit
        self.on_delete = on_delete
        self.setup_ui()
        self.setStyleSheet("""
            QFrame {
                background-color: white;
                border: 1px solid #E5E7EB;
                border-radius: 12px;
            }
            QFrame:hover {
                border: 1px solid #2563EB;
            }
        """)
        self.setFixedSize(220, 330)

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        self.photo_label = QLabel()
        self.photo_label.setFixedSize(180, 150)
        self.photo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.photo_label.setStyleSheet("border: none; background-color: #F9FAFB; border-radius: 8px;")

        image_path = self.part_data.get('image_photo')
        # ✅ ИСПРАВЛЕНИЕ: если путь относительный — строим абсолютный от BASE_DIR
        if image_path:
            if not os.path.isabs(image_path):
                image_path = os.path.join(BASE_DIR, image_path)
            if os.path.exists(image_path):
                pixmap = QPixmap(image_path)
                if not pixmap.isNull():
                    scaled = pixmap.scaled(180, 150, Qt.AspectRatioMode.KeepAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation)
                    self.photo_label.setPixmap(scaled)
                else:
                    self.photo_label.setText("📷\nНет фото")
            else:
                self.photo_label.setText("📷\nНет фото")
        else:
            self.photo_label.setText("📷\nНет фото")

        layout.addWidget(self.photo_label, alignment=Qt.AlignmentFlag.AlignCenter)

        name_label = QLabel(self.part_data.get('name', '')[:40])
        name_label.setWordWrap(True)
        name_label.setStyleSheet("font-weight: bold; font-size: 13px; color: #1A2340;")
        layout.addWidget(name_label)

        article_label = QLabel(f"Арт: {self.part_data.get('article', '')}")
        article_label.setStyleSheet("font-size: 11px; color: #64748B;")
        layout.addWidget(article_label)

        price = float(self.part_data.get('sale_price', 0))
        price_label = QLabel(f"{price:,.2f} ₽")
        price_label.setStyleSheet("font-size: 16px; font-weight: bold; color: #2563EB;")
        layout.addWidget(price_label)

        quantity = self.part_data.get('quantity', 0)
        if quantity <= 0:
            stock_label = QLabel("❌ Нет в наличии")
            stock_label.setStyleSheet("font-size: 11px; color: #DC2626;")
        elif quantity < 5:
            stock_label = QLabel(f"⚠️ Остаток: {quantity}")
            stock_label.setStyleSheet("font-size: 11px; color: #F59E0B;")
        else:
            stock_label = QLabel(f"✓ В наличии: {quantity}")
            stock_label.setStyleSheet("font-size: 11px; color: #10B981;")
        layout.addWidget(stock_label)

        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(8)

        edit_btn = QPushButton("✏️ Редактировать")
        edit_btn.setFixedHeight(30)
        edit_btn.setStyleSheet("""
            QPushButton {
                background-color: #E5E7EB;
                color: #1A2340;
                border: none;
                border-radius: 6px;
                font-size: 11px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #D1D5DB; }
        """)
        edit_btn.clicked.connect(lambda: self.on_edit(self.part_id) if self.on_edit else None)

        delete_btn = QPushButton("🗑️ Удалить")
        delete_btn.setFixedHeight(30)
        delete_btn.setStyleSheet("""
            QPushButton {
                background-color: #FEE2E2;
                color: #DC2626;
                border: none;
                border-radius: 6px;
                font-size: 11px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #FECACA; }
        """)
        delete_btn.clicked.connect(
            lambda: self.on_delete(self.part_id, self.part_data.get('name', '')) if self.on_delete else None)

        btn_layout.addWidget(edit_btn)
        btn_layout.addWidget(delete_btn)
        layout.addLayout(btn_layout)


class AddPartDialog(QDialog):
    def __init__(self, part_data=None):
        super().__init__()
        self.part_data = part_data
        self.image_path = None
        self.new_image_file = None
        self.setWindowTitle("Редактирование запчасти" if part_data else "Добавление запчасти")
        self.setModal(True)
        self.resize(700, 650)

        self.setStyleSheet("""
            QDialog { background-color: #FFFFFF; }
            QLabel { color: black; }
            QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTextEdit {
                background-color: #FFFFFF; color: black; border: 1px solid #D1D5DB;
                border-radius: 4px; padding: 4px;
            }
            QPushButton {
                background-color: #2563EB; color: white; border: none;
                padding: 6px 12px; border-radius: 4px; font-weight: bold;
            }
            QPushButton:hover { background-color: #1D4ED8; }
        """)

        ensure_photos_dir()

        main_layout = QHBoxLayout(self)
        left_widget = QWidget()
        form_layout = QFormLayout(left_widget)
        form_layout.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.article_input = QLineEdit()
        self.name_input = QLineEdit()
        self.category_combo = QComboBox()
        self.manufacturer_input = QLineEdit()
        self.unit_input = QLineEdit()
        self.min_stock_input = QSpinBox()
        self.min_stock_input.setRange(0, 10000)
        self.purchase_price_input = QDoubleSpinBox()
        self.purchase_price_input.setRange(0, 1000000)
        self.purchase_price_input.setDecimals(2)
        self.sale_price_input = QDoubleSpinBox()
        self.sale_price_input.setRange(0, 1000000)
        self.sale_price_input.setDecimals(2)
        self.compatibility_input = QTextEdit()
        self.compatibility_input.setMaximumHeight(80)
        self.notes_input = QTextEdit()
        self.notes_input.setMaximumHeight(80)

        self.photo_label = QLabel("Нет фото")
        self.photo_label.setFixedSize(200, 150)
        self.photo_label.setStyleSheet("border: 1px solid #D1D5DB; border-radius: 4px; background-color: #F3F4F6;")
        self.photo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.photo_label.setScaledContents(True)

        self.btn_load_photo = QPushButton("📷 Загрузить фото")
        self.btn_load_photo.clicked.connect(self.load_photo)
        self.btn_clear_photo = QPushButton("🗑️ Удалить фото")
        self.btn_clear_photo.clicked.connect(self.clear_photo)

        photo_layout = QVBoxLayout()
        photo_layout.addWidget(self.photo_label)
        photo_layout.addWidget(self.btn_load_photo)
        photo_layout.addWidget(self.btn_clear_photo)

        form_layout.addRow("Артикул*:", self.article_input)
        form_layout.addRow("Название*:", self.name_input)
        form_layout.addRow("Категория:", self.category_combo)
        form_layout.addRow("Производитель:", self.manufacturer_input)
        form_layout.addRow("Ед. изм.:", self.unit_input)
        form_layout.addRow("Мин. остаток:", self.min_stock_input)
        form_layout.addRow("Закуп. цена*:", self.purchase_price_input)
        form_layout.addRow("Продаж. цена*:", self.sale_price_input)
        form_layout.addRow("Совместимость:", self.compatibility_input)
        form_layout.addRow("Примечания:", self.notes_input)
        form_layout.addRow("Фото:", photo_layout)

        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)

        btn_layout = QHBoxLayout()
        save_btn = QPushButton("💾 Сохранить")
        save_btn.clicked.connect(self.save_part)
        cancel_btn = QPushButton("❌ Отмена")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addStretch()
        btn_layout.addWidget(save_btn)
        btn_layout.addWidget(cancel_btn)

        right_layout.addStretch()
        right_layout.addLayout(btn_layout)

        main_layout.addWidget(left_widget, stretch=2)
        main_layout.addWidget(right_widget, stretch=1)

        self.load_categories()
        if part_data:
            self.load_part_data()

    def load_categories(self):
        conn = connect_db()
        if conn:
            try:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT id, name FROM categories ORDER BY name")
                    categories = cursor.fetchall()
                    self.category_combo.addItem("", None)
                    for cat in categories:
                        self.category_combo.addItem(cat['name'], cat['id'])
            except Exception as e:
                QMessageBox.warning(self, "Ошибка", f"Не удалось загрузить категории: {str(e)}")

    def load_part_data(self):
        self.article_input.setText(self.part_data['article'])
        self.name_input.setText(self.part_data['name'])
        self.manufacturer_input.setText(self.part_data.get('manufacturer', ''))
        self.unit_input.setText(self.part_data.get('unit', 'шт'))
        self.min_stock_input.setValue(self.part_data.get('min_stock', 0))
        self.purchase_price_input.setValue(float(self.part_data.get('purchase_price', 0)))
        self.sale_price_input.setValue(float(self.part_data.get('sale_price', 0)))
        self.compatibility_input.setText(self.part_data.get('compatibility', ''))
        self.notes_input.setText(self.part_data.get('notes', ''))

        cat_id = self.part_data.get('category_id')
        if cat_id:
            idx = self.category_combo.findData(cat_id)
            if idx >= 0:
                self.category_combo.setCurrentIndex(idx)

        image_path = self.part_data.get('image_photo')
        # ✅ ИСПРАВЛЕНИЕ: если путь относительный — строим абсолютный от BASE_DIR
        if image_path:
            if not os.path.isabs(image_path):
                image_path = os.path.join(BASE_DIR, image_path)
            if os.path.exists(image_path):
                pixmap = QPixmap(image_path)
                if not pixmap.isNull():
                    scaled_pixmap = pixmap.scaled(200, 150, Qt.AspectRatioMode.KeepAspectRatio,
                                                  Qt.TransformationMode.SmoothTransformation)
                    self.photo_label.setPixmap(scaled_pixmap)
                    self.image_path = image_path

    def load_photo(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Выберите фото", "", "Изображения (*.png *.jpg *.jpeg *.bmp *.gif)"
        )
        if file_path:
            ensure_photos_dir()
            ext = os.path.splitext(file_path)[1]
            new_filename = f"part_{datetime.now().strftime('%Y%m%d_%H%M%S')}{ext}"
            new_path = os.path.join(PHOTOS_DIR, new_filename)
            shutil.copy2(file_path, new_path)

            pixmap = QPixmap(new_path)
            if not pixmap.isNull():
                scaled_pixmap = pixmap.scaled(200, 150, Qt.AspectRatioMode.KeepAspectRatio,
                                              Qt.TransformationMode.SmoothTransformation)
                self.photo_label.setPixmap(scaled_pixmap)
                self.new_image_file = new_path
                self.image_path = new_path

    def clear_photo(self):
        self.photo_label.clear()
        self.photo_label.setText("Нет фото")
        self.new_image_file = None
        self.image_path = None

    def save_part(self):
        article = self.article_input.text().strip()
        name = self.name_input.text().strip()
        purchase_price = self.purchase_price_input.value()
        sale_price = self.sale_price_input.value()

        if not article or not name or purchase_price <= 0 or sale_price <= 0:
            QMessageBox.warning(self, "Ошибка", "Заполните обязательные поля (артикул, название, цены > 0)")
            return

        category_id = self.category_combo.currentData()
        manufacturer = self.manufacturer_input.text().strip() or None
        unit = self.unit_input.text().strip() or "шт"
        min_stock = self.min_stock_input.value()
        compatibility = self.compatibility_input.toPlainText().strip()
        notes = self.notes_input.toPlainText().strip()
        image_path = self.image_path

        conn = connect_db()
        if not conn:
            return

        try:
            with conn.cursor() as cursor:
                if self.part_data:
                    sql = """
                        UPDATE parts
                        SET article=%s, name=%s, category_id=%s, manufacturer=%s,
                            unit=%s, min_stock=%s, purchase_price=%s, sale_price=%s,
                            compatibility=%s, notes=%s, image_photo=%s
                        WHERE id=%s
                    """
                    cursor.execute(sql, (article, name, category_id, manufacturer, unit,
                                         min_stock, purchase_price, sale_price,
                                         compatibility, notes, image_path, self.part_data['id']))
                else:
                    sql = """
                        INSERT INTO parts (article, name, category_id, manufacturer, unit,
                                           min_stock, purchase_price, sale_price, compatibility, notes, image_photo)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """
                    cursor.execute(sql, (article, name, category_id, manufacturer, unit,
                                         min_stock, purchase_price, sale_price, compatibility, notes, image_path))
                    part_id = cursor.lastrowid
                    cell_id = get_default_cell_id(cursor)
                    cursor.execute(
                        "INSERT INTO stock (part_id, cell_id, quantity, reserved_quantity) VALUES (%s, %s, 0, 0)",
                        (part_id, cell_id))
                conn.commit()
                self.accept()
        except pymysql.err.IntegrityError:
            QMessageBox.warning(self, "Ошибка", "Запчасть с таким артикулом уже существует")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Ошибка при сохранении: {str(e)}")


class MainWindow(QMainWindow, Ui_MainWindow):
    def __init__(self):
        super().__init__()
        self.setupUi(self)

        # Скрываем нижние кнопки удаления/редактирования в справочнике запчастей
        for btn_name in ['btnEditPart','btnDeletePart','pushButtonEdit','pushButtonDelete']:
            if hasattr(self, btn_name):
                getattr(self, btn_name).hide()

        user_name = current_user.get('full_name', current_user.get('username', ''))
        user_role = current_user.get('role', current_user.get('role_name', ''))
        self.setWindowTitle(f"Автосервис ТВ - Учет запчастей (Пользователь: {user_name})")

        self.menubar.setVisible(False)

        current_date = QDate.currentDate()
        self.dateEditDocDate.setDate(current_date)
        self.dateEditOutDocDate.setDate(current_date)
        self.dateEditInventoryDate.setDate(current_date)
        self.dateEditReportStart.setDate(current_date.addDays(-30))
        self.dateEditReportEnd.setDate(current_date)

        # Скрываем стандартную таблицу на вкладке "Справочник запчастей"
        self.tableViewParts.setVisible(False)

        # Создаём область для карточек
        self.setup_parts_grid()

        self.setup_other_tables()
        self.connect_signals()
        self.load_parts()
        self.load_stock()
        self.load_suppliers()
        self.setup_permissions()

        self.tabWidget.setCurrentIndex(0)

        self.statusbar.showMessage(f"Добро пожаловать, {user_name}! Роль: {user_role}")

    def setup_parts_grid(self):
        """Создаёт грид с карточками товаров на вкладке справочника"""
        tab_parts = self.tabWidget.widget(0)
        layout = tab_parts.layout()

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setStyleSheet("QScrollArea { border: none; background-color: #F0F4FF; }")

        self.cards_container = QWidget()
        self.cards_layout = QGridLayout(self.cards_container)
        self.cards_layout.setSpacing(16)
        self.cards_layout.setContentsMargins(16, 16, 16, 16)
        self.cards_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        scroll_area.setWidget(self.cards_container)

        for i in range(layout.count()):
            item = layout.itemAt(i)
            if item.widget() and isinstance(item.widget(), QGroupBox) and item.widget().title() == "Поиск и фильтрация":
                layout.insertWidget(i + 1, scroll_area)
                break
        else:
            layout.addWidget(scroll_area)

    def setup_other_tables(self):
        """Настройка таблиц: читаемые заголовки и ширина столбцов."""
        self._prepare_table(
            self.tableViewStock,
            ['Артикул', 'Наименование', 'Производитель', 'Остаток', 'Резерв', 'Доступно', 'Ячейка'],
            stretch_columns=(1,),
            widths={0: 140, 2: 170, 3: 95, 4: 95, 5: 95, 6: 110}
        )
        self._prepare_table(
            self.tableIncomingItems,
            ['Запчасть', 'Наименование', 'Кол-во', 'Цена закупки', 'Сумма', 'Ячейка'],
            stretch_columns=(0, 1),
            widths={2: 90, 3: 130, 4: 120, 5: 110}
        )
        self._prepare_table(
            self.tableOutgoingItems,
            ['Запчасть', 'Наименование', 'Доступно', 'Кол-во', 'Цена продажи'],
            stretch_columns=(0, 1),
            widths={2: 100, 3: 90, 4: 130}
        )
        self._prepare_table(
            self.tableInventory,
            ['Артикул', 'Запчасть', 'Ожидаемое', 'Фактическое', 'Разница', 'Статус', 'ID'],
            stretch_columns=(1,),
            widths={0: 140, 2: 115, 3: 115, 4: 95, 5: 150, 6: 70}
        )
        self.tableInventory.setColumnHidden(6, True)
        self._prepare_table(self.tableViewReport, [], stretch_columns=())

    def _prepare_table(self, table, headers=None, stretch_columns=(), widths=None):
        """Единая настройка таблиц, чтобы столбцы не выглядели пронумерованными и были читаемыми."""
        headers = headers or []
        widths = widths or {}
        if headers:
            table.setColumnCount(len(headers))
            table.setHorizontalHeaderLabels(headers)

        table.setAlternatingRowColors(True)
        table.setWordWrap(True)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        header = table.horizontalHeader()
        header.setVisible(True)
        header.setMinimumSectionSize(80)
        header.setStretchLastSection(False)

        for col in range(table.columnCount()):
            if col in stretch_columns:
                header.setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)
            else:
                header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
                if col in widths:
                    table.setColumnWidth(col, widths[col])

        table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)

    def _resize_table_to_contents(self, table, stretch_columns=(), widths=None):
        """Обновляет ширину после загрузки данных, сохраняя растянутые колонки с длинными названиями."""
        widths = widths or {}
        header = table.horizontalHeader()
        for col in range(table.columnCount()):
            if col in stretch_columns:
                header.setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)
            else:
                header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
                table.resizeColumnToContents(col)
                if col in widths and table.columnWidth(col) < widths[col]:
                    table.setColumnWidth(col, widths[col])
                header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)

    def connect_signals(self):
        # Справочник запчастей
        self.btnSearchParts.clicked.connect(self.search_parts)
        self.btnClearSearch.clicked.connect(self.clear_parts_search)
        self.btnAddPart.clicked.connect(self.add_part)

        # Остатки
        self.btnRefreshStock.clicked.connect(self.load_stock)
        self.btnExportStock.clicked.connect(self.export_stock)

        # Приход
        self.btnAddIncomingItem.clicked.connect(self.add_incoming_item)
        self.btnRemoveIncomingItem.clicked.connect(self.remove_incoming_item)
        self.btnSaveIncoming.clicked.connect(self.save_incoming)
        self.btnClearIncoming.clicked.connect(self.clear_incoming)

        # Выдача
        self.btnAddOutgoingItem.clicked.connect(self.add_outgoing_item)
        self.btnRemoveOutgoingItem.clicked.connect(self.remove_outgoing_item)
        self.btnCheckAvailability.clicked.connect(self.check_availability)
        self.btnSaveOutgoing.clicked.connect(self.save_outgoing)
        self.btnClearOutgoing.clicked.connect(self.clear_outgoing)

        # Инвентаризация
        self.btnCreateInventory.clicked.connect(self.create_inventory)
        self.btnCompleteInventory.clicked.connect(self.complete_inventory)
        self.btnCancelInventory.clicked.connect(self.cancel_inventory)
        self.btnApplyInventory.clicked.connect(self.apply_inventory)

        # Отчёты
        self.btnGenerateReport.clicked.connect(self.generate_report)
        self.btnExportReport.clicked.connect(self.export_report)

    def setup_permissions(self):
        role = current_user.get('role', current_user.get('role_name', ''))

        if role == 'admin':
            # Администратор видит весь складской модуль без ограничений.
            pass

        elif role == 'storekeeper':
            # Кладовщик работает со складом, но без инвентаризации.
            self.btnAddPart.setEnabled(False)
            self.tabWidget.setTabEnabled(4, False)
            self.btnCreateInventory.setEnabled(False)
            self.btnCompleteInventory.setEnabled(False)
            self.btnApplyInventory.setEnabled(False)
            self.btnCancelInventory.setEnabled(False)
            self.tableInventory.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

        elif role == 'accountant':
            # Бухгалтеру складской модуль нужен только для отчетов.
            self._setup_accountant_stock_view()

        else:
            self.setEnabled(False)
            QMessageBox.critical(self, "Ошибка", "У вас нет прав для работы в системе.")
            self.close()

    def _setup_accountant_stock_view(self):
        """
        Ограничение складского модуля для бухгалтера:
        оставить только вкладку отчетов.
        Вкладка инвентаризации и все остальные вкладки полностью скрываются.
        """
        visible_tabs = []

        for index in range(self.tabWidget.count()):
            title = self.tabWidget.tabText(index).strip().lower()

            # Показываем только вкладку отчетов.
            # Инвентаризация специально НЕ допускается.
            is_reports_tab = ("отчет" in title) or ("отчёт" in title)

            self.tabWidget.setTabVisible(index, is_reports_tab)

            if is_reports_tab:
                visible_tabs.append(index)

        if visible_tabs:
            self.tabWidget.setCurrentIndex(visible_tabs[0])

        # На всякий случай блокируем все кнопки инвентаризации,
        # даже если вкладка будет переименована в .ui.
        self.btnCreateInventory.setEnabled(False)
        self.btnCompleteInventory.setEnabled(False)
        self.btnApplyInventory.setEnabled(False)
        self.btnCancelInventory.setEnabled(False)
        self.tableInventory.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

    def edit_part_card(self, part_id):
        conn = connect_db()
        if conn:
            try:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT * FROM parts WHERE id = %s", (part_id,))
                    part = cursor.fetchone()
                    if part:
                        dialog = AddPartDialog(part)
                        if dialog.exec():
                            self.load_parts()
                            QMessageBox.information(self, "Успех", "Запчасть обновлена")
            except Exception as e:
                QMessageBox.critical(self, "Ошибка", str(e))

    def delete_part_card(self, part_id, part_name):
        """Удаление запчасти с возможностью принудительного удаления"""
        conn = connect_db()
        if not conn:
            return

        try:
            with conn.cursor() as cursor:
                # Проверяем использование запчасти в различных таблицах
                cursor.execute("SELECT COUNT(*) as cnt FROM order_parts WHERE part_id = %s", (part_id,))
                order_parts_count = cursor.fetchone()['cnt']

                cursor.execute("SELECT COUNT(*) as cnt FROM incoming_items WHERE part_id = %s", (part_id,))
                incoming_count = cursor.fetchone()['cnt']

                cursor.execute("SELECT COUNT(*) as cnt FROM outgoing_items WHERE part_id = %s", (part_id,))
                outgoing_count = cursor.fetchone()['cnt']

                cursor.execute("SELECT COUNT(*) as cnt FROM inventory_items WHERE part_id = %s", (part_id,))
                inventory_count = cursor.fetchone()['cnt']

                # Если запчасть используется
                if order_parts_count > 0 or incoming_count > 0 or outgoing_count > 0 or inventory_count > 0:
                    msg = QMessageBox(self)
                    msg.setWindowTitle("Внимание! Потеря данных")
                    msg.setIcon(QMessageBox.Icon.Warning)
                    msg.setText(f"❌ Запчасть '{part_name}' используется в документах!\n\n"
                                f"📊 Статистика использования:\n"
                                f"• Заказ-наряды: {order_parts_count}\n"
                                f"• Документы прихода: {incoming_count}\n"
                                f"• Документы выдачи: {outgoing_count}\n"
                                f"• Инвентаризации: {inventory_count}\n\n"
                                f"⚠️ При удалении будут также удалены ВСЕ связанные записи!\n"
                                f"Это действие НЕЛЬЗЯ будет отменить!")

                    # Создаём кнопки
                    btn_delete = msg.addButton("🗑️ Удалить с потерей данных", QMessageBox.ButtonRole.DestructiveRole)
                    btn_cancel = msg.addButton("❌ Отмена", QMessageBox.ButtonRole.RejectRole)

                    msg.setDefaultButton(btn_cancel)
                    msg.exec()

                    if msg.clickedButton() == btn_delete:
                        # Принудительное удаление
                        try:
                            # Сначала удаляем записи из связанных таблиц
                            cursor.execute("DELETE FROM order_parts WHERE part_id = %s", (part_id,))
                            cursor.execute("DELETE FROM incoming_items WHERE part_id = %s", (part_id,))
                            cursor.execute("DELETE FROM outgoing_items WHERE part_id = %s", (part_id,))
                            cursor.execute("DELETE FROM inventory_items WHERE part_id = %s", (part_id,))
                            cursor.execute("DELETE FROM part_analogs WHERE part_id = %s OR analog_part_id = %s",
                                           (part_id, part_id))
                            cursor.execute("DELETE FROM stock WHERE part_id = %s", (part_id,))
                            cursor.execute("DELETE FROM parts WHERE id = %s", (part_id,))
                            conn.commit()
                            self.load_parts()
                            QMessageBox.information(self, "Успех",
                                                    f"✅ Запчасть '{part_name}' удалена вместе со всеми связанными записями\n\n"
                                                    f"Удалено записей:\n"
                                                    f"• В заказ-нарядах: {order_parts_count}\n"
                                                    f"• В приходах: {incoming_count}\n"
                                                    f"• В выдачах: {outgoing_count}\n"
                                                    f"• В инвентаризациях: {inventory_count}")
                        except Exception as e:
                            conn.rollback()
                            QMessageBox.critical(self, "Ошибка", f"Ошибка при удалении: {str(e)}")
                    return

                # Если запчасть не используется - обычное удаление
                reply = QMessageBox.question(self, "Подтверждение",
                                             f"Удалить запчасть '{part_name}'?\n\n"
                                             "⚠️ Внимание: Это действие нельзя отменить!",
                                             QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)

                if reply == QMessageBox.StandardButton.Yes:
                    cursor.execute("DELETE FROM stock WHERE part_id = %s", (part_id,))
                    cursor.execute("DELETE FROM parts WHERE id = %s", (part_id,))
                    conn.commit()
                    self.load_parts()
                    QMessageBox.information(self, "Успех", f"Запчасть '{part_name}' удалена")

        except Exception as e:
            conn.rollback()
            QMessageBox.critical(self, "Ошибка", f"Ошибка при удалении: {str(e)}")
        finally:
            conn.close()

    def load_parts(self, search_params=None):
        conn = connect_db()
        if not conn:
            return
        try:
            with conn.cursor() as cursor:
                sql = """
                    SELECT p.id, p.article, p.name, c.name as category_name,
                           p.manufacturer, p.unit, p.min_stock,
                           p.purchase_price, p.sale_price, p.image_photo,
                           COALESCE(SUM(s.quantity), 0) as quantity
                    FROM parts p
                    LEFT JOIN categories c ON p.category_id = c.id
                    LEFT JOIN stock s ON p.id = s.part_id
                    WHERE 1=1
                """
                params = []
                if search_params:
                    if search_params.get('article'):
                        sql += " AND p.article LIKE %s"
                        params.append(f"%{search_params['article']}%")
                    if search_params.get('name'):
                        sql += " AND p.name LIKE %s"
                        params.append(f"%{search_params['name']}%")
                    if search_params.get('manufacturer'):
                        sql += " AND p.manufacturer LIKE %s"
                        params.append(f"%{search_params['manufacturer']}%")
                sql += " GROUP BY p.id ORDER BY p.name"
                cursor.execute(sql, params)
                parts = cursor.fetchall()

                self.clear_grid()

                if not parts:
                    empty_label = QLabel(
                        "📦 Нет запчастей в справочнике.\nНажмите «Добавить запчасть» для создания первой записи.")
                    empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    empty_label.setStyleSheet("font-size: 14px; color: #64748B; padding: 40px;")
                    self.cards_layout.addWidget(empty_label, 0, 0)
                else:
                    for i, part in enumerate(parts):
                        card = ProductCard(part, on_edit=self.edit_part_card, on_delete=self.delete_part_card)
                        row = i // 4
                        col = i % 4
                        self.cards_layout.addWidget(card, row, col)

        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Ошибка загрузки запчастей: {str(e)}")

    def clear_grid(self):
        while self.cards_layout.count():
            child = self.cards_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()

    def search_parts(self):
        params = {
            'article': self.lineEditArticleSearch.text().strip(),
            'name': self.lineEditNameSearch.text().strip(),
            'manufacturer': self.lineEditManufacturerSearch.text().strip()
        }
        self.load_parts(params)

    def clear_parts_search(self):
        self.lineEditArticleSearch.clear()
        self.lineEditNameSearch.clear()
        self.lineEditManufacturerSearch.clear()
        self.load_parts()

    def add_part(self):
        dialog = AddPartDialog()
        if dialog.exec():
            self.load_parts()
            QMessageBox.information(self, "Успех", "Запчасть добавлена")

    def load_stock(self):
        conn = connect_db()
        if not conn:
            return
        try:
            with conn.cursor() as cursor:
                sql = """
                    SELECT p.article, p.name, p.manufacturer,
                           s.quantity, s.reserved_quantity,
                           (s.quantity - s.reserved_quantity) as available,
                           wc.cell_code
                    FROM stock s
                    JOIN parts p ON s.part_id = p.id
                    JOIN warehouse_cells wc ON s.cell_id = wc.id
                    WHERE s.quantity > 0 OR s.reserved_quantity > 0
                    ORDER BY p.name
                """
                cursor.execute(sql)
                stock = cursor.fetchall()
                self.tableViewStock.setRowCount(len(stock))
                headers = ['Артикул', 'Наименование', 'Производитель', 'Остаток', 'Резерв', 'Доступно', 'Ячейка']
                self.tableViewStock.setColumnCount(len(headers))
                self.tableViewStock.setHorizontalHeaderLabels(headers)

                for i, item in enumerate(stock):
                    self.tableViewStock.setItem(i, 0, QTableWidgetItem(item['article']))
                    self.tableViewStock.setItem(i, 1, QTableWidgetItem(item['name']))
                    self.tableViewStock.setItem(i, 2, QTableWidgetItem(item['manufacturer'] or ''))
                    self.tableViewStock.setItem(i, 3, QTableWidgetItem(str(item['quantity'])))
                    self.tableViewStock.setItem(i, 4, QTableWidgetItem(str(item['reserved_quantity'])))
                    self.tableViewStock.setItem(i, 5, QTableWidgetItem(str(item['available'])))
                    self.tableViewStock.setItem(i, 6, QTableWidgetItem(item['cell_code'] or ''))

                    if item['available'] < 5 and item['available'] > 0:
                        for col in range(len(headers)):
                            self.tableViewStock.item(i, col).setBackground(QColor("#FFFACD"))
                            self.tableViewStock.item(i, col).setForeground(Qt.GlobalColor.black)
                    elif item['available'] == 0:
                        for col in range(len(headers)):
                            self.tableViewStock.item(i, col).setBackground(QColor("#FFCCCC"))
                            self.tableViewStock.item(i, col).setForeground(Qt.GlobalColor.black)

                self._resize_table_to_contents(
                    self.tableViewStock,
                    stretch_columns=(1,),
                    widths={0: 140, 2: 170, 3: 95, 4: 95, 5: 95, 6: 110}
                )
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Ошибка загрузки остатков: {str(e)}")

    def export_stock(self):
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить CSV", "", "CSV файлы (*.csv)")
        if not path:
            return
        try:
            with open(path, 'w', newline='', encoding='utf-8-sig') as f:
                writer = csv.writer(f, delimiter=';')
                headers = []
                for i in range(self.tableViewStock.columnCount()):
                    header_item = self.tableViewStock.horizontalHeaderItem(i)
                    headers.append(header_item.text() if header_item else f"Column_{i}")
                writer.writerow(headers)
                for row in range(self.tableViewStock.rowCount()):
                    row_data = []
                    for col in range(self.tableViewStock.columnCount()):
                        item = self.tableViewStock.item(row, col)
                        row_data.append(item.text() if item else '')
                    writer.writerow(row_data)
            QMessageBox.information(self, "Успех", f"Данные экспортированы в файл:\n{path}")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Ошибка при экспорте: {str(e)}")

    # ---------- Приход ----------
    def load_suppliers(self):
        conn = connect_db()
        if conn:
            try:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT id, name FROM suppliers ORDER BY name")
                    suppliers = cursor.fetchall()
                    self.comboBoxSupplier.clear()
                    for sup in suppliers:
                        self.comboBoxSupplier.addItem(sup['name'], sup['id'])
            except Exception as e:
                print(f"Ошибка загрузки поставщиков: {e}")

    def load_parts_to_combo(self, combo):
        conn = connect_db()
        if conn:
            try:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT id, article, name FROM parts ORDER BY article")
                    parts = cursor.fetchall()
                    combo.addItem("Выберите запчасть", None)
                    for part in parts:
                        combo.addItem(f"{part['article']} - {part['name']}", part['id'])
            except Exception as e:
                print(f"Ошибка загрузки запчастей: {e}")

    def load_cells_to_combo(self, combo):
        conn = connect_db()
        if not conn:
            return
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT id, cell_code FROM warehouse_cells ORDER BY cell_code")
                cells = cursor.fetchall()
                if not cells:
                    cursor.execute("INSERT INTO warehouse_cells (cell_code, description) VALUES (%s, %s)",
                                   ('A-01', 'Стеллаж A, полка 1'))
                    conn.commit()
                    cursor.execute("SELECT id, cell_code FROM warehouse_cells ORDER BY cell_code")
                    cells = cursor.fetchall()
                combo.clear()
                for cell in cells:
                    combo.addItem(cell['cell_code'], cell['id'])
                if combo.count() > 0:
                    combo.setCurrentIndex(0)
        except Exception as e:
            print(f"Ошибка загрузки ячеек: {e}")

    def add_incoming_item(self):
        row = self.tableIncomingItems.rowCount()
        self.tableIncomingItems.insertRow(row)

        combo_part = QComboBox()
        self.load_parts_to_combo(combo_part)
        self.tableIncomingItems.setCellWidget(row, 0, combo_part)
        combo_part.currentIndexChanged.connect(lambda: self.on_incoming_part_selected(row))

        self.tableIncomingItems.setItem(row, 1, QTableWidgetItem(""))

        qty_spin = QSpinBox()
        qty_spin.setRange(1, 10000)
        qty_spin.valueChanged.connect(lambda: self.update_incoming_total())
        self.tableIncomingItems.setCellWidget(row, 2, qty_spin)

        price_spin = QDoubleSpinBox()
        price_spin.setRange(0, 1000000)
        price_spin.setDecimals(2)
        price_spin.valueChanged.connect(lambda: self.update_incoming_total())
        self.tableIncomingItems.setCellWidget(row, 3, price_spin)

        self.tableIncomingItems.setItem(row, 4, QTableWidgetItem("0.00"))

        combo_cell = QComboBox()
        self.load_cells_to_combo(combo_cell)
        self.tableIncomingItems.setCellWidget(row, 5, combo_cell)

        if not self.lineEditDocNumber.text():
            self.lineEditDocNumber.setText(f"IN-{datetime.now().strftime('%Y%m%d-%H%M%S')}")

        self._prepare_table(
            self.tableIncomingItems,
            ['Запчасть', 'Наименование', 'Кол-во', 'Цена закупки', 'Сумма', 'Ячейка'],
            stretch_columns=(0, 1),
            widths={2: 90, 3: 130, 4: 120, 5: 110}
        )

    def on_incoming_part_selected(self, row):
        combo = self.tableIncomingItems.cellWidget(row, 0)
        if combo:
            part_id = combo.currentData()
            if part_id:
                conn = connect_db()
                if conn:
                    try:
                        with conn.cursor() as cursor:
                            cursor.execute("SELECT name FROM parts WHERE id = %s", (part_id,))
                            part = cursor.fetchone()
                            if part:
                                self.tableIncomingItems.setItem(row, 1, QTableWidgetItem(part['name']))
                    except Exception as e:
                        print(f"Ошибка: {e}")

    def update_incoming_total(self):
        total = 0.0
        for row in range(self.tableIncomingItems.rowCount()):
            qty_widget = self.tableIncomingItems.cellWidget(row, 2)
            price_widget = self.tableIncomingItems.cellWidget(row, 3)
            if qty_widget and price_widget:
                qty = qty_widget.value()
                price = price_widget.value()
                total_item = qty * price
                self.tableIncomingItems.setItem(row, 4, QTableWidgetItem(f"{total_item:.2f}"))
                total += total_item
        self.labelTotalAmount.setText(f"Итого: {total:.2f} руб.")
        self._resize_table_to_contents(
            self.tableIncomingItems,
            stretch_columns=(0, 1),
            widths={2: 90, 3: 130, 4: 120, 5: 110}
        )

    def remove_incoming_item(self):
        row = self.tableIncomingItems.currentRow()
        if row >= 0:
            self.tableIncomingItems.removeRow(row)
            self.update_incoming_total()

    def save_incoming(self):
        try:
            if self.tableIncomingItems.rowCount() == 0:
                QMessageBox.warning(self, "Ошибка", "Добавьте хотя бы одну позицию")
                return

            doc_number = self.lineEditDocNumber.text().strip()
            if not doc_number:
                QMessageBox.warning(self, "Ошибка", "Введите номер документа")
                return

            doc_date = self.dateEditDocDate.date().toPyDate()
            supplier_id = self.comboBoxSupplier.currentData()
            if not supplier_id:
                QMessageBox.warning(self, "Ошибка", "Выберите поставщика")
                return

            user_id = current_user.get('id') or current_user.get('user_id') or current_user.get('employee_id')

            for row in range(self.tableIncomingItems.rowCount()):
                combo_cell = self.tableIncomingItems.cellWidget(row, 5)
                if combo_cell is None or combo_cell.count() == 0:
                    new_combo = QComboBox()
                    self.load_cells_to_combo(new_combo)
                    self.tableIncomingItems.setCellWidget(row, 5, new_combo)
                    combo_cell = new_combo
                if combo_cell.currentData() is None and combo_cell.count() > 0:
                    combo_cell.setCurrentIndex(0)

            for row in range(self.tableIncomingItems.rowCount()):
                combo_part = self.tableIncomingItems.cellWidget(row, 0)
                part_id = combo_part.currentData() if combo_part else None
                if not part_id:
                    QMessageBox.warning(self, "Ошибка", f"В строке {row + 1} не выбрана запчасть")
                    return

                combo_cell = self.tableIncomingItems.cellWidget(row, 5)
                if not combo_cell:
                    QMessageBox.warning(self, "Ошибка", f"В строке {row + 1} отсутствует виджет выбора ячейки")
                    return
                cell_id = combo_cell.currentData()
                if cell_id is None:
                    QMessageBox.warning(self, "Ошибка", f"В строке {row + 1} не выбрана ячейка склада.")
                    return

            conn = connect_db()
            if not conn:
                return

            try:
                with conn.cursor() as cursor:
                    user_id = get_valid_user_id(cursor)
                    if not user_id:
                        QMessageBox.warning(self, "Ошибка", "Не найден пользователь для оформления прихода. Проверьте таблицу users.")
                        return

                    sql_incoming = """
                        INSERT INTO incoming (document_number, supplier_id, incoming_date, user_id, total_amount, notes)
                        VALUES (%s, %s, %s, %s, 0, '')
                    """
                    cursor.execute(sql_incoming, (doc_number, supplier_id, doc_date, user_id))
                    incoming_id = cursor.lastrowid

                    total_sum = 0.0

                    for row in range(self.tableIncomingItems.rowCount()):
                        combo_part = self.tableIncomingItems.cellWidget(row, 0)
                        part_id = combo_part.currentData()
                        qty_spin = self.tableIncomingItems.cellWidget(row, 2)
                        quantity = qty_spin.value() if qty_spin else 0
                        price_spin = self.tableIncomingItems.cellWidget(row, 3)
                        price = price_spin.value() if price_spin else 0
                        combo_cell = self.tableIncomingItems.cellWidget(row, 5)
                        cell_id = combo_cell.currentData() if combo_cell else None

                        if quantity <= 0 or price <= 0:
                            continue

                        total_sum += quantity * price

                        cursor.execute("""
                            INSERT INTO incoming_items (incoming_id, part_id, cell_id, quantity, price)
                            VALUES (%s, %s, %s, %s, %s)
                        """, (incoming_id, part_id, cell_id, quantity, price))

                        cursor.execute("""
                            UPDATE stock
                            SET quantity = quantity + %s
                            WHERE part_id = %s AND cell_id = %s
                        """, (quantity, part_id, cell_id))
                        if cursor.rowcount == 0:
                            cursor.execute("""
                                INSERT INTO stock (part_id, cell_id, quantity, reserved_quantity)
                                VALUES (%s, %s, %s, 0)
                            """, (part_id, cell_id, quantity))

                    cursor.execute("UPDATE incoming SET total_amount = %s WHERE id = %s", (total_sum, incoming_id))
                    conn.commit()
                    QMessageBox.information(self, "Успех", f"Приход {doc_number} проведён")
                    self.clear_incoming()
                    self.load_stock()
            except Exception as e:
                conn.rollback()
                QMessageBox.critical(self, "Ошибка", f"Ошибка при сохранении прихода:\n{str(e)}")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Внешняя ошибка: {str(e)}")

    def clear_incoming(self):
        self.tableIncomingItems.setRowCount(0)
        self.lineEditDocNumber.clear()
        self.dateEditDocDate.setDate(QDate.currentDate())
        self.labelTotalAmount.setText("Итого: 0.00 руб.")

    # ---------- Выдача ----------
    def add_outgoing_item(self):
        row = self.tableOutgoingItems.rowCount()
        self.tableOutgoingItems.insertRow(row)
        combo = QComboBox()
        self.load_parts_to_combo(combo)
        self.tableOutgoingItems.setCellWidget(row, 0, combo)
        combo.currentIndexChanged.connect(lambda: self.on_outgoing_part_selected(row))
        self.tableOutgoingItems.setItem(row, 1, QTableWidgetItem(""))
        self.tableOutgoingItems.setItem(row, 2, QTableWidgetItem("0"))
        qty_spin = QSpinBox()
        qty_spin.setRange(1, 10000)
        qty_spin.valueChanged.connect(lambda: self.check_outgoing_availability(row))
        self.tableOutgoingItems.setCellWidget(row, 3, qty_spin)
        self.tableOutgoingItems.setItem(row, 4, QTableWidgetItem("0.00"))
        if not self.lineEditOutDocNumber.text():
            self.lineEditOutDocNumber.setText(f"OUT-{datetime.now().strftime('%Y%m%d-%H%M%S')}")

        self._prepare_table(
            self.tableOutgoingItems,
            ['Запчасть', 'Наименование', 'Доступно', 'Кол-во', 'Цена продажи'],
            stretch_columns=(0, 1),
            widths={2: 100, 3: 90, 4: 130}
        )

    def on_outgoing_part_selected(self, row):
        """Заполняет данные выбранной запчасти и безопасно ограничивает количество к выдаче."""
        try:
            combo = self.tableOutgoingItems.cellWidget(row, 0)
            if not combo:
                return

            part_id = combo.currentData()
            if not part_id:
                self.tableOutgoingItems.setItem(row, 1, QTableWidgetItem(""))
                self.tableOutgoingItems.setItem(row, 2, QTableWidgetItem("0"))
                self.tableOutgoingItems.setItem(row, 4, QTableWidgetItem("0.00"))
                qty_widget = self.tableOutgoingItems.cellWidget(row, 3)
                if qty_widget:
                    qty_widget.blockSignals(True)
                    qty_widget.setRange(0, 0)
                    qty_widget.setValue(0)
                    qty_widget.blockSignals(False)
                return

            conn = connect_db()
            if not conn:
                return

            with conn.cursor() as cursor:
                sql = """
                    SELECT p.name, p.sale_price,
                           COALESCE(SUM(s.quantity - s.reserved_quantity), 0) as available
                    FROM parts p
                    LEFT JOIN stock s ON p.id = s.part_id
                    WHERE p.id = %s
                    GROUP BY p.id
                """
                cursor.execute(sql, (part_id,))
                data = cursor.fetchone()

            if not data:
                return

            available = int(float(data.get('available') or 0))
            if available < 0:
                available = 0

            self.tableOutgoingItems.setItem(row, 1, QTableWidgetItem(str(data.get('name') or '')))
            self.tableOutgoingItems.setItem(row, 2, QTableWidgetItem(str(available)))
            self.tableOutgoingItems.setItem(row, 4, QTableWidgetItem(f"{float(data.get('sale_price') or 0):.2f}"))

            qty_widget = self.tableOutgoingItems.cellWidget(row, 3)
            if qty_widget:
                qty_widget.blockSignals(True)
                if available <= 0:
                    qty_widget.setRange(0, 0)
                    qty_widget.setValue(0)
                else:
                    qty_widget.setRange(1, available)
                    if qty_widget.value() < 1:
                        qty_widget.setValue(1)
                    elif qty_widget.value() > available:
                        qty_widget.setValue(available)
                qty_widget.blockSignals(False)

            self._resize_table_to_contents(
                self.tableOutgoingItems,
                stretch_columns=(0, 1),
                widths={2: 100, 3: 90, 4: 130}
            )
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Ошибка выбора запчасти:\n{str(e)}")

    def check_outgoing_availability(self, row):
        """Проверяет доступный остаток без краша, даже если введено больше доступного."""
        try:
            qty_widget = self.tableOutgoingItems.cellWidget(row, 3)
            avail_item = self.tableOutgoingItems.item(row, 2)
            if not qty_widget or not avail_item:
                return

            try:
                available = int(float(avail_item.text().replace(',', '.')))
            except (TypeError, ValueError):
                available = 0

            requested = int(qty_widget.value())

            if available <= 0:
                qty_widget.blockSignals(True)
                qty_widget.setRange(0, 0)
                qty_widget.setValue(0)
                qty_widget.blockSignals(False)
                QMessageBox.warning(self, "Ошибка", "Этой запчасти нет в наличии")
                return

            if qty_widget.maximum() != available or qty_widget.minimum() != 1:
                qty_widget.blockSignals(True)
                qty_widget.setRange(1, available)
                qty_widget.blockSignals(False)

            if requested > available:
                qty_widget.blockSignals(True)
                qty_widget.setValue(available)
                qty_widget.blockSignals(False)
                QMessageBox.warning(self, "Ошибка", f"Запрошено {requested}, доступно только {available}")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Ошибка проверки остатка:\n{str(e)}")

    def remove_outgoing_item(self):
        row = self.tableOutgoingItems.currentRow()
        if row >= 0:
            self.tableOutgoingItems.removeRow(row)

    def check_availability(self):
        try:
            ok = True
            has_positions = False
            for row in range(self.tableOutgoingItems.rowCount()):
                combo = self.tableOutgoingItems.cellWidget(row, 0)
                if not combo or not combo.currentData():
                    continue

                has_positions = True
                qty_widget = self.tableOutgoingItems.cellWidget(row, 3)
                avail_item = self.tableOutgoingItems.item(row, 2)
                name_item = self.tableOutgoingItems.item(row, 1)

                requested = int(qty_widget.value()) if qty_widget else 0
                try:
                    available = int(float(avail_item.text().replace(',', '.'))) if avail_item else 0
                except (TypeError, ValueError):
                    available = 0

                if requested <= 0:
                    ok = False
                    QMessageBox.warning(self, "Ошибка", f"В строке {row + 1} указано нулевое количество")
                    continue

                if requested > available:
                    ok = False
                    name = name_item.text() if name_item else f"строка {row + 1}"
                    if qty_widget:
                        qty_widget.blockSignals(True)
                        qty_widget.setValue(max(0, available))
                        qty_widget.blockSignals(False)
                    QMessageBox.warning(self, "Ошибка", f"Недостаточно '{name}': доступно {available}")

            if ok and has_positions:
                QMessageBox.information(self, "Проверка", "Все позиции доступны")
            elif not has_positions:
                QMessageBox.warning(self, "Ошибка", "Добавьте и выберите хотя бы одну запчасть")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Ошибка проверки доступности:\n{str(e)}")

    def save_outgoing(self):
        """Сохраняет выдачу без падения приложения при нехватке остатков."""
        try:
            if self.tableOutgoingItems.rowCount() == 0:
                QMessageBox.warning(self, "Ошибка", "Добавьте позиции")
                return

            doc_number = self.lineEditOutDocNumber.text().strip()
            if not doc_number:
                QMessageBox.warning(self, "Ошибка", "Введите номер документа")
                return

            issued_to = self.lineEditIssuedTo.text().strip()
            if not issued_to:
                QMessageBox.warning(self, "Ошибка", "Укажите кому выдается")
                return

            rows_to_issue = []
            for row in range(self.tableOutgoingItems.rowCount()):
                combo = self.tableOutgoingItems.cellWidget(row, 0)
                part_id = combo.currentData() if combo else None
                if not part_id:
                    continue

                qty_widget = self.tableOutgoingItems.cellWidget(row, 3)
                quantity = int(qty_widget.value()) if qty_widget else 0
                name_item = self.tableOutgoingItems.item(row, 1)
                price_item = self.tableOutgoingItems.item(row, 4)
                part_name = name_item.text() if name_item else f"id={part_id}"

                if quantity <= 0:
                    QMessageBox.warning(self, "Ошибка", f"Для запчасти '{part_name}' укажите количество больше 0")
                    return

                try:
                    price = float(price_item.text().replace(',', '.')) if price_item else 0
                except (TypeError, ValueError):
                    price = 0

                rows_to_issue.append({
                    'row': row,
                    'part_id': part_id,
                    'part_name': part_name,
                    'quantity': quantity,
                    'price': price,
                })

            if not rows_to_issue:
                QMessageBox.warning(self, "Ошибка", "Выберите хотя бы одну запчасть для выдачи")
                return

            conn = connect_db()
            if not conn:
                return

            try:
                with conn.cursor() as cursor:
                    user_id = get_valid_user_id(cursor)
                    if not user_id:
                        QMessageBox.warning(self, "Ошибка", "Не найден пользователь для оформления выдачи. Проверьте таблицу users.")
                        return

                    # Повторная проверка по базе прямо перед сохранением.
                    # Это защищает от ситуации, когда остаток изменился после выбора в таблице.
                    for item in rows_to_issue:
                        cursor.execute("""
                            SELECT COALESCE(SUM(quantity - reserved_quantity), 0) AS available
                            FROM stock
                            WHERE part_id = %s
                        """, (item['part_id'],))
                        available_row = cursor.fetchone()
                        available = int(float((available_row or {}).get('available') or 0))

                        if item['quantity'] > available:
                            qty_widget = self.tableOutgoingItems.cellWidget(item['row'], 3)
                            if qty_widget:
                                qty_widget.blockSignals(True)
                                if available <= 0:
                                    qty_widget.setRange(0, 0)
                                    qty_widget.setValue(0)
                                else:
                                    qty_widget.setRange(1, available)
                                    qty_widget.setValue(available)
                                qty_widget.blockSignals(False)
                            self.tableOutgoingItems.setItem(item['row'], 2, QTableWidgetItem(str(max(0, available))))
                            QMessageBox.warning(
                                self,
                                "Ошибка",
                                f"Недостаточно запчасти '{item['part_name']}'.\n"
                                f"Запрошено: {item['quantity']}, доступно: {available}.\n"
                                "Документ выдачи не сохранён."
                            )
                            return

                    sql_outgoing = """
                        INSERT INTO outgoing (document_number, order_id, outgoing_date, user_id, notes)
                        VALUES (%s, NULL, %s, %s, %s)
                    """
                    cursor.execute(sql_outgoing, (doc_number, self.dateEditOutDocDate.date().toPyDate(), user_id, issued_to))
                    outgoing_id = cursor.lastrowid

                    for item in rows_to_issue:
                        cursor.execute("""
                            INSERT INTO outgoing_items (outgoing_id, part_id, quantity, price)
                            VALUES (%s, %s, %s, %s)
                        """, (outgoing_id, item['part_id'], item['quantity'], item['price']))

                        remaining = item['quantity']
                        cursor.execute("""
                            SELECT cell_id, quantity, reserved_quantity
                            FROM stock
                            WHERE part_id = %s AND (quantity - reserved_quantity) > 0
                            ORDER BY cell_id
                        """, (item['part_id'],))
                        stock_rows = cursor.fetchall()

                        for stock_row in stock_rows:
                            if remaining <= 0:
                                break

                            available_in_cell = int(float(stock_row['quantity'] or 0)) - int(float(stock_row['reserved_quantity'] or 0))
                            take_qty = min(remaining, available_in_cell)
                            if take_qty <= 0:
                                continue

                            cursor.execute(
                                "UPDATE stock SET quantity = quantity - %s WHERE part_id = %s AND cell_id = %s",
                                (take_qty, item['part_id'], stock_row['cell_id'])
                            )
                            remaining -= take_qty

                        if remaining > 0:
                            raise Exception(
                                f"Недостаточно запчасти '{item['part_name']}' для списания по ячейкам. "
                                f"Не хватило: {remaining}"
                            )

                    conn.commit()
                    QMessageBox.information(self, "Успех", f"Выдача {doc_number} оформлена")
                    self.clear_outgoing()
                    self.load_stock()
            except Exception as e:
                conn.rollback()
                QMessageBox.critical(self, "Ошибка", f"Ошибка при выдаче:\n{str(e)}")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Внешняя ошибка:\n{str(e)}")

    def clear_outgoing(self):
        self.tableOutgoingItems.setRowCount(0)
        self.lineEditOutDocNumber.clear()
        self.lineEditIssuedTo.clear()
        self.dateEditOutDocDate.setDate(QDate.currentDate())

    # ---------- Инвентаризация ----------
    def create_inventory(self):
        try:
            inv_number = self.lineEditInventoryNumber.text().strip()
            if not inv_number:
                QMessageBox.warning(self, "Ошибка", "Введите номер инвентаризации")
                return

            inv_date = self.dateEditInventoryDate.date().toPyDate()

            conn = connect_db()
            if not conn:
                return

            try:
                with conn.cursor() as cursor:
                    user_id = get_valid_user_id(cursor)
                    if not user_id:
                        QMessageBox.warning(
                            self,
                            "Ошибка",
                            "Не найден пользователь для создания инвентаризации. Проверьте таблицу users."
                        )
                        return

                    cursor.execute("""
                        SELECT COUNT(*) AS cnt
                        FROM stock s
                        JOIN parts p ON p.id = s.part_id
                        WHERE s.quantity > 0
                    """)
                    stock_count = cursor.fetchone()['cnt']
                    if stock_count == 0:
                        QMessageBox.warning(self, "Ошибка", "Нет остатков для инвентаризации")
                        return

                    sql_inventory = """
                        INSERT INTO inventory (inventory_date, user_id, status, notes)
                        VALUES (%s, %s, 'Черновик', %s)
                    """
                    cursor.execute(sql_inventory, (inv_date, user_id, inv_number))
                    inventory_id = cursor.lastrowid

                    # JOIN parts защищает от ошибки 1452, если в stock остались битые part_id.
                    sql_items = """
                        INSERT INTO inventory_items (inventory_id, part_id, expected_quantity, actual_quantity, difference)
                        SELECT %s, s.part_id, s.quantity, s.quantity, 0
                        FROM stock s
                        JOIN parts p ON p.id = s.part_id
                        WHERE s.quantity > 0
                    """
                    cursor.execute(sql_items, (inventory_id,))

                    conn.commit()
                    self.load_inventory_data(inventory_id)
                    QMessageBox.information(self, "Успех", f"Инвентаризация {inv_number} создана")
            except pymysql.err.IntegrityError as e:
                conn.rollback()
                QMessageBox.critical(
                    self,
                    "Ошибка",
                    "Ошибка внешнего ключа при создании инвентаризации.\n"
                    "Проверьте, что в таблицах users, parts и stock нет удаленных/несуществующих связей.\n\n"
                    f"Технически: {str(e)}"
                )
            except Exception as e:
                conn.rollback()
                QMessageBox.critical(self, "Ошибка", f"Ошибка при создании инвентаризации:\n{str(e)}")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Внешняя ошибка: {str(e)}")

    def load_inventory_data(self, inventory_id):
        conn = connect_db()
        if not conn:
            return
        try:
            with conn.cursor() as cursor:
                sql = """
                    SELECT ii.id, p.article, p.name,
                           ii.expected_quantity, ii.actual_quantity,
                           (ii.actual_quantity - ii.expected_quantity) as diff
                    FROM inventory_items ii
                    JOIN parts p ON ii.part_id = p.id
                    WHERE ii.inventory_id = %s
                """
                cursor.execute(sql, (inventory_id,))
                items = cursor.fetchall()
                self.tableInventory.setRowCount(len(items))
                self.tableInventory.setColumnCount(7)
                headers = ['Артикул', 'Запчасть', 'Ожидаемое', 'Фактическое', 'Разница', 'Статус', 'ID']
                self.tableInventory.setHorizontalHeaderLabels(headers)
                self.tableInventory.setColumnHidden(6, True)

                for i, item in enumerate(items):
                    self.tableInventory.setItem(i, 0, QTableWidgetItem(item['article']))
                    self.tableInventory.setItem(i, 1, QTableWidgetItem(item['name']))
                    self.tableInventory.setItem(i, 2, QTableWidgetItem(str(item['expected_quantity'])))
                    actual_edit = QSpinBox()
                    actual_edit.setRange(0, 100000)
                    actual_edit.setValue(item['actual_quantity'])
                    actual_edit.valueChanged.connect(lambda val, row=i: self.update_inventory_diff(row, val))
                    self.tableInventory.setCellWidget(i, 3, actual_edit)
                    self.tableInventory.setItem(i, 4, QTableWidgetItem(str(item['diff'])))
                    self.tableInventory.setItem(i, 5, QTableWidgetItem("Не обработано"))
                    self.tableInventory.setItem(i, 6, QTableWidgetItem(str(item['id'])))

                self._resize_table_to_contents(
                    self.tableInventory,
                    stretch_columns=(1,),
                    widths={0: 140, 2: 115, 3: 115, 4: 95, 5: 150, 6: 70}
                )
                self.tableInventory.setColumnHidden(6, True)
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Ошибка загрузки инвентаризации: {str(e)}")

    def update_inventory_diff(self, row, actual_val):
        expected_item = self.tableInventory.item(row, 2)
        if expected_item:
            expected = int(expected_item.text())
            diff = actual_val - expected
            self.tableInventory.setItem(row, 4, QTableWidgetItem(str(diff)))

    def complete_inventory(self):
        QMessageBox.information(self, "Информация", "Для применения корректировок нажмите 'Применить корректировки'")

    def cancel_inventory(self):
        reply = QMessageBox.question(self, "Подтверждение", "Отменить инвентаризацию? Данные будут потеряны",
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            self.tableInventory.setRowCount(0)
            QMessageBox.information(self, "Успех", "Инвентаризация отменена")

    def apply_inventory(self):
        conn = connect_db()
        if not conn:
            return
        try:
            with conn.cursor() as cursor:
                for row in range(self.tableInventory.rowCount()):
                    inv_item_id = int(self.tableInventory.item(row, 6).text())
                    actual_widget = self.tableInventory.cellWidget(row, 3)
                    actual = actual_widget.value() if actual_widget else 0
                    cursor.execute(
                        "UPDATE inventory_items SET actual_quantity = %s, difference = %s - expected_quantity WHERE id = %s",
                        (actual, actual, inv_item_id))
                    cursor.execute("SELECT part_id, expected_quantity FROM inventory_items WHERE id = %s",
                                   (inv_item_id,))
                    ii = cursor.fetchone()
                    if ii:
                        part_id = ii['part_id']
                        expected = ii['expected_quantity']
                        if actual != expected:
                            delta = actual - expected
                            cursor.execute("SELECT cell_id FROM stock WHERE part_id = %s LIMIT 1", (part_id,))
                            stock_row = cursor.fetchone()
                            if stock_row:
                                cursor.execute(
                                    "UPDATE stock SET quantity = quantity + %s WHERE part_id = %s AND cell_id = %s",
                                    (delta, part_id, stock_row['cell_id']))
                            else:
                                default_cell_id = get_default_cell_id(cursor)
                                cursor.execute(
                                    "INSERT INTO stock (part_id, cell_id, quantity, reserved_quantity) VALUES (%s, %s, %s, 0)",
                                    (part_id, default_cell_id, actual))
                conn.commit()
                QMessageBox.information(self, "Успех", "Корректировки применены")
                self.load_stock()
        except Exception as e:
            conn.rollback()
            QMessageBox.critical(self, "Ошибка", str(e))

    # ---------- Отчёты ----------
    def generate_report(self):
        report_type = self.comboBoxReportType.currentText()
        start_date = self.dateEditReportStart.date().toPyDate()
        end_date = self.dateEditReportEnd.date().toPyDate()
        if start_date > end_date:
            QMessageBox.warning(self, "Ошибка", "Дата начала позже окончания")
            return
        conn = connect_db()
        if not conn:
            return
        try:
            with conn.cursor() as cursor:
                if report_type == "Топ запчастей по выдаче":
                    sql = """
                        SELECT p.article, p.name, SUM(oi.quantity) as total_issued, COUNT(DISTINCT o.id) as issue_count
                        FROM outgoing_items oi
                        JOIN parts p ON oi.part_id = p.id
                        JOIN outgoing o ON oi.outgoing_id = o.id
                        WHERE o.outgoing_date BETWEEN %s AND %s
                        GROUP BY p.id
                        ORDER BY total_issued DESC
                        LIMIT 20
                    """
                    cursor.execute(sql, (start_date, end_date))
                    data = cursor.fetchall()
                    headers = ['Артикул', 'Наименование', 'Выдано всего', 'Кол-во выдач']
                    keys = ['article', 'name', 'total_issued', 'issue_count']
                    self.display_report(data, headers, keys)
                elif report_type == "Остатки ниже минимума":
                    sql = """
                        SELECT p.article, p.name, p.min_stock, SUM(s.quantity) as current_quantity,
                               (p.min_stock - SUM(s.quantity)) as deficit
                        FROM parts p
                        LEFT JOIN stock s ON p.id = s.part_id
                        GROUP BY p.id
                        HAVING current_quantity < p.min_stock
                        ORDER BY deficit DESC
                    """
                    cursor.execute(sql)
                    data = cursor.fetchall()
                    headers = ['Артикул', 'Наименование', 'Мин. остаток', 'Текущий остаток', 'Дефицит']
                    keys = ['article', 'name', 'min_stock', 'current_quantity', 'deficit']
                    self.display_report(data, headers, keys)
                elif report_type == "Движение за период":
                    sql = """
                        SELECT 'Приход' as operation_type, p.article, p.name,
                               ii.quantity, ii.price, (ii.quantity * ii.price) as total, i.incoming_date as doc_date
                        FROM incoming_items ii
                        JOIN parts p ON ii.part_id = p.id
                        JOIN incoming i ON ii.incoming_id = i.id
                        WHERE i.incoming_date BETWEEN %s AND %s
                        UNION ALL
                        SELECT 'Расход' as operation_type, p.article, p.name,
                               oi.quantity, oi.price, (oi.quantity * oi.price) as total, o.outgoing_date as doc_date
                        FROM outgoing_items oi
                        JOIN parts p ON oi.part_id = p.id
                        JOIN outgoing o ON oi.outgoing_id = o.id
                        WHERE o.outgoing_date BETWEEN %s AND %s
                        ORDER BY doc_date DESC
                        LIMIT 100
                    """
                    cursor.execute(sql, (start_date, end_date, start_date, end_date))
                    data = cursor.fetchall()
                    headers = ['Тип', 'Артикул', 'Наименование', 'Кол-во', 'Цена', 'Сумма', 'Дата']
                    keys = ['operation_type', 'article', 'name', 'quantity', 'price', 'total', 'doc_date']
                    self.display_report(data, headers, keys)
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Ошибка формирования отчета: {str(e)}")

    def display_report(self, data, headers, keys):
        self.tableViewReport.setRowCount(len(data))
        self.tableViewReport.setColumnCount(len(headers))
        self.tableViewReport.setHorizontalHeaderLabels(headers)
        for i, row in enumerate(data):
            for j, key in enumerate(keys):
                val = row.get(key, '')
                if key in ['total', 'price', 'deficit', 'current_quantity']:
                    try:
                        val = f"{float(val):.2f}"
                    except:
                        pass
                self.tableViewReport.setItem(i, j, QTableWidgetItem(str(val)))
        if headers:
            # В отчетах обычно самый длинный текст во втором столбце.
            self._resize_table_to_contents(self.tableViewReport, stretch_columns=(1,))

    def export_report(self):
        if self.tableViewReport.rowCount() == 0:
            QMessageBox.warning(self, "Ошибка", "Нет данных для экспорта")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить отчет", "", "CSV файлы (*.csv)")
        if path:
            try:
                with open(path, 'w', newline='', encoding='utf-8-sig') as f:
                    writer = csv.writer(f, delimiter=';')
                    headers = []
                    for i in range(self.tableViewReport.columnCount()):
                        header_item = self.tableViewReport.horizontalHeaderItem(i)
                        headers.append(header_item.text() if header_item else f"Column_{i}")
                    writer.writerow(headers)
                    for r in range(self.tableViewReport.rowCount()):
                        row_data = []
                        for c in range(self.tableViewReport.columnCount()):
                            item = self.tableViewReport.item(r, c)
                            row_data.append(item.text() if item else '')
                        writer.writerow(row_data)
                QMessageBox.information(self, "Успех", f"Отчет экспортирован в файл:\n{path}")
            except Exception as e:
                QMessageBox.critical(self, "Ошибка", f"Ошибка при экспорте: {str(e)}")

    def show_about(self):
        QMessageBox.about(self, "О программе",
                          "Автосервис 'ТВ' - Система учета запчастей\nВерсия 3.1\n"
                          "Доступ только для администратора и кладовщика\n\n"
                          f"Пользователь: {current_user.get('full_name', '')} ({current_user.get('role', current_user.get('role_name', ''))})")


def main():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    login = LoginDialog()
    if login.exec() == QDialog.DialogCode.Accepted:
        window = MainWindow()
        window.show()
        sys.exit(app.exec())
    else:
        sys.exit(0)


if __name__ == '__main__':
    main()
