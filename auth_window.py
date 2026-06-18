# auth.py
import sys
import MySQLdb
from PyQt6.QtWidgets import *
from PyQt6.QtCore import *

def get_connection():
    return MySQLdb.connect(
        host="localhost",
        user="root",
        passwd="root",
        db="autoservice_tv"
    )


app_style = """
QWidget {
    background-color: #F0F4FF;
    color: #1A2340;
    font-family: 'Segoe UI', sans-serif;
    font-size: 13px;
}
QMainWindow { background-color: #F0F4FF; }
QTabWidget::pane {
    border: 2px solid #C5D3F0;
    border-radius: 8px;
    background: #FFFFFF;
}
QTabBar::tab {
    background: #D6E2FF;
    color: #1A2340;
    padding: 8px 22px;
    margin-right: 3px;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    font-weight: 600;
    font-size: 13px;
}
QTabBar::tab:selected { background: #2563EB; color: #FFFFFF; }
QTabBar::tab:hover:!selected { background: #BFCFFF; }
QPushButton {
    background-color: #2563EB;
    color: #FFFFFF;
    border: none;
    border-radius: 6px;
    padding: 7px 18px;
    font-weight: 600;
    font-size: 13px;
    min-height: 32px;
}
QPushButton:hover { background-color: #1D4ED8; }
QPushButton:pressed { background-color: #1E40AF; }
QPushButton:disabled { background-color: #93C5FD; color: #EFF6FF; }
QLineEdit, QTextEdit, QTimeEdit, QDateEdit, QComboBox {
    background-color: #FFFFFF;
    border: 1.5px solid #BFDBFE;
    border-radius: 5px;
    padding: 5px 8px;
    color: #1A2340;
    selection-background-color: #2563EB;
}
QLineEdit:focus, QTextEdit:focus, QTimeEdit:focus,
QDateEdit:focus, QComboBox:focus { border-color: #2563EB; }
QLineEdit:disabled, QTextEdit:disabled, QTimeEdit:disabled,
QDateEdit:disabled, QComboBox:disabled {
    background-color: #E8EFFF; color: #94A3B8;
}
QComboBox::drop-down { border: none; width: 24px; }
QComboBox QAbstractItemView {
    background: #FFFFFF;
    border: 1.5px solid #BFDBFE;
    border-radius: 5px;
    selection-background-color: #2563EB;
    selection-color: #FFFFFF;
    padding: 2px;
}
QTableWidget {
    background-color: #FFFFFF;
    alternate-background-color: #EEF3FF;
    border: 1.5px solid #C5D3F0;
    border-radius: 7px;
    gridline-color: #DBEAFE;
    selection-background-color: #2563EB;
    selection-color: #FFFFFF;
}
QTableWidget::item { padding: 5px 8px; }
QHeaderView::section {
    background-color: #2563EB;
    color: #FFFFFF;
    padding: 7px 10px;
    border: none;
    font-weight: 700;
    font-size: 13px;
}
QHeaderView::section:first { border-top-left-radius: 6px; }
QHeaderView::section:last  { border-top-right-radius: 6px; }
QCalendarWidget QWidget { background-color: #FFFFFF; }
QCalendarWidget QAbstractItemView {
    background-color: #FFFFFF;
    selection-background-color: #2563EB;
    selection-color: #FFFFFF;
}
QCalendarWidget QToolButton {
    background-color: #2563EB; color: #FFFFFF;
    border-radius: 4px; padding: 4px 8px; font-weight: 600;
}
QCalendarWidget QToolButton:hover { background-color: #1D4ED8; }
QCalendarWidget #qt_calendar_navigationbar {
    background-color: #1D4ED8; padding: 4px; border-radius: 6px;
}
QDialog { background-color: #F0F4FF; }
QCheckBox::indicator {
    width: 16px; height: 16px;
    border: 2px solid #2563EB;
    border-radius: 3px; background: #FFFFFF;
}
QCheckBox::indicator:checked { background-color: #2563EB; }
QScrollBar:vertical {
    background: #EEF3FF; width: 8px; border-radius: 4px;
}
QScrollBar::handle:vertical {
    background: #93C5FD; border-radius: 4px; min-height: 30px;
}
QScrollBar::handle:vertical:hover { background: #2563EB; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QLineEdit#search_edit {
    background-color: #FFFFFF;
    border: 1.5px solid #2563EB;
    border-radius: 16px;
    padding: 5px 14px;
}
QMessageBox { background-color: #F0F4FF; }
QMessageBox QPushButton { min-width: 80px; }
"""


class LoginDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Автосервис ТВ — Вход")
        self.setFixedSize(380, 300)
        self.setModal(True)
        self.user_info = None

        root = QVBoxLayout(self)
        root.setContentsMargins(40, 36, 40, 36)
        root.setSpacing(0)

        brand = QLabel("Автосервис ТВ")
        brand.setStyleSheet("color: #2563EB; font-size: 22px; font-weight: 800; letter-spacing: 1px;")
        brand.setAlignment(Qt.AlignmentFlag.AlignCenter)

        sub = QLabel("")
        sub.setStyleSheet("color: #64748B; font-size: 12px;")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)

        root.addWidget(brand)
        root.addWidget(sub)
        root.addSpacing(28)

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.username_edit = QLineEdit()
        self.username_edit.setPlaceholderText("Введите логин")
        self.username_edit.setFixedHeight(36)
        # Совместимость со старыми файлами, где поле называлось username_input
        self.username_input = self.username_edit

        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setPlaceholderText("Введите пароль")
        self.password_edit.setFixedHeight(36)
        self.password_edit.returnPressed.connect(self._do_login)
        # Совместимость со старыми файлами, где поле называлось password_input
        self.password_input = self.password_edit

        form.addRow("Логин:", self.username_edit)
        form.addRow("Пароль:", self.password_edit)
        root.addLayout(form)
        root.addSpacing(22)

        btn_row = QHBoxLayout()
        btn_cancel = QPushButton("Отмена")
        btn_cancel.setFixedHeight(38)
        btn_cancel.setStyleSheet("""
            QPushButton { background-color: #E2E8F0; color: #1A2340; border-radius: 6px;
                padding: 7px 18px; font-weight: 600; font-size: 13px; }
            QPushButton:hover { background-color: #CBD5E1; }
        """)
        btn_cancel.clicked.connect(self.reject)

        btn_login = QPushButton("Войти")
        btn_login.setFixedHeight(38)
        btn_login.clicked.connect(self._do_login)

        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_login)
        root.addLayout(btn_row)

        self.username_edit.setFocus()

    def _do_login(self):
        username = self.username_edit.text().strip()
        password = self.password_edit.text().strip()
        if not username or not password:
            QMessageBox.warning(self, "Ошибка", "Введите логин и пароль!")
            return
        try:
            conn = get_connection()
            cur = conn.cursor()
            cur.execute("""
                SELECT u.id, r.name, u.employee_id,
                       COALESCE(e.full_name, u.username)
                FROM users u
                JOIN roles r ON u.role_id = r.id
                LEFT JOIN employees e ON u.employee_id = e.id
                WHERE u.username = %s
                  AND u.password_hash = SHA2(%s, 256)
            """, (username, password))
            row = cur.fetchone()
            conn.close()

            if row:
                _, role, employee_id, full_name = row
                self.user_info = {
                    "username": username,
                    "role": role,
                    "role_name": role,  # <-- ДОБАВИТЬ ЭТУ СТРОКУ
                    "employee_id": employee_id,
                    "master_id": employee_id,
                    "full_name": full_name,
                }
                self.accept()
            else:
                QMessageBox.warning(self, "Ошибка входа", "Неверный логин или пароль!\nПроверьте данные для входа.")
                self.password_edit.clear()
                self.password_edit.setFocus()
        except Exception as e:
            QMessageBox.critical(self, "Ошибка подключения", str(e))


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(app_style)

    login = LoginDialog()
    if login.exec() != QDialog.DialogCode.Accepted:
        sys.exit(0)

    info = login.user_info
    if not info:
        QMessageBox.critical(None, "Ошибка входа", "Не удалось получить данные пользователя.")
        sys.exit(1)

    try:
        from main_container import ModuleContainer
        window = ModuleContainer(info)
    except Exception:
        # Резервный запуск, если контейнер недоступен: открываем модуль планирования.
        from main_zapis import HighAdminMainWindow
        window = HighAdminMainWindow(get_connection, user_info=info)

    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
