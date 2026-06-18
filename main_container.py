#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Единое приложение Автосервис ТВ

Основной файл запуска: main_container.py

Роли и доступ:
- admin       -> все модули
- manager     -> планирование записей + клиентская база
- master      -> планирование записей
- accountant  -> финансовый модуль
- storekeeper -> складской модуль
"""

import sys
import traceback

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QListWidget, QListWidgetItem, QStackedWidget, QLabel, QFrame,
    QMessageBox, QDialog, QPushButton
)
from PyQt6.QtCore import Qt, QSize, pyqtSignal


# ----------------------------------------------------------------------
# Авторизация
# ----------------------------------------------------------------------
try:
    from auth_window import get_connection, app_style, LoginDialog as AuthLoginDialog
    print("✓ Авторизация из auth_window.py загружена")
except ImportError as e:
    print(f"✗ Ошибка: файл auth_window.py не найден! {e}")
    get_connection = None
    app_style = ""
    AuthLoginDialog = None


# ----------------------------------------------------------------------
# Импорт модулей программы
# ----------------------------------------------------------------------
try:
    from main_sklad import MainWindow as StockMainWindow
    print("✓ Модуль склада загружен")
except ImportError as e:
    print(f"✗ Ошибка импорта модуля склада: {e}")
    StockMainWindow = None

try:
    from main_zapis import HighAdminMainWindow as PlanningWindow
    print("✓ Модуль планирования загружен")
except ImportError as e:
    print(f"✗ Ошибка импорта модуля планирования: {e}")
    PlanningWindow = None

try:
    from finance_window import MainWindow as FinanceMainWindow
    print("✓ Финансовый модуль загружен")
except ImportError as e:
    print(f"✗ Ошибка импорта финансового модуля: {e}")
    FinanceMainWindow = None

try:
    from main_client import AutoServiceApp as ClientMainWindow
    print("✓ Модуль клиентов загружен")
except ImportError as e:
    print(f"✗ Ошибка импорта модуля клиентов: {e}")
    ClientMainWindow = None


# ----------------------------------------------------------------------
# Настройки ролей
# ----------------------------------------------------------------------
MODULES = {
    "stock": {
        "title": "Складской учёт",
        "menu": "📦 Складской учёт",
        "loader_attr": "load_stock_module",
    },
    "planning": {
        "title": "Планирование записей",
        "menu": "📅 Планирование записей",
        "loader_attr": "load_planning_module",
    },
    "finance": {
        "title": "Финансовый учёт",
        "menu": "💰 Финансовый учёт",
        "loader_attr": "load_finance_module",
    },
    "clients": {
        "title": "Клиентская база",
        "menu": "👥 Клиентская база",
        "loader_attr": "load_client_module",
    },
}

ROLE_ACCESS = {
    "admin": ["stock", "planning", "finance", "clients"],
    "manager": ["planning", "clients"],
    "master": ["planning"],
    "accountant": ["finance", "stock"],
    "storekeeper": ["stock"],
}

ROLE_TITLES = {
    "admin": "Старший администратор системы",
    "manager": "Администратор приемки",
    "master": "Мастер-ремонтник",
    "accountant": "Бухгалтер",
    "storekeeper": "Кладовщик",
}


class SideBar(QListWidget):
    """Боковая панель навигации, строится только из разрешённых модулей."""

    module_changed = pyqtSignal(int)

    def __init__(self, allowed_modules, parent=None):
        super().__init__(parent)
        self.allowed_modules = allowed_modules
        self.setFixedWidth(260)
        self.setStyleSheet("""
            QListWidget {
                background-color: #1E293B;
                border: none;
                outline: none;
                color: #CBD5E1;
                font-size: 14px;
                font-weight: 500;
            }
            QListWidget::item {
                padding: 12px 20px;
                border-radius: 8px;
                margin: 4px 12px;
            }
            QListWidget::item:hover {
                background-color: #334155;
                color: white;
            }
            QListWidget::item:selected {
                background-color: #2563EB;
                color: white;
            }
        """)

        for module_key in allowed_modules:
            self.add_module(module_key)

        self.currentRowChanged.connect(self.on_selection_changed)

        if self.count() > 0:
            self.setCurrentRow(0)

    def add_module(self, module_key):
        module = MODULES[module_key]
        item = QListWidgetItem(module["menu"])
        item.setData(Qt.ItemDataRole.UserRole, module_key)
        item.setSizeHint(QSize(0, 48))
        self.addItem(item)

    def on_selection_changed(self, row):
        if row >= 0:
            self.module_changed.emit(row)


class HeaderWidget(QWidget):
    """Верхняя панель с информацией о пользователе и кнопкой выхода."""

    logout_signal = pyqtSignal()

    def __init__(self, user_info, parent=None):
        super().__init__(parent)
        self.user_info = user_info or {}
        self.setFixedHeight(60)
        self.setStyleSheet("""
            QWidget {
                background-color: #FFFFFF;
                border-bottom: 1px solid #E2E8F0;
            }
        """)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 0, 20, 0)

        title = QLabel("🏪 Автосервис «ТВ»")
        title.setStyleSheet("font-size: 18px; font-weight: 800; color: #2563EB;")
        layout.addWidget(title)

        layout.addStretch()

        role = self.user_info.get("role", "")
        name = self.user_info.get("full_name") or self.user_info.get("username") or "Пользователь"
        role_text = ROLE_TITLES.get(role, role or "Пользователь")

        user_label = QLabel(f"👤 {name}  ·  {role_text}")
        user_label.setStyleSheet("""
            color: #475569;
            font-size: 13px;
            font-weight: 500;
            padding: 6px 12px;
            background-color: #F1F5F9;
            border-radius: 20px;
        """)
        layout.addWidget(user_label)

        layout.addSpacing(16)

        logout_btn = QPushButton("🚪 Выход")
        logout_btn.setFixedHeight(34)
        logout_btn.setStyleSheet("""
            QPushButton {
                background-color: #EF4444;
                color: white;
                border: none;
                border-radius: 8px;
                padding: 6px 16px;
                font-size: 13px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #DC2626; }
            QPushButton:pressed { background-color: #B91C1C; }
        """)
        logout_btn.clicked.connect(self.logout_signal.emit)
        layout.addWidget(logout_btn)


class ModuleContainer(QMainWindow):
    """Главное окно-контейнер. Загружает только разрешённые для роли модули."""

    def __init__(self, user_info):
        super().__init__()
        self.user_info = user_info or {}
        self.role = self.user_info.get("role", "")
        self.allowed_modules = ROLE_ACCESS.get(self.role, [])
        self.loaded_widgets = {}

        if not self.allowed_modules:
            QMessageBox.critical(
                None,
                "Ошибка доступа",
                f"Для роли «{self.role}» не настроены права доступа."
            )
            raise PermissionError(f"Не настроены права доступа для роли: {self.role}")

        self.setWindowTitle("Автосервис ТВ - Единая система управления")
        self.setMinimumSize(1400, 800)

        if app_style:
            self.setStyleSheet(app_style)

        central = QWidget()
        self.setCentralWidget(central)

        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.sidebar = SideBar(self.allowed_modules)
        self.sidebar.module_changed.connect(self.switch_module)
        main_layout.addWidget(self.sidebar)

        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.VLine)
        separator.setStyleSheet("background-color: #CBD5E1;")
        separator.setFixedWidth(1)
        main_layout.addWidget(separator)

        right_area = QWidget()
        right_layout = QVBoxLayout(right_area)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        self.header = HeaderWidget(self.user_info)
        self.header.logout_signal.connect(self.logout)
        right_layout.addWidget(self.header)

        self.stack = QStackedWidget()
        self.stack.setStyleSheet("QStackedWidget { background-color: #F8FAFC; }")
        right_layout.addWidget(self.stack)

        main_layout.addWidget(right_area, stretch=1)

        self.load_allowed_modules()

        if self.stack.count() > 0:
            self.switch_module(0)

    def error_widget(self, text):
        label = QLabel(text)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setStyleSheet("""
            color: #DC2626;
            font-size: 14px;
            padding: 40px;
            background-color: #FEF2F2;
        """)
        return label

    def load_allowed_modules(self):
        """Загрузка только тех модулей, которые разрешены текущей роли."""
        for module_key in self.allowed_modules:
            module = MODULES[module_key]
            loader = getattr(self, module["loader_attr"])
            widget = loader()
            self.loaded_widgets[module_key] = widget
            self.stack.addWidget(widget)

    def load_stock_module(self):
        if StockMainWindow is None:
            return self.error_widget("❌ Модуль склада (main_sklad.py) не найден!")

        try:
            import main_sklad
            main_sklad.current_user = self.user_info

            widget = StockMainWindow()

            if hasattr(widget, "statusbar"):
                widget.statusbar.setVisible(False)
            if hasattr(widget, "menubar"):
                widget.menubar.setVisible(False)

            print("✓ Модуль склада добавлен в контейнер")
            return widget

        except Exception as e:
            traceback.print_exc()
            return self.error_widget(f"❌ Не удалось загрузить модуль склада:\n{e}")

    def load_planning_module(self):
        if PlanningWindow is None:
            return self.error_widget("❌ Модуль планирования (main_zapis.py) не найден!")

        try:
            widget = PlanningWindow(get_connection, self.user_info)

            # Если внутри модуля есть свой HeaderBar, скрываем его,
            # потому что внешний контейнер уже показывает пользователя.
            for child in widget.children():
                if child.__class__.__name__ == "HeaderBar":
                    child.setVisible(False)
                    break

            print("✓ Модуль планирования добавлен в контейнер")
            return widget

        except Exception as e:
            traceback.print_exc()
            return self.error_widget(f"❌ Не удалось загрузить модуль планирования:\n{e}")

    def load_finance_module(self):
        if FinanceMainWindow is None:
            return self.error_widget("❌ Финансовый модуль (finance_window.py) не найден!")

        try:
            role = self.user_info.get("role", "")
            full_name = self.user_info.get("full_name", "")
            widget = FinanceMainWindow(role, full_name)

            if hasattr(widget, "statusBar"):
                widget.statusBar().setVisible(False)

            print("✓ Финансовый модуль добавлен в контейнер")
            return widget

        except Exception as e:
            traceback.print_exc()
            return self.error_widget(f"❌ Не удалось загрузить финансовый модуль:\n{e}")

    def load_client_module(self):
        if ClientMainWindow is None:
            return self.error_widget("❌ Модуль клиентов (main_client.py) не найден!")

        try:
            widget = ClientMainWindow()

            # Если в клиентском модуле осталась вкладка авторизации, скрываем её.
            if hasattr(widget, "tabs"):
                for i in range(widget.tabs.count()):
                    tab_text = widget.tabs.tabText(i).lower()
                    if "вход" in tab_text or "авториза" in tab_text:
                        widget.tabs.setTabVisible(i, False)

                # Переключаемся на первую видимую вкладку.
                for i in range(widget.tabs.count()):
                    if widget.tabs.isTabVisible(i):
                        widget.tabs.setCurrentIndex(i)
                        break

            # Скрываем внутреннюю кнопку выхода из клиентского модуля.
            central = widget.centralWidget() if hasattr(widget, "centralWidget") else None
            if central:
                for child in central.findChildren(QPushButton):
                    if child.text().strip() == "Выйти из аккаунта":
                        child.setVisible(False)

            print("✓ Модуль клиентов добавлен в контейнер")
            return widget

        except Exception as e:
            traceback.print_exc()
            return self.error_widget(f"❌ Не удалось загрузить модуль клиентов:\n{e}")

    def switch_module(self, index):
        if index < 0 or index >= len(self.allowed_modules) or self.stack.count() <= index:
            return

        module_key = self.allowed_modules[index]
        module_name = MODULES[module_key]["title"]

        self.stack.setCurrentIndex(index)
        self.setWindowTitle(f"Автосервис ТВ - {module_name}")

        user_name = self.user_info.get("full_name") or self.user_info.get("username") or "Пользователь"
        self.statusBar().showMessage(f"Активен модуль: {module_name} | Пользователь: {user_name}")

        current_widget = self.stack.widget(index)
        self.refresh_module(module_key, current_widget)

    def refresh_module(self, module_key, widget):
        """Безопасное обновление данных при открытии модуля."""
        if widget is None:
            return

        refresh_methods = {
            "stock": ["load_stock", "load_parts"],
            "planning": ["load_calendar_data", "load_appointments"],
            "finance": ["load_invoices"],
            "clients": ["load_clients", "load_cars", "load_orders"],
        }

        for method_name in refresh_methods.get(module_key, []):
            method = getattr(widget, method_name, None)
            if callable(method):
                try:
                    method()
                except Exception as e:
                    print(f"Не удалось выполнить {method_name}: {e}")

    def logout(self):
        reply = QMessageBox.question(
            self,
            "Подтверждение выхода",
            "Вы уверены, что хотите выйти из системы?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )

        if reply != QMessageBox.StandardButton.Yes:
            return

        self.close()

        if AuthLoginDialog is None:
            sys.exit(0)

        login = AuthLoginDialog()
        if login.exec() == QDialog.DialogCode.Accepted:
            new_window = ModuleContainer(login.user_info)
            new_window.show()
            self._next = new_window
        else:
            sys.exit(0)


def main():
    app = QApplication(sys.argv)

    if app_style:
        app.setStyleSheet(app_style)

    if AuthLoginDialog is None:
        QMessageBox.critical(None, "Ошибка", "Файл auth_window.py не найден или содержит ошибку импорта!")
        sys.exit(1)

    # Авторизация запускается отдельным окном из auth_window.py
    login = AuthLoginDialog()
    if login.exec() != QDialog.DialogCode.Accepted:
        sys.exit(0)

    user_info = login.user_info

    if not user_info:
        QMessageBox.critical(None, "Ошибка входа", "Не удалось получить данные пользователя после авторизации.")
        sys.exit(1)

    role = user_info.get("role", "")

    # Мастеру вход запрещён
    if role == "master":
        QMessageBox.critical(
            None,
            "Доступ запрещён",
            "Для роли «Мастер-ремонтник» доступ в систему запрещён."
        )
        sys.exit(0)

    if role not in ROLE_ACCESS:
        QMessageBox.critical(None, "Доступ запрещён", f"Для роли «{role}» не настроен доступ к программе.")
        sys.exit(1)

    print(f"Пользователь: {user_info}")

    window = ModuleContainer(user_info)
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
