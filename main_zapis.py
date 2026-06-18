from PyQt6.QtWidgets import *
from PyQt6.QtCore import *
from PyQt6.QtGui import *
import MySQLdb
import re


# ====================== ШАПКА ======================
class HeaderBar(QWidget):
    def __init__(self, user_info: dict, sub_title="Старший администратор", parent=None):
        super().__init__(parent)
        self.setFixedHeight(46)
        self.setStyleSheet("background-color: white;")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 16, 0)


        layout.addSpacing(16)



# ====================== ДИАЛОГ ГРАФИКА ======================
class AddEditScheduleDialog(QDialog):
    def __init__(self, get_connection, schedule_data=None, parent=None):
        super().__init__(parent)
        self.get_connection = get_connection
        self.schedule_data = schedule_data
        self.setWindowTitle("Редактировать график" if schedule_data else "Добавить график")
        self.resize(520, 420)
        self.setModal(True)

        layout = QFormLayout(self)
        layout.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        layout.setSpacing(12)

        self.master_combo = QComboBox()
        self.date_edit = QDateEdit(QDate.currentDate())
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("dd.MM.yyyy")
        self.start_time = QTimeEdit(QTime(9, 0))
        self.end_time   = QTimeEdit(QTime(18, 0))
        self.start_time.setDisplayFormat("HH:mm")
        self.end_time.setDisplayFormat("HH:mm")
        self.is_working = QCheckBox("Рабочий день")
        self.is_working.setChecked(True)
        self.break_start = QTimeEdit(QTime(13, 0))
        self.break_end   = QTimeEdit(QTime(14, 0))
        self.break_start.setDisplayFormat("HH:mm")
        self.break_end.setDisplayFormat("HH:mm")

        self._load_masters()
        if schedule_data:
            self._load_existing()

        layout.addRow("Мастер *:", self.master_combo)
        layout.addRow("Дата *:", self.date_edit)
        layout.addRow("Начало работы:", self.start_time)
        layout.addRow("Конец работы:", self.end_time)
        layout.addRow("", self.is_working)
        layout.addRow("Перерыв с:", self.break_start)
        layout.addRow("Перерыв по:", self.break_end)

        btn_layout = QHBoxLayout()
        btn_save   = QPushButton("Сохранить")
        btn_cancel = QPushButton("Отмена")
        btn_cancel.setStyleSheet("QPushButton{background:#E2E8F0;color:#1A2340;}QPushButton:hover{background:#CBD5E1;}")
        btn_save.clicked.connect(self._save)
        btn_cancel.clicked.connect(self.reject)
        btn_layout.addStretch()
        btn_layout.addWidget(btn_save)
        btn_layout.addWidget(btn_cancel)
        layout.addRow(btn_layout)

        self.is_working.stateChanged.connect(self._toggle)
        self._toggle()

    def _load_masters(self):
        try:
            conn = self.get_connection()
            cur  = conn.cursor()
            cur.execute("SELECT id, full_name FROM employees WHERE is_active=1 ORDER BY full_name")
            self.master_combo.clear()
            for mid, name in cur.fetchall():
                self.master_combo.addItem(name, mid)
            if self.schedule_data and len(self.schedule_data) > 1:
                idx = self.master_combo.findData(self.schedule_data[1])
                if idx >= 0:
                    self.master_combo.setCurrentIndex(idx)
        finally:
            if 'conn' in locals(): conn.close()

    def _load_existing(self):
        try:
            self.date_edit.setDate(QDate.fromString(str(self.schedule_data[2]), "yyyy-MM-dd"))
            self.start_time.setTime(QTime.fromString(str(self.schedule_data[3]), "HH:mm:ss"))
            self.end_time.setTime(QTime.fromString(str(self.schedule_data[4]), "HH:mm:ss"))
            self.is_working.setChecked(bool(self.schedule_data[5]))
            if self.schedule_data[6]:
                self.break_start.setTime(QTime.fromString(str(self.schedule_data[6]), "HH:mm:ss"))
            if self.schedule_data[7]:
                self.break_end.setTime(QTime.fromString(str(self.schedule_data[7]), "HH:mm:ss"))
        except:
            pass

    def _toggle(self):
        enabled = self.is_working.isChecked()
        for w in (self.start_time, self.end_time, self.break_start, self.break_end):
            w.setEnabled(enabled)

    def _save(self):
        if not self.master_combo.currentData():
            QMessageBox.warning(self, "Ошибка", "Выберите мастера!")
            return
        if self.is_working.isChecked() and self.start_time.time() >= self.end_time.time():
            QMessageBox.warning(self, "Ошибка", "Время окончания должно быть позже начала!")
            return
        conn = None
        try:
            conn = self.get_connection()
            cur  = conn.cursor()
            date_str  = self.date_edit.date().toString("yyyy-MM-dd")
            w = self.is_working.isChecked()
            start = self.start_time.time().toString("HH:mm:ss") if w else None
            end   = self.end_time.time().toString("HH:mm:ss")   if w else None
            bs    = self.break_start.time().toString("HH:mm:ss") if w else None
            be    = self.break_end.time().toString("HH:mm:ss")   if w else None
            #Редактрование существующей записи
            if self.schedule_data:
                cur.execute("""
                    UPDATE master_schedules SET master_id=%s, work_date=%s, start_time=%s,
                    end_time=%s, is_working_day=%s, break_start=%s, break_end=%s
                    WHERE id=%s
                """, (self.master_combo.currentData(), date_str, start, end, int(w), bs, be, self.schedule_data[0]))
            else:
                cur.execute("""
                    INSERT INTO master_schedules
                    (master_id, work_date, start_time, end_time, is_working_day, break_start, break_end)
                    VALUES (%s,%s,%s,%s,%s,%s,%s)
                """, (self.master_combo.currentData(), date_str, start, end, int(w), bs, be))
            conn.commit()
            QMessageBox.information(self, "Успех", "График сохранён!")
            self.accept()
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", str(e))
        finally:
            if conn: conn.close()


# ====================== ДИАЛОГ РЕДАКТИРОВАНИЯ ЗАПИСИ ======================
class EditAppointmentDialog(QDialog):
    def __init__(self, get_connection, id, parent=None):
        super().__init__(parent)
        self.get_connection = get_connection
        self.id = id
        self.setWindowTitle("Редактировать запись")
        self.resize(660, 520)
        self.setModal(True)

        layout = QFormLayout(self)
        layout.setSpacing(10)
        layout.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.date_edit    = QDateEdit(); self.date_edit.setCalendarPopup(True)
        self.start_time   = QTimeEdit(); self.start_time.setDisplayFormat("HH:mm")
        self.end_time     = QTimeEdit(); self.end_time.setDisplayFormat("HH:mm")
        self.master_combo = QComboBox()
        self.status_combo = QComboBox()
        self.status_combo.addItems(["В ожидании", "Выполняется", "Выполнено", "Отменено"])
        self.notes_edit   = QTextEdit(); self.notes_edit.setMaximumHeight(120)

        self._load_data()
        self._load_masters()

        layout.addRow("Дата:", self.date_edit)
        layout.addRow("Начало:", self.start_time)
        layout.addRow("Окончание:", self.end_time)
        layout.addRow("Мастер:", self.master_combo)
        layout.addRow("Статус:", self.status_combo)
        layout.addRow("Примечание:", self.notes_edit)

        btn_layout = QHBoxLayout()
        btn_save   = QPushButton("Сохранить изменения")
        btn_cancel = QPushButton("Отмена")
        btn_cancel.setStyleSheet("QPushButton{background:#E2E8F0;color:#1A2340;}QPushButton:hover{background:#CBD5E1;}")
        btn_save.clicked.connect(self._save)
        btn_cancel.clicked.connect(self.reject)
        btn_layout.addStretch()
        btn_layout.addWidget(btn_save)
        btn_layout.addWidget(btn_cancel)
        layout.addRow(btn_layout)

    def _load_data(self):
        conn = self.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("""
                SELECT appointment_date, start_time, end_time, master_id, status, notes
                FROM appointments WHERE id = %s
            """, (self.id,))
            data = cur.fetchone()
            if data:
                self.date_edit.setDate(QDate.fromString(str(data[0]), "yyyy-MM-dd"))
                self.start_time.setTime(QTime.fromString(str(data[1]), "HH:mm:ss"))
                self.end_time.setTime(QTime.fromString(str(data[2]), "HH:mm:ss"))
                self.status_combo.setCurrentText(data[4] or "В ожидании")
                self.notes_edit.setPlainText(data[5] or "")
        finally:
            conn.close()

    def _load_masters(self):
        conn = self.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT id, full_name FROM employees WHERE is_active=1 ORDER BY full_name")
            for mid, name in cur.fetchall():
                self.master_combo.addItem(name, mid)
        finally:
            conn.close()

    def _save(self):
        conn = None
        try:
            conn = self.get_connection()
            cur  = conn.cursor()
            cur.execute("""
                UPDATE appointments
                SET appointment_date=%s, start_time=%s, end_time=%s,
                    master_id=%s, status=%s, notes=%s
                WHERE id=%s
            """, (
                self.date_edit.date().toString("yyyy-MM-dd"),
                self.start_time.time().toString("HH:mm:ss"),
                self.end_time.time().toString("HH:mm:ss"),
                self.master_combo.currentData(),
                self.status_combo.currentText(),
                self.notes_edit.toPlainText().strip(),
                self.id
            ))
            conn.commit()
            QMessageBox.information(self, "Успех", "Запись обновлена!")
            self.accept()
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", str(e))
        finally:
            if conn: conn.close()


# ====================== ДИАЛОГ НОВОЙ ЗАПИСИ ======================
class AddAppointmentDialog(QDialog):
    def __init__(self, get_connection, parent=None):
        super().__init__(parent)
        self.get_connection = get_connection
        self.setWindowTitle("Новая запись в сервис")
        self.resize(720, 760)

        layout = QFormLayout(self)
        layout.setSpacing(10)
        layout.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.date_edit = QDateEdit(QDate.currentDate()); self.date_edit.setCalendarPopup(True)
        self.start_time = QTimeEdit(QTime(9, 0));  self.start_time.setDisplayFormat("HH:mm")
        self.end_time   = QTimeEdit(QTime(10, 0)); self.end_time.setDisplayFormat("HH:mm")

        self.client_combo = QComboBox()
        self.is_new_client = QCheckBox("Новый клиент")
        self.new_client_box = QGroupBox("Данные нового клиента")
        client_form = QFormLayout(self.new_client_box)
        self.new_client_fullname = QLineEdit(); self.new_client_fullname.setPlaceholderText("Фамилия Имя Отчество")
        self.new_client_phone = QLineEdit(); self.new_client_phone.setPlaceholderText("+79161234567")
        self.new_client_email = QLineEdit(); self.new_client_email.setPlaceholderText("client@mail.ru")
        client_form.addRow("ФИО *:", self.new_client_fullname)
        client_form.addRow("Телефон *:", self.new_client_phone)
        client_form.addRow("Email:", self.new_client_email)

        self.vehicle_combo = QComboBox()
        self.is_new_vehicle = QCheckBox("Новый автомобиль")
        self.new_vehicle_box = QGroupBox("Данные нового автомобиля")
        vehicle_form = QFormLayout(self.new_vehicle_box)
        self.new_vehicle_brand  = QLineEdit(); self.new_vehicle_brand.setPlaceholderText("Например: Toyota")
        self.new_vehicle_model  = QLineEdit(); self.new_vehicle_model.setPlaceholderText("Например: Camry")
        self.new_vehicle_number = QLineEdit(); self.new_vehicle_number.setPlaceholderText("А123ВС777")
        vehicle_form.addRow("Марка *:", self.new_vehicle_brand)
        vehicle_form.addRow("Модель *:", self.new_vehicle_model)
        vehicle_form.addRow("Гос. номер:", self.new_vehicle_number)

        self.master_combo = QComboBox()
        self.notes_edit = QTextEdit()
        self.notes_edit.setPlaceholderText("Опишите работы...")
        self.notes_edit.setMaximumHeight(100)

        self.is_new_client.stateChanged.connect(self.toggle_new_mode)
        self.is_new_vehicle.stateChanged.connect(self.toggle_new_mode)
        self._load_combos()

        layout.addRow("Дата *:", self.date_edit)
        layout.addRow("Начало *:", self.start_time)
        layout.addRow("Окончание *:", self.end_time)
        layout.addRow("Клиент из базы:", self.client_combo)
        layout.addRow("", self.is_new_client)
        layout.addRow("", self.new_client_box)
        layout.addRow("Автомобиль из базы:", self.vehicle_combo)
        layout.addRow("", self.is_new_vehicle)
        layout.addRow("", self.new_vehicle_box)
        layout.addRow("Мастер *:", self.master_combo)
        layout.addRow("Примечание:", self.notes_edit)

        btns = QHBoxLayout()
        btn_save   = QPushButton("Создать запись")
        btn_cancel = QPushButton("Отмена")
        btn_cancel.setStyleSheet("QPushButton{background:#E2E8F0;color:#1A2340;}QPushButton:hover{background:#CBD5E1;}")
        btn_save.clicked.connect(self._save)
        btn_cancel.clicked.connect(self.reject)
        btns.addStretch(); btns.addWidget(btn_save); btns.addWidget(btn_cancel)
        layout.addRow(btns)

        self.toggle_new_mode()

    @staticmethod
    def _valid_phone(phone):
        return bool(re.fullmatch(r"(\+7|8)\d{10}", phone.strip()))

    @staticmethod
    def _valid_email(email):
        if not email.strip():
            return True
        return bool(re.fullmatch(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", email.strip()))

    def toggle_new_mode(self):
        is_new_client = self.is_new_client.isChecked()
        self.client_combo.setEnabled(not is_new_client)
        self.new_client_box.setVisible(is_new_client)
        if is_new_client:
            self.is_new_vehicle.setChecked(True)
            self.is_new_vehicle.setEnabled(False)
        else:
            self.is_new_vehicle.setEnabled(True)
        is_new_vehicle = self.is_new_vehicle.isChecked()
        self.vehicle_combo.setEnabled(not is_new_vehicle)
        self.new_vehicle_box.setVisible(is_new_vehicle)

    def _load_combos(self):
        conn = self.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT id, full_name FROM clients ORDER BY full_name")
            for cid, name in cur.fetchall():
                self.client_combo.addItem(name, cid)
            cur.execute("""
                SELECT v.id,
                       CONCAT(c.full_name, ' — ', v.brand, ' ', v.model, ' ', COALESCE(v.plate_number,''))
                FROM cars v JOIN clients c ON v.client_id = c.id
                ORDER BY c.full_name, v.brand, v.model
            """)
            for vid, text in cur.fetchall():
                self.vehicle_combo.addItem(text, vid)
            cur.execute("""
                SELECT e.id, e.full_name
                FROM employees e
                LEFT JOIN users u ON u.employee_id = e.id
                LEFT JOIN roles r ON r.id = u.role_id
                WHERE e.is_active=1 AND (r.name='master' OR r.name IS NULL)
                ORDER BY e.full_name
            """)
            for mid, name in cur.fetchall():
                self.master_combo.addItem(name, mid)
        finally:
            conn.close()

    def _validate_new_client(self):
        fio = self.new_client_fullname.text().strip()
        phone = self.new_client_phone.text().strip()
        email = self.new_client_email.text().strip()
        if len(fio) < 5:
            QMessageBox.warning(self, "Ошибка", "Введите корректное ФИО клиента."); return False
        if not self._valid_phone(phone):
            QMessageBox.warning(self, "Ошибка", "Телефон должен быть в формате +7XXXXXXXXXX или 8XXXXXXXXXX."); return False
        if not self._valid_email(email):
            QMessageBox.warning(self, "Ошибка", "Введите корректный email или оставьте поле пустым."); return False
        return True

    def _validate_new_vehicle(self):
        brand = self.new_vehicle_brand.text().strip()
        model = self.new_vehicle_model.text().strip()
        plate = self.new_vehicle_number.text().strip()
        if len(brand) < 2:
            QMessageBox.warning(self, "Ошибка", "Укажите марку автомобиля."); return False
        if len(model) < 1:
            QMessageBox.warning(self, "Ошибка", "Укажите модель автомобиля."); return False
        if plate and len(plate) > 20:
            QMessageBox.warning(self, "Ошибка", "Гос. номер слишком длинный."); return False
        return True

    def _create_client(self):
        conn = self.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("INSERT INTO clients (full_name, phone, email) VALUES (%s,%s,%s)",
                        (self.new_client_fullname.text().strip(),
                         self.new_client_phone.text().strip(),
                         self.new_client_email.text().strip() or None))
            conn.commit(); return cur.lastrowid
        finally:
            conn.close()

    def _create_vehicle(self, client_id):
        conn = self.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("INSERT INTO cars (client_id, brand, model, plate_number) VALUES (%s,%s,%s,%s)",
                        (client_id, self.new_vehicle_brand.text().strip(),
                         self.new_vehicle_model.text().strip(),
                         self.new_vehicle_number.text().strip() or None))
            conn.commit(); return cur.lastrowid
        finally:
            conn.close()

    def _check_availability(self, master_id, date_str, start_str, end_str):
        conn = None
        try:
            conn = self.get_connection()
            cur  = conn.cursor()
            cur.execute("SELECT is_working_day, start_time, end_time FROM master_schedules WHERE master_id=%s AND work_date=%s",
                        (master_id, date_str))
            sched = cur.fetchone()
            name  = self.master_combo.currentText()
            if not sched:
                QMessageBox.warning(self, "Недоступно", f"У мастера {name} нет графика на {date_str}!"); return False
            if not sched[0]:
                QMessageBox.warning(self, "Недоступно", f"У мастера {name} {date_str} — выходной!"); return False

            def to_seconds(t):
                if hasattr(t, 'seconds'):
                    return t.seconds
                h, m, s = str(t).split(':')
                return int(h) * 3600 + int(m) * 60 + int(s)

            ws = to_seconds(sched[1]); we = to_seconds(sched[2])
            ss = to_seconds(start_str); se = to_seconds(end_str)
            def fmt(sec): return f"{sec//3600:02}:{(sec%3600)//60:02}"
            if ss < ws or se > we:
                QMessageBox.warning(self, "Ошибка", f"Мастер работает с {fmt(ws)} до {fmt(we)}!"); return False
            cur.execute("""
                SELECT COUNT(*) FROM appointments
                WHERE master_id=%s AND appointment_date=%s AND status!='Отменено'
                AND ((start_time<%s AND end_time>%s) OR (start_time<%s AND end_time>%s)
                     OR (start_time>=%s AND start_time<%s))
            """, (master_id, date_str, end_str, start_str, start_str, end_str, start_str, end_str))
            if cur.fetchone()[0] > 0:
                QMessageBox.warning(self, "Конфликт", "Время уже занято!"); return False
            return True
        finally:
            if conn: conn.close()

    def _save(self):
        try:
            if not self.master_combo.currentData():
                QMessageBox.warning(self, "Ошибка", "Выберите мастера!"); return
            if self.start_time.time() >= self.end_time.time():
                QMessageBox.warning(self, "Ошибка", "Время окончания должно быть позже начала!"); return

            if self.is_new_client.isChecked():
                if not self._validate_new_client() or not self._validate_new_vehicle():
                    return
                client_id = self._create_client()
                car_id = self._create_vehicle(client_id)
            else:
                client_id = self.client_combo.currentData()
                if not client_id:
                    QMessageBox.warning(self, "Ошибка", "Выберите клиента!"); return
                if self.is_new_vehicle.isChecked():
                    if not self._validate_new_vehicle():
                        return
                    car_id = self._create_vehicle(client_id)
                else:
                    car_id = self.vehicle_combo.currentData()
                    if not car_id:
                        QMessageBox.warning(self, "Ошибка", "Выберите автомобиль!"); return

            date_str  = self.date_edit.date().toString("yyyy-MM-dd")
            start_str = self.start_time.time().toString("HH:mm:ss")
            end_str   = self.end_time.time().toString("HH:mm:ss")
            master_id = self.master_combo.currentData()
            if not self._check_availability(master_id, date_str, start_str, end_str):
                return

            conn = self.get_connection()
            try:
                cur = conn.cursor()
                cur.execute("""
                    INSERT INTO appointments
                    (client_id, car_id, master_id, appointment_date, start_time, end_time, status, notes)
                    VALUES (%s,%s,%s,%s,%s,%s,'В ожидании',%s)
                """, (client_id, car_id, master_id, date_str, start_str, end_str,
                      self.notes_edit.toPlainText().strip() or None))
                conn.commit()
                QMessageBox.information(self, "Успех", "Запись создана!")
                self.accept()
            finally:
                conn.close()
        except MySQLdb.IntegrityError as e:
            QMessageBox.warning(self, "Ошибка БД", "Проверьте уникальность телефона клиента или гос. номера автомобиля.\n\n" + str(e))
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", str(e))


# ====================== ДИАЛОГ ЗАКАЗ-НАРЯДА ======================
class OrderWorkDialog(QDialog):
    def __init__(self, get_connection, appointment_id, parent=None):
        super().__init__(parent)
        self.get_connection = get_connection
        self.appointment_id = appointment_id
        self.setWindowTitle("Заказ-наряд")
        self.resize(820, 650)

        root = QVBoxLayout(self)
        self.info_label = QLabel("Загрузка...")
        self.info_label.setStyleSheet("font-weight:600;color:#1A2340;")
        root.addWidget(self.info_label)

        self.description_edit = QTextEdit()
        self.description_edit.setMaximumHeight(80)
        self.description_edit.setPlaceholderText("Описание работ по заказ-наряду")
        root.addWidget(self.description_edit)

        root.addWidget(QLabel("Выберите спект проделанных услуг из БД:"))
        self.services_table = QTableWidget()
        self.services_table.setColumnCount(5)
        self.services_table.setHorizontalHeaderLabels(["Выбрать", "ID", "Услуга", "Цена", "Кол-во"])
        self.services_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.services_table.setColumnWidth(0, 80)
        self.services_table.setColumnWidth(1, 60)
        self.services_table.setColumnWidth(3, 100)
        self.services_table.setColumnWidth(4, 90)
        root.addWidget(self.services_table, 1)

        self.total_label = QLabel("Итого: 0,00 руб.")
        self.total_label.setStyleSheet("font-size:15px;font-weight:700;color:#2563EB;")
        root.addWidget(self.total_label)

        btns = QHBoxLayout()
        btn_save = QPushButton("Сохранить заказ-наряд")
        btn_cancel = QPushButton("Отмена")
        btn_save.clicked.connect(self._save)
        btn_cancel.clicked.connect(self.reject)
        btns.addStretch(); btns.addWidget(btn_save); btns.addWidget(btn_cancel)
        root.addLayout(btns)

        self._load_data()

    def _money(self, value):
        try:
            return f"{float(value):,.2f}".replace(',', ' ').replace('.', ',')
        except Exception:
            return "0,00"

    def _load_data(self):
        conn = self.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("""
                SELECT a.client_id, a.car_id, a.master_id, COALESCE(a.notes,''),
                       COALESCE(c.full_name,'—'), CONCAT(v.brand,' ',v.model,' ',COALESCE(v.plate_number,'')),
                       COALESCE(m.full_name,'—'), o.id, COALESCE(o.description,''), COALESCE(o.order_number,'')
                FROM appointments a
                LEFT JOIN clients c ON c.id=a.client_id
                LEFT JOIN cars v ON v.id=a.car_id
                LEFT JOIN employees m ON m.id=a.master_id
                LEFT JOIN orders o ON o.appointment_id=a.id
                WHERE a.id=%s
            """, (self.appointment_id,))
            data = cur.fetchone()
            if not data:
                QMessageBox.warning(self, "Ошибка", "Запись не найдена!"); self.reject(); return
            self.client_id, self.car_id, self.master_id = data[0], data[1], data[2]
            self.order_id = data[7]
            self.info_label.setText(f"Запись №{self.appointment_id} · Клиент: {data[4]} · Авто: {data[5]} · Мастер: {data[6]}")
            self.description_edit.setPlainText(data[8] or data[3] or "")

            selected = {}
            if self.order_id:
                cur.execute("SELECT service_id, quantity, price FROM order_services WHERE order_id=%s", (self.order_id,))
                selected = {sid: (qty, price) for sid, qty, price in cur.fetchall()}

            cur.execute("SELECT id, name, price FROM services ORDER BY name")
            rows = cur.fetchall()
            self.services_table.setRowCount(0)
            for i, (sid, name, price) in enumerate(rows):
                self.services_table.insertRow(i)
                chk = QTableWidgetItem()
                chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                chk.setCheckState(Qt.CheckState.Checked if sid in selected else Qt.CheckState.Unchecked)
                self.services_table.setItem(i, 0, chk)
                self.services_table.setItem(i, 1, QTableWidgetItem(str(sid)))
                self.services_table.setItem(i, 2, QTableWidgetItem(str(name)))
                self.services_table.setItem(i, 3, QTableWidgetItem(str(price)))
                spin = QSpinBox(); spin.setMinimum(1); spin.setMaximum(999)
                if sid in selected: spin.setValue(int(selected[sid][0]))
                spin.valueChanged.connect(self._recalc_total)
                self.services_table.setCellWidget(i, 4, spin)
            self.services_table.itemChanged.connect(self._recalc_total)
            self._recalc_total()
        finally:
            conn.close()

    def _selected_services(self):
        result = []
        for row in range(self.services_table.rowCount()):
            item = self.services_table.item(row, 0)
            if item and item.checkState() == Qt.CheckState.Checked:
                sid = int(self.services_table.item(row, 1).text())
                name = self.services_table.item(row, 2).text()
                price = float(str(self.services_table.item(row, 3).text()).replace(',', '.'))
                qty = self.services_table.cellWidget(row, 4).value()
                result.append((sid, name, qty, price))
        return result

    def _recalc_total(self):
        total = sum(qty * price for _, _, qty, price in self._selected_services())
        self.total_label.setText(f"Итого: {self._money(total)} руб.")

    def _save(self):
        services = self._selected_services()
        if not services:
            QMessageBox.warning(self, "Ошибка", "Выберите хотя бы одну услугу."); return
        desc = self.description_edit.toPlainText().strip()
        if not desc:
            QMessageBox.warning(self, "Ошибка", "Заполните описание работ."); return
        total = sum(qty * price for _, _, qty, price in services)
        conn = self.get_connection()
        try:
            cur = conn.cursor()
            if self.order_id:
                cur.execute("""
                    UPDATE orders SET client_id=%s, car_id=%s, master_id=%s,
                        description=%s, total_amount=%s, status='В работе'
                    WHERE id=%s
                """, (self.client_id, self.car_id, self.master_id, desc, total, self.order_id))
                cur.execute("DELETE FROM order_services WHERE order_id=%s", (self.order_id,))
                order_id = self.order_id
            else:
                cur.execute("SELECT COALESCE(MAX(id),0)+1 FROM orders")
                next_id = int(cur.fetchone()[0])
                order_number = f"ЗН-{1000 + next_id}"
                cur.execute("""
                    INSERT INTO orders (appointment_id, client_id, car_id, master_id, order_number, status, description, total_amount)
                    VALUES (%s,%s,%s,%s,%s,'В работе',%s,%s)
                """, (self.appointment_id, self.client_id, self.car_id, self.master_id, order_number, desc, total))
                order_id = cur.lastrowid
            for sid, _, qty, price in services:
                cur.execute("INSERT INTO order_services (order_id, service_id, quantity, price) VALUES (%s,%s,%s,%s)",
                            (order_id, sid, qty, price))
            conn.commit()
            QMessageBox.information(self, "Успех", "Заказ-наряд сохранён!")
            self.accept()
        except Exception as e:
            conn.rollback()
            QMessageBox.critical(self, "Ошибка", str(e))
        finally:
            conn.close()

# ====================== ДИАЛОГ ПОЛЬЗОВАТЕЛЯ ======================
class AddEditUserDialog(QDialog):
    def __init__(self, get_connection, user_data=None, parent=None):
        super().__init__(parent)
        self.get_connection = get_connection
        self.user_data = user_data
        self.is_edit   = user_data is not None
        self.setWindowTitle("Редактировать пользователя" if self.is_edit else "Новый пользователь")
        self.setModal(True)
        self.resize(440, 400)

        form = QFormLayout(self)
        form.setSpacing(12)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.username_edit = QLineEdit(); self.username_edit.setPlaceholderText("Уникальный логин")
        form.addRow("Логин *:", self.username_edit)

        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setPlaceholderText("Оставьте пустым, чтобы не менять" if self.is_edit else "Придумайте пароль")
        form.addRow("Пароль:" if self.is_edit else "Пароль *:", self.password_edit)

        self.role_combo = QComboBox()
        self.role_combo.addItems(["admin", "manager", "master", "accountant", "storekeeper"])
        form.addRow("Роль *:", self.role_combo)

        sep = QLabel("Данные сотрудника")
        sep.setStyleSheet("color: #2563EB; font-weight: bold; margin-top: 6px;")
        form.addRow(sep)

        self.fullname_edit = QLineEdit(); self.fullname_edit.setPlaceholderText("Фамилия Имя Отчество")
        self.spec_edit     = QLineEdit(); self.spec_edit.setPlaceholderText("Двигатель, электрика, кузов...")
        self.phone_edit    = QLineEdit(); self.phone_edit.setPlaceholderText("+7...")
        self.email_edit    = QLineEdit()

        form.addRow("ФИО *:", self.fullname_edit)
        form.addRow("Специализация:", self.spec_edit)
        form.addRow("Телефон:", self.phone_edit)
        form.addRow("Email:", self.email_edit)

        btn_layout = QHBoxLayout()
        btn_save   = QPushButton("Сохранить")
        btn_cancel = QPushButton("Отмена")
        btn_cancel.setStyleSheet("QPushButton{background:#E2E8F0;color:#1A2340;}QPushButton:hover{background:#CBD5E1;}")
        btn_save.clicked.connect(self._save)
        btn_cancel.clicked.connect(self.reject)
        btn_layout.addStretch(); btn_layout.addWidget(btn_save); btn_layout.addWidget(btn_cancel)
        form.addRow(btn_layout)

        if self.is_edit:
            self._load_data()

    def _load_data(self):
        try:
            conn = self.get_connection()
            cur  = conn.cursor()
            cur.execute("""
                SELECT u.username, r.name, u.employee_id
                FROM users u
                JOIN roles r ON u.role_id = r.id
                WHERE u.id=%s
            """, (self.user_data[0],))
            row = cur.fetchone()
            if not row: return
            self.username_edit.setText(row[0])
            self.role_combo.setCurrentText(row[1] or "manager")
            if row[2]:
                cur.execute("SELECT full_name, specialization, phone, email FROM employees WHERE id=%s", (row[2],))
                m = cur.fetchone()
                if m:
                    self.fullname_edit.setText(m[0] or "")
                    self.spec_edit.setText(m[1]    or "")
                    self.phone_edit.setText(m[2]   or "")
                    self.email_edit.setText(m[3]   or "")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", str(e))
        finally:
            if 'conn' in locals(): conn.close()

    def _save(self):
        if not self.username_edit.text().strip():
            QMessageBox.warning(self, "Ошибка", "Введите логин!"); return
        if not self.is_edit and not self.password_edit.text().strip():
            QMessageBox.warning(self, "Ошибка", "Введите пароль!"); return
        if not self.fullname_edit.text().strip():
            QMessageBox.warning(self, "Ошибка", "Введите ФИО сотрудника!"); return
        phone_val = self.phone_edit.text().strip()
        email_val = self.email_edit.text().strip()
        if phone_val and not re.fullmatch(r"(\+7|8)\d{10}", phone_val):
            QMessageBox.warning(self, "Ошибка", "Телефон сотрудника должен быть в формате +7XXXXXXXXXX или 8XXXXXXXXXX."); return
        if email_val and not re.fullmatch(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", email_val):
            QMessageBox.warning(self, "Ошибка", "Введите корректный email сотрудника."); return

        conn = None
        try:
            conn = self.get_connection()
            cur  = conn.cursor()
            username  = self.username_edit.text().strip()
            role      = self.role_combo.currentText()
            password  = self.password_edit.text().strip()
            full_name = self.fullname_edit.text().strip()
            spec      = self.spec_edit.text().strip()  or None
            phone     = self.phone_edit.text().strip()  or None
            email     = self.email_edit.text().strip()  or None

            if self.is_edit:
                id   = self.user_data[0]
                master_id = self.user_data[3]
                if master_id:
                    cur.execute("UPDATE employees SET full_name=%s, specialization=%s, phone=%s, email=%s WHERE id=%s",
                                (full_name, spec, phone, email, master_id))
                else:
                    cur.execute("INSERT INTO employees (full_name, specialization, phone, email) VALUES (%s,%s,%s,%s)",
                                (full_name, spec, phone, email))
                    master_id = cur.lastrowid
                if password:
                    cur.execute("UPDATE users SET username=%s, password_hash=SHA2(%s,256), role_id=(SELECT id FROM roles WHERE name=%s), employee_id=%s WHERE id=%s",
                                (username, password, role, master_id, id))
                else:
                    cur.execute("UPDATE users SET username=%s, role_id=(SELECT id FROM roles WHERE name=%s), employee_id=%s WHERE id=%s",
                                (username, role, master_id, id))
            else:
                cur.execute("INSERT INTO employees (full_name, specialization, phone, email) VALUES (%s,%s,%s,%s)",
                            (full_name, spec, phone, email))
                master_id = cur.lastrowid
                cur.execute("INSERT INTO users (username, password_hash, role_id, employee_id) VALUES (%s,SHA2(%s,256),(SELECT id FROM roles WHERE name=%s),%s)",
                            (username, password, role, master_id))

            conn.commit()
            QMessageBox.information(self, "Успех", "Пользователь сохранён!")
            self.accept()
        except MySQLdb.IntegrityError as e:
            if "Duplicate entry" in str(e):
                QMessageBox.warning(self, "Ошибка", f"Логин «{username}» уже занят!")
            else:
                QMessageBox.critical(self, "Ошибка БД", str(e))
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", str(e))
        finally:
            if conn: conn.close()


# ====================== ГЛАВНОЕ ОКНО ======================
class HighAdminMainWindow(QMainWindow):
    def __init__(self, get_connection_func, user_info: dict | None = None):
        super().__init__()
        self.get_connection = get_connection_func
        self.user_info = user_info or {}
        self.setWindowTitle("Автосервис ТВ — Старший администратор")
        self.resize(1720, 960)

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)



        content = QWidget()
        cl = QVBoxLayout(content)
        cl.setContentsMargins(16, 12, 16, 12)
        cl.setSpacing(10)
        root.addWidget(content)

        self.tabs = QTabWidget()
        cl.addWidget(self.tabs)

        self.setup_calendar_tab()
        self.setup_schedule_tab()
        self.setup_appointments_tab()
        self.setup_users_tab()
        self.setup_stats_tab()


    # ── helpers ──────────────────────────────────────────────────────
    def _make_search_bar(self, placeholder="Поиск..."):
        row  = QHBoxLayout()
        lbl  = QLabel("Поиск:")
        lbl.setStyleSheet("color:#2563EB; font-weight:600;")
        edit = QLineEdit(); edit.setObjectName("search_edit"); edit.setPlaceholderText(placeholder)
        row.addWidget(lbl); row.addWidget(edit)
        return row, edit

    def _make_table(self, headers):
        t = QTableWidget()
        t.setColumnCount(len(headers))
        t.setHorizontalHeaderLabels(headers)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        t.setAlternatingRowColors(True)
        t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        t.setSortingEnabled(True)
        t.verticalHeader().setVisible(False)
        return t

    def _btn(self, text, secondary=False):
        b = QPushButton(text)
        if secondary:
            b.setStyleSheet("QPushButton{background:#E2E8F0;color:#1A2340;border-radius:6px;padding:7px 18px;font-weight:600;min-height:32px;}QPushButton:hover{background:#CBD5E1;}")
        return b

    def _danger_btn(self, text):
        b = QPushButton(text)
        b.setStyleSheet("QPushButton{background:#DC2626;color:#FFFFFF;border-radius:6px;padding:7px 18px;font-weight:600;min-height:32px;}QPushButton:hover{background:#B91C1C;}")
        return b

    @staticmethod
    def _status_colors(val):
        return {
            "Выполнено":   ("#DCFCE7", "#166534"),
            "Отменено":    ("#FEE2E2", "#991B1B"),
            "Выполняется": ("#FEF9C3", "#854D0E"),
            "В ожидании":  ("#EFF6FF", "#1D4ED8"),
        }.get(str(val), ("#F8FAFF", "#1A2340"))

    def _fill_table(self, table, rows, status_col=None):
        table.setRowCount(0)
        for i, row in enumerate(rows):
            table.insertRow(i)
            for j, val in enumerate(row):
                item = QTableWidgetItem(str(val) if val is not None else "")
                if status_col is not None and j == status_col:
                    bg, fg = self._status_colors(val)
                    item.setBackground(QColor(bg)); item.setForeground(QColor(fg))
                if j == 5 and status_col is None and str(val) == "Нет":
                    item.setForeground(QColor("#DC2626"))
                table.setItem(i, j, item)

    def _filter_table(self, table, text):
        text = text.lower()
        for row in range(table.rowCount()):
            match = any(table.item(row, col) and text in table.item(row, col).text().lower()
                        for col in range(table.columnCount()))
            table.setRowHidden(row, not match)

    # ====================== КАЛЕНДАРЬ ======================
    def setup_calendar_tab(self):
        tab = QWidget(); self.tabs.addTab(tab, "Календарь")
        layout = QVBoxLayout(tab); layout.setSpacing(10)

        fr = QHBoxLayout()
        fr.addWidget(QLabel("Мастер:"))
        self.master_filter = QComboBox()
        self.master_filter.addItem("Все мастера", None)
        self._load_masters_filter()
        self.master_filter.currentIndexChanged.connect(self.load_calendar_data)
        fr.addWidget(self.master_filter); fr.addStretch()
        layout.addLayout(fr)

        self.calendar = QCalendarWidget()
        self.calendar.setGridVisible(True)
        self.calendar.setMinimumHeight(250)
        layout.addWidget(self.calendar)

        sr, self.cal_search = self._make_search_bar("Поиск по клиенту, мастеру...")
        self.cal_search.textChanged.connect(lambda: self._filter_table(self.calendar_table, self.cal_search.text()))
        layout.addLayout(sr)

        self.calendar_table = self._make_table(["Время", "Клиент", "Примечание", "Автомобиль", "Мастер", "Статус"])
        layout.addWidget(self.calendar_table)
        self.calendar.selectionChanged.connect(self.load_calendar_data)
        self.load_calendar_data()

    def _load_masters_filter(self):
        conn = self.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("""
                        SELECT m.id, m.full_name
                        FROM employees m
                        INNER JOIN users u ON u.employee_id = m.id
                        INNER JOIN roles r ON u.role_id = r.id
                        WHERE r.name = 'master' 
                        ORDER BY m.full_name
                    """)
            for mid, name in cur.fetchall():
                self.master_filter.addItem(name, mid)
        finally:
            conn.close()

    def load_calendar_data(self):
        date_str  = self.calendar.selectedDate().toString("yyyy-MM-dd")
        master_id = self.master_filter.currentData()
        conn = None
        try:
            conn = self.get_connection()
            cur  = conn.cursor()
            sql = """
                SELECT a.start_time, COALESCE(c.full_name,'—'), COALESCE(a.notes,'—'),
                       CONCAT(v.brand,' ',v.model,' ',COALESCE(v.plate_number,'')),
                       COALESCE(m.full_name,'—'), a.status
                FROM appointments a
                LEFT JOIN clients  c ON a.client_id  = c.id
                LEFT JOIN cars v ON a.car_id = v.id
                LEFT JOIN employees  m ON a.master_id  = m.id
                WHERE a.appointment_date = %s {extra}
                ORDER BY a.start_time
            """
            if master_id:
                cur.execute(sql.format(extra="AND a.master_id=%s"), (date_str, master_id))
            else:
                cur.execute(sql.format(extra=""), (date_str,))
            self._fill_table(self.calendar_table, cur.fetchall(), status_col=5)
        finally:
            if conn: conn.close()

    # ====================== РАСПИСАНИЕ ======================
    def setup_schedule_tab(self):
        tab = QWidget(); self.tabs.addTab(tab, "Расписание")
        layout = QVBoxLayout(tab); layout.setSpacing(10)

        sr, self.schedule_search = self._make_search_bar("Поиск по мастеру или дате...")
        self.schedule_search.textChanged.connect(lambda: self._filter_table(self.schedule_table, self.schedule_search.text()))
        layout.addLayout(sr)

        self.schedule_table = self._make_table(["ID", "Мастер", "Дата", "Начало", "Конец", "Рабочий день", "Перерыв"])
        layout.addWidget(self.schedule_table)

        bl = QHBoxLayout()
        b1 = self._btn("+ Добавить"); b1.clicked.connect(self.add_schedule)
        b2 = self._btn("Редактировать", secondary=True); b2.clicked.connect(self.edit_schedule)
        b3 = self._danger_btn("Удалить"); b3.clicked.connect(self.delete_schedule)
        bl.addWidget(b1); bl.addWidget(b2); bl.addWidget(b3); bl.addStretch()
        layout.addLayout(bl)

        self.load_schedules()

    def load_schedules(self):
        conn = None
        try:
            conn = self.get_connection()
            cur  = conn.cursor()
            cur.execute("""
                SELECT s.id, m.full_name, s.work_date, s.start_time, s.end_time,
                       CASE WHEN s.is_working_day=1 THEN 'Да' ELSE 'Нет' END,
                       CONCAT(COALESCE(s.break_start,'—'),' – ',COALESCE(s.break_end,'—'))
                FROM master_schedules s
                JOIN employees m ON s.master_id = m.id
                ORDER BY s.work_date DESC, m.full_name
            """)
            rows = cur.fetchall()
            self.schedule_table.setRowCount(0)
            for i, row in enumerate(rows):
                self.schedule_table.insertRow(i)
                for j, val in enumerate(row):
                    item = QTableWidgetItem(str(val))
                    if j == 5 and str(val) == "Нет":
                        item.setForeground(QColor("#DC2626"))
                    self.schedule_table.setItem(i, j, item)
        finally:
            if conn: conn.close()

    def add_schedule(self):
        if AddEditScheduleDialog(self.get_connection, parent=self).exec() == QDialog.DialogCode.Accepted:
            self.load_schedules()

    def edit_schedule(self):
        row = self.schedule_table.currentRow()
        if row < 0: QMessageBox.warning(self, "Ошибка", "Выберите запись!"); return
        sid = self.schedule_table.item(row, 0).text()
        conn = self.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT * FROM master_schedules WHERE id=%s", (sid,))
            data = cur.fetchone()
            if data and AddEditScheduleDialog(self.get_connection, data, self).exec() == QDialog.DialogCode.Accepted:
                self.load_schedules()
        finally:
            conn.close()

    def delete_schedule(self):
        row = self.schedule_table.currentRow()
        if row < 0: QMessageBox.warning(self, "Ошибка", "Выберите запись!"); return
        sid = self.schedule_table.item(row, 0).text()
        if QMessageBox.question(self, "Удаление", f"Удалить график №{sid}?") == QMessageBox.StandardButton.Yes:
            conn = self.get_connection()
            try:
                cur = conn.cursor()
                cur.execute("DELETE FROM master_schedules WHERE id=%s", (sid,))
                conn.commit(); self.load_schedules()
            finally:
                conn.close()

    # ====================== ЗАПИСИ ======================
    def setup_appointments_tab(self):
        tab = QWidget(); self.tabs.addTab(tab, "Записи")
        layout = QVBoxLayout(tab); layout.setSpacing(10)

        sr, self.app_search = self._make_search_bar("Поиск по клиенту, авто, мастеру...")
        self.app_search.textChanged.connect(lambda: self._filter_table(self.app_table, self.app_search.text()))
        layout.addLayout(sr)

        self.app_table = self._make_table(["ID", "Дата", "Время", "Клиент", "Авто", "Мастер", "Статус"])
        layout.addWidget(self.app_table)

        bl = QHBoxLayout()
        b1 = self._btn("+ Новая запись"); b1.clicked.connect(self.add_appointment)
        b_order = self._btn("Заказ-наряд", secondary=True); b_order.clicked.connect(self.open_order_work_dialog)
        b2 = self._btn("Редактировать", secondary=True); b2.clicked.connect(self.edit_appointment)
        b3 = self._danger_btn("Удалить"); b3.clicked.connect(self.delete_appointment)
        bl.addWidget(b1); bl.addWidget(b_order); bl.addWidget(b2); bl.addWidget(b3); bl.addStretch()
        layout.addLayout(bl)

        self.load_appointments()

#Загрузка данных о записях
    def load_appointments(self):
        conn = None
        try:
            conn = self.get_connection()
            cur  = conn.cursor()
            cur.execute("""
                SELECT a.id, a.appointment_date, a.start_time,
                       COALESCE(c.full_name,'—'),
                       CONCAT(v.brand,' ',v.model),
                       COALESCE(m.full_name,'—'), a.status
                FROM appointments a
                LEFT JOIN clients  c ON a.client_id  = c.id
                LEFT JOIN cars v ON a.car_id = v.id
                LEFT JOIN employees  m ON a.master_id  = m.id
                ORDER BY a.appointment_date DESC, a.start_time
            """)
            self._fill_table(self.app_table, cur.fetchall(), status_col=6)
        finally:
            if conn: conn.close()

    def add_appointment(self):
        if AddAppointmentDialog(self.get_connection, self).exec() == QDialog.DialogCode.Accepted:
            self.load_appointments(); self.load_calendar_data()

    def edit_appointment(self):
        row = self.app_table.currentRow()
        if row < 0: QMessageBox.warning(self, "Ошибка", "Выберите запись!"); return
        app_id = self.app_table.item(row, 0).text()
        if EditAppointmentDialog(self.get_connection, app_id, self).exec() == QDialog.DialogCode.Accepted:
            self.load_appointments(); self.load_calendar_data()

    def open_order_work_dialog(self):
        row = self.app_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "Ошибка", "Выберите запись для создания заказ-наряда!"); return
        app_id = self.app_table.item(row, 0).text()
        if OrderWorkDialog(self.get_connection, app_id, self).exec() == QDialog.DialogCode.Accepted:
            self.load_appointments(); self.load_calendar_data()

    def delete_appointment(self):
        row = self.app_table.currentRow()
        if row < 0: QMessageBox.warning(self, "Ошибка", "Выберите запись!"); return
        aid = self.app_table.item(row, 0).text()
        if QMessageBox.question(self, "Удаление", f"Удалить запись №{aid}?") == QMessageBox.StandardButton.Yes:
            conn = self.get_connection()
            try:
                cur = conn.cursor()
                cur.execute("DELETE FROM appointments WHERE id=%s", (aid,))
                conn.commit(); self.load_appointments(); self.load_calendar_data()
            finally:
                conn.close()

    # ====================== ПОЛЬЗОВАТЕЛИ ======================
    def setup_users_tab(self):
        tab = QWidget(); self.tabs.addTab(tab, "Пользователи")
        layout = QVBoxLayout(tab); layout.setSpacing(10)

        filter_row = QHBoxLayout()
        filter_row.addWidget(QLabel("Роль:"))
        self.role_filter = QComboBox()
        self.role_filter.addItems(["Все", "admin", "manager", "master", "accountant", "storekeeper"])
        self.role_filter.currentIndexChanged.connect(self.load_users)
        filter_row.addWidget(self.role_filter)
        filter_row.addStretch()
        layout.addLayout(filter_row)

        sr, self.user_search = self._make_search_bar("Поиск по логину, роли или ФИО...")
        self.user_search.textChanged.connect(lambda: self._filter_table(self.users_table, self.user_search.text()))
        layout.addLayout(sr)

        self.users_table = self._make_table(["ID", "Логин", "Роль", "ФИО", "Специализация", "Телефон"])
        layout.addWidget(self.users_table)

        bl = QHBoxLayout()
        b1 = self._btn("+ Добавить"); b1.clicked.connect(self.add_user)
        b2 = self._btn("Редактировать", secondary=True); b2.clicked.connect(self.edit_user)
        b3 = self._danger_btn("Удалить"); b3.clicked.connect(self.delete_user)
        bl.addWidget(b1); bl.addWidget(b2); bl.addWidget(b3); bl.addStretch()
        layout.addLayout(bl)

        self.load_users()

    def load_users(self):
        conn = None
        try:
            conn = self.get_connection()
            cur  = conn.cursor()
            role = self.role_filter.currentText()
            if role == "Все":
                cur.execute("""
                    SELECT u.id, u.username, r.name,
                           COALESCE(m.full_name,'—'),
                           COALESCE(m.specialization,'—'),
                           COALESCE(m.phone,'—')
                    FROM users u
                    JOIN roles r ON u.role_id = r.id
                    LEFT JOIN employees m ON u.employee_id = m.id
                    ORDER BY r.name, u.username
                """)
            else:
                cur.execute("""
                    SELECT u.id, u.username, r.name,
                           COALESCE(m.full_name,'—'),
                           COALESCE(m.specialization,'—'),
                           COALESCE(m.phone,'—')
                    FROM users u
                    JOIN roles r ON u.role_id = r.id
                    LEFT JOIN employees m ON u.employee_id = m.id
                    WHERE r.name = %s
                    ORDER BY u.username
                """, (role,))
            self._fill_table(self.users_table, cur.fetchall())
        finally:
            if conn: conn.close()

    def _get_user_row(self):
        row = self.users_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "Ошибка", "Выберите пользователя!"); return None
        id  = int(self.users_table.item(row, 0).text())
        username = self.users_table.item(row, 1).text()
        role     = self.users_table.item(row, 2).text()
        conn = self.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT employee_id FROM users WHERE id=%s", (id,))
            res = cur.fetchone()
            master_id = res[0] if res else None
        finally:
            conn.close()
        return (id, username, role, master_id)

    def add_user(self):
        if AddEditUserDialog(self.get_connection, parent=self).exec() == QDialog.DialogCode.Accepted:
            self.load_users()

    def edit_user(self):
        ud = self._get_user_row()
        if ud and AddEditUserDialog(self.get_connection, user_data=ud, parent=self).exec() == QDialog.DialogCode.Accepted:
            self.load_users()

    def delete_user(self):
        ud = self._get_user_row()
        if not ud: return
        id, username, role, _ = ud
        if QMessageBox.question(self, "Подтверждение",
                f"Удалить пользователя «{username}» (роль: {role})?\nДействие необратимо.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        conn = None
        try:
            conn = self.get_connection()
            cur  = conn.cursor()
            cur.execute("DELETE FROM users WHERE id=%s", (id,))
            conn.commit()
            QMessageBox.information(self, "Готово", f"Пользователь «{username}» удалён.")
            self.load_users()
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", str(e))
        finally:
            if conn: conn.close()

    # ====================== СТАТИСТИКА ======================
    def setup_stats_tab(self):
        tab = QWidget()
        self.tabs.addTab(tab, "Статистика")

        # Основной layout вкладки
        main_layout = QVBoxLayout(tab)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Scroll Area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        # Контейнер для всего содержимого
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setSpacing(14)
        layout.setContentsMargins(16, 12, 16, 12)

        # Фильтр по периоду
        fr = QHBoxLayout()
        fr.addWidget(QLabel("С даты:"))
        self.stats_date_from = QDateEdit(QDate.currentDate().addDays(-30))
        self.stats_date_from.setCalendarPopup(True)
        fr.addWidget(self.stats_date_from)

        fr.addWidget(QLabel("По дату:"))
        self.stats_date_to = QDateEdit(QDate.currentDate())
        self.stats_date_to.setCalendarPopup(True)
        fr.addWidget(self.stats_date_to)

        btn_apply = self._btn("Обновить")
        btn_apply.clicked.connect(self.load_stats)
        fr.addWidget(btn_apply)

        btn_reset = self._btn("Сбросить", secondary=True)
        btn_reset.clicked.connect(lambda: (
            self.stats_date_from.setDate(QDate.currentDate().addDays(-30)),
            self.stats_date_to.setDate(QDate.currentDate()),
            self.load_stats()
        ))
        fr.addWidget(btn_reset)
        fr.addStretch()
        layout.addLayout(fr)

        # Карточки метрик
        cards_row = QHBoxLayout()
        cards_row.setSpacing(12)

        def make_card(label, color=None):
            w = QWidget()
            w.setStyleSheet("QWidget { background: #EEF3FF; border-radius: 8px; }")
            vl = QVBoxLayout(w)
            vl.setContentsMargins(14, 12, 14, 12)
            vl.setSpacing(4)

            lbl = QLabel(label)
            lbl.setStyleSheet("color: #64748B; font-size: 12px; background: transparent;")
            val = QLabel("—")
            style = "font-size: 22px; font-weight: 600; background: transparent;"
            if color:
                style += f" color: {color};"
            val.setStyleSheet(style)

            vl.addWidget(lbl)
            vl.addWidget(val)
            return w, val

        card_total,    self.stat_total    = make_card("Всего записей")
        card_done,     self.stat_done     = make_card("Выполнено",  "#166534")
        card_clients,  self.stat_clients  = make_card("Клиентов")
        card_canceled, self.stat_canceled = make_card("Отменено",   "#991B1B")

        for c in (card_total, card_done, card_clients, card_canceled):
            cards_row.addWidget(c)
        layout.addLayout(cards_row)

        # Загруженность мастеров
        lbl_m = QLabel("Загруженность мастеров")
        lbl_m.setStyleSheet("font-weight: 600; font-size: 13px; color: #2563EB; margin-top: 8px;")
        layout.addWidget(lbl_m)

        self.stats_masters_table = self._make_table(
            ["Мастер", "Всего записей", "Выполнено", "Отменено", "В ожидании", "Выполняется"]
        )
        self.stats_masters_table.setMaximumHeight(200)
        layout.addWidget(self.stats_masters_table)

        # Записи по дням
        lbl_d = QLabel("Записей по дням (последние 14 дней)")
        lbl_d.setStyleSheet("font-weight: 600; font-size: 13px; color: #2563EB; margin-top: 8px;")
        layout.addWidget(lbl_d)

        self.stats_days_table = self._make_table(["Дата", "Всего", "Выполнено", "Отменено"])
        self.stats_days_table.setMaximumHeight(200)
        layout.addWidget(self.stats_days_table)

        # Популярные работы
        lbl_w = QLabel("Популярные работы (топ-10)")
        lbl_w.setStyleSheet("font-weight: 600; font-size: 13px; color: #2563EB; margin-top: 8px;")
        layout.addWidget(lbl_w)

        self.stats_works_table = self._make_table(["Описание работы", "Кол-во записей"])
        self.stats_works_table.setMaximumHeight(220)
        layout.addWidget(self.stats_works_table)

        layout.addStretch()

        # Финальная сборка
        scroll.setWidget(content)
        main_layout.addWidget(scroll)

        # Загружаем данные при открытии вкладки
        self.load_stats()

    def load_stats(self):
        date_from = self.stats_date_from.date().toString("yyyy-MM-dd")
        date_to   = self.stats_date_to.date().toString("yyyy-MM-dd")
        conn = None
        try:
            conn = self.get_connection()
            cur  = conn.cursor()

            # ── Метрики ──
            cur.execute("""
                SELECT COUNT(*),
                       SUM(status='Выполнено'),
                       SUM(status='Отменено')
                FROM appointments
                WHERE appointment_date BETWEEN %s AND %s
            """, (date_from, date_to))
            row = cur.fetchone()
            total    = row[0] or 0
            done     = int(row[1] or 0)
            canceled = int(row[2] or 0)
            self.stat_total.setText(str(total))
            self.stat_done.setText(str(done))
            self.stat_canceled.setText(str(canceled))

            cur.execute("""
                SELECT COUNT(DISTINCT client_id) FROM appointments
                WHERE appointment_date BETWEEN %s AND %s
            """, (date_from, date_to))
            self.stat_clients.setText(str(cur.fetchone()[0] or 0))

            # ── Загруженность мастеров ──
            cur.execute("""
                SELECT m.full_name,
                       COUNT(*),
                       SUM(a.status='Выполнено'),
                       SUM(a.status='Отменено'),
                       SUM(a.status='В ожидании'),
                       SUM(a.status='Выполняется')
                FROM appointments a
                JOIN employees m ON a.master_id = m.id
                WHERE a.appointment_date BETWEEN %s AND %s
                GROUP BY m.id, m.full_name
                ORDER BY COUNT(*) DESC
            """, (date_from, date_to))
            self._fill_table(self.stats_masters_table, [
                (r[0], r[1], int(r[2] or 0), int(r[3] or 0), int(r[4] or 0), int(r[5] or 0))
                for r in cur.fetchall()
            ])

            # ── По дням (последние 14 дней) ──
            cur.execute("""
                SELECT appointment_date,
                       COUNT(*),
                       SUM(status='Выполнено'),
                       SUM(status='Отменено')
                FROM appointments
                WHERE appointment_date BETWEEN %s AND %s
                GROUP BY appointment_date
                ORDER BY appointment_date DESC
                LIMIT 14
            """, (date_from, date_to))
            self._fill_table(self.stats_days_table, [
                (str(r[0]), r[1], int(r[2] or 0), int(r[3] or 0))
                for r in cur.fetchall()
            ])

            # ── Популярные работы ──
            cur.execute("""
                SELECT notes, COUNT(*) as cnt
                FROM appointments
                WHERE appointment_date BETWEEN %s AND %s
                  AND notes IS NOT NULL AND notes != ''
                GROUP BY notes
                ORDER BY cnt DESC
                LIMIT 10
            """, (date_from, date_to))
            self._fill_table(self.stats_works_table, cur.fetchall())

        except Exception as e:
            QMessageBox.critical(self, "Ошибка статистики", str(e))
        finally:
            if conn: conn.close()

RU_HOLIDAYS = {
    # 2025
    (2025, 1, 1), (2025, 1, 2), (2025, 1, 3), (2025, 1, 4), (2025, 1, 5),
    (2025, 1, 6), (2025, 1, 7), (2025, 1, 8), (2025, 2, 23), (2025, 2, 24),
    (2025, 3, 8), (2025, 3, 9), (2025, 3, 10), (2025, 4, 30), (2025, 5, 1),
    (2025, 5, 2), (2025, 5, 8), (2025, 5, 9), (2025, 6, 11), (2025, 6, 12),
    (2025, 6, 13), (2025, 11, 3), (2025, 11, 4), (2025, 12, 31),
    # 2026
    (2026, 1, 1), (2026, 1, 2), (2026, 1, 3), (2026, 1, 4), (2026, 1, 5),
    (2026, 1, 6), (2026, 1, 7), (2026, 1, 8), (2026, 1, 9), (2026, 2, 23),
    (2026, 3, 9), (2026, 5, 1), (2026, 5, 4), (2026, 5, 11), (2026, 6, 12),
    (2026, 11, 4), (2026, 12, 31),
}

# ============================================================
# СОВРЕМЕННЫЙ ИНТЕРФЕЙС КАЛЕНДАРЯ И СТАТИСТИКИ — БД НЕ МЕНЯЕТСЯ
# ============================================================
class _ModernCard(QFrame):
    def __init__(self, title='', parent=None):
        super().__init__(parent)
        self.setObjectName('modern_card')
        self.setStyleSheet('''
            QFrame#modern_card {
                background: #FFFFFF;
                border: 1.5px solid #C5D3F0;
                border-radius: 10px;
            }
        ''')
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(14, 12, 14, 12)
        self.layout.setSpacing(10)
        if title:
            lbl = QLabel(title)
            lbl.setStyleSheet('font-size: 15px; font-weight: 700; color: #1A2340; background: transparent;')
            self.layout.addWidget(lbl)


class _DonutChartWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.values = []
        self.labels = []
        self.colors = [QColor('#FBBF24'), QColor('#3B82F6'), QColor('#10B981'), QColor('#EF4444')]
        self.setMinimumHeight(230)

    def set_data(self, values, labels):
        self.values = [int(v or 0) for v in values]
        self.labels = labels
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        total = sum(self.values)
        rect = self.rect().adjusted(18, 14, -self.width() // 2, -14)
        size = min(rect.width(), rect.height())
        x = rect.left() + (rect.width() - size) // 2
        y = rect.top() + (rect.height() - size) // 2
        pie_rect = QRectF(x, y, size, size)
        if total <= 0:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor('#E2E8F0'))
            painter.drawEllipse(pie_rect)
        else:
            start_angle = 90 * 16
            for i, val in enumerate(self.values):
                if val <= 0:
                    continue
                span = int(-360 * 16 * val / total)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self.colors[i % len(self.colors)])
                painter.drawPie(pie_rect, start_angle, span)
                start_angle += span
        inner = pie_rect.adjusted(size * 0.28, size * 0.28, -size * 0.28, -size * 0.28)
        painter.setBrush(QColor('#FFFFFF'))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(inner)
        painter.setPen(QColor('#1A2340'))
        font = painter.font(); font.setPointSize(16); font.setBold(True); painter.setFont(font)
        painter.drawText(inner, Qt.AlignmentFlag.AlignCenter, str(total))

        lx = self.width() // 2 + 10
        ly = 38
        font.setPointSize(10); font.setBold(False); painter.setFont(font)
        for i, label in enumerate(self.labels):
            val = self.values[i] if i < len(self.values) else 0
            perc = int(round(val * 100 / total)) if total else 0
            painter.setBrush(self.colors[i % len(self.colors)])
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(lx, ly + i * 32, 13, 13, 3, 3)
            painter.setPen(QColor('#1A2340'))
            painter.drawText(lx + 22, ly + 12 + i * 32, f'{label}: {val} ({perc}%)')


class _BarChartWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.items = []
        self.setMinimumHeight(230)

    def set_data(self, items):
        self.items = [(str(n), int(v or 0)) for n, v in items]
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.items:
            painter.setPen(QColor('#64748B'))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, 'Нет данных для диаграммы')
            return
        max_val = max(v for _, v in self.items) or 1
        left = 150
        top = 24
        bar_h = 22
        gap = 18
        usable = max(80, self.width() - left - 55)
        font = painter.font(); font.setPointSize(9); painter.setFont(font)
        for i, (name, val) in enumerate(self.items[:6]):
            y = top + i * (bar_h + gap)
            painter.setPen(QColor('#1A2340'))
            text = name if len(name) <= 22 else name[:21] + '…'
            painter.drawText(8, y + 16, text)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor('#DBEAFE'))
            painter.drawRoundedRect(left, y, usable, bar_h, 5, 5)
            w = int(usable * val / max_val)
            painter.setBrush(QColor('#2563EB'))
            painter.drawRoundedRect(left, y, w, bar_h, 5, 5)
            painter.setPen(QColor('#1A2340'))
            painter.drawText(left + w + 8, y + 16, str(val))


def _ha_format_date(qdate: QDate) -> str:
    months = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня',
              'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря']
    return f"{qdate.day()} {months[qdate.month() - 1]} {qdate.year()} г."


def _ha_style_calendar(self):
    self.calendar.setGridVisible(False)
    self.calendar.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
    self.calendar.setFirstDayOfWeek(Qt.DayOfWeek.Monday)
    self.calendar.setFixedHeight(275)
    self.calendar.setStyleSheet('''
        QCalendarWidget { background: #FFFFFF; border: none; }
        QCalendarWidget QAbstractItemView {
            background: #FFFFFF;
            selection-background-color: #2563EB;
            selection-color: #FFFFFF;
            font-size: 13px;
            outline: none;
        }
        QCalendarWidget QAbstractItemView:disabled { color: #94A3B8; }
        QCalendarWidget QToolButton {
            background: transparent;
            color: #1A2340;
            border: none;
            border-radius: 6px;
            padding: 4px 8px;
            font-weight: 700;
        }
        QCalendarWidget QToolButton:hover { background: #EEF3FF; }
        QCalendarWidget QToolButton#qt_calendar_prevmonth,
        QCalendarWidget QToolButton#qt_calendar_nextmonth {
            background: #2563EB;
            color: #FFFFFF;
            border-radius: 6px;
            min-width: 26px;
            min-height: 26px;
        }
        QCalendarWidget #qt_calendar_navigationbar {
            background: #F8FAFF;
            padding: 6px;
            border-radius: 8px;
        }
        QCalendarWidget QHeaderView::section {
            background: #FFFFFF;
            color: #2563EB;
            font-weight: 700;
            border: none;
            padding: 4px;
        }
        QCalendarWidget QSpinBox {
            background: #FFFFFF;
            border: 1px solid #C5D3F0;
            border-radius: 4px;
            color: #1A2340;
        }
    ''')


def _ha_status_badge(text):
    item = QTableWidgetItem(str(text) if text else '')
    bg, fg = HighAdminMainWindow._status_colors(text)
    item.setBackground(QColor(bg))
    item.setForeground(QColor(fg))
    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
    return item


def _ha_fill_calendar_table(self, rows):
    self.calendar_table.setRowCount(0)
    for i, row in enumerate(rows):
        self.calendar_table.insertRow(i)
        start, end, client, phone, car, master, notes, status = row
        values = [
            f"{str(start)[:5]} – {str(end)[:5]}",
            f"{client}\nтел.: {phone or '—'}",
            car or '—',
            master or '—',
            notes or '—',
            status or '—'
        ]
        for j, val in enumerate(values):
            item = _ha_status_badge(val) if j == 5 else QTableWidgetItem(str(val))
            item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            self.calendar_table.setItem(i, j, item)
        self.calendar_table.setRowHeight(i, 58)


def _ha_setup_calendar_tab(self):
    tab = QWidget()
    self.tabs.addTab(tab, 'Календарь')
    main = QHBoxLayout(tab)
    main.setContentsMargins(0, 0, 0, 0)
    main.setSpacing(12)

    left = _ModernCard()
    main.addWidget(left, 1)

    title_row = QHBoxLayout()
    title = QLabel('Записи на выбранную дату')
    title.setStyleSheet('font-size: 15px; font-weight: 700; color: #1A2340; background: transparent;')
    self.calendar_date_label = QLabel('')
    self.calendar_date_label.setStyleSheet('font-size: 15px; font-weight: 800; color: #2563EB; background: transparent;')
    title_row.addWidget(title)
    title_row.addSpacing(8)
    title_row.addWidget(self.calendar_date_label)
    title_row.addStretch()
    left.layout.addLayout(title_row)

    actions = QHBoxLayout()
    btn_new = self._btn('+ Новая запись')
    btn_new.clicked.connect(self.add_appointment)
    btn_refresh = self._btn('⟳ Обновить', secondary=True)
    btn_refresh.clicked.connect(self.load_calendar_data)
    btn_order = self._btn('Заказ-наряд → Word', secondary=True)
    btn_order.clicked.connect(self.generate_order_word)

    actions.addWidget(btn_new)
    actions.addWidget(btn_refresh)
    actions.addWidget(btn_order)
    actions.addStretch()
    left.layout.addLayout(actions)

    search_row, self.cal_search = self._make_search_bar('Поиск по клиенту, автомобилю, мастеру...')
    self.cal_search.textChanged.connect(lambda: self._filter_table(self.calendar_table, self.cal_search.text()))
    left.layout.addLayout(search_row)

    self.calendar_table = self._make_table(['Время', 'Клиент', 'Автомобиль', 'Мастер', 'Работы / Примечание', 'Статус'])
    self.calendar_table.verticalHeader().setDefaultSectionSize(58)
    self.calendar_table.setWordWrap(True)
    left.layout.addWidget(self.calendar_table, 1)

    right = QWidget()
    right.setFixedWidth(390)
    right_layout = QVBoxLayout(right)
    right_layout.setContentsMargins(0, 0, 0, 0)
    right_layout.setSpacing(12)
    main.addWidget(right)

    calendar_card = _ModernCard('Календарь')
    self.calendar = QCalendarWidget()
    _ha_style_calendar(self)
    calendar_card.layout.addWidget(self.calendar)
    right_layout.addWidget(calendar_card)

    masters_card = _ModernCard('Мастера на дату')
    self.day_masters_list = QListWidget()
    self.day_masters_list.setMinimumHeight(125)
    self.day_masters_list.setStyleSheet('''
        QListWidget { background: transparent; border: none; color: #1A2340; }
        QListWidget::item { padding: 6px 2px; }
    ''')
    masters_card.layout.addWidget(self.day_masters_list)
    right_layout.addWidget(masters_card)

    filter_card = _ModernCard('Фильтр')
    row = QHBoxLayout()
    row.addWidget(QLabel('Мастер:'))
    self.master_filter = QComboBox()
    self.master_filter.addItem('Все мастера', None)
    self._load_masters_filter()
    self.master_filter.currentIndexChanged.connect(self.load_calendar_data)
    row.addWidget(self.master_filter)
    filter_card.layout.addLayout(row)
    right_layout.addWidget(filter_card)
    right_layout.addStretch()

    self.calendar.selectionChanged.connect(self.load_calendar_data)
    self.calendar.currentPageChanged.connect(self._refresh_calendar_marks)
    self.load_calendar_data()
    self._refresh_calendar_marks()


def _ha_load_calendar_data(self):
    qdate = self.calendar.selectedDate()
    date_str = qdate.toString('yyyy-MM-dd')
    master_id = self.master_filter.currentData() if hasattr(self, 'master_filter') else None
    if hasattr(self, 'calendar_date_label'):
        self.calendar_date_label.setText(_ha_format_date(qdate))
    conn = None
    try:
        conn = self.get_connection()
        cur = conn.cursor()
        extra = 'AND a.master_id=%s' if master_id else ''
        params = (date_str, master_id) if master_id else (date_str,)
        cur.execute(f'''
            SELECT a.start_time, a.end_time,
                   COALESCE(c.full_name,'—'), COALESCE(c.phone,'—'),
                   CONCAT(v.brand,' ',v.model,' ',COALESCE(v.plate_number,'')),
                   COALESCE(m.full_name,'—'), COALESCE(a.notes,'—'), a.status
            FROM appointments a
            LEFT JOIN clients c ON a.client_id = c.id
            LEFT JOIN cars v ON a.car_id = v.id
            LEFT JOIN employees m ON a.master_id = m.id
            WHERE a.appointment_date = %s {extra}
            ORDER BY a.start_time
        ''', params)
        _ha_fill_calendar_table(self, cur.fetchall())
    finally:
        if conn: conn.close()
    if hasattr(self, 'day_masters_list'):
        self._load_day_masters()
    self._refresh_calendar_marks()


def _ha_load_day_masters(self):
    self.day_masters_list.clear()
    date_str = self.calendar.selectedDate().toString('yyyy-MM-dd')
    conn = None
    try:
        conn = self.get_connection()
        cur = conn.cursor()
        cur.execute('''
            SELECT e.full_name, ms.start_time, ms.end_time, ms.is_working_day
            FROM master_schedules ms
            JOIN employees e ON ms.master_id = e.id
            JOIN users u ON u.employee_id = e.id
            JOIN roles r ON r.id = u.role_id
            WHERE ms.work_date = %s AND r.name = 'master'
            ORDER BY e.full_name
        ''', (date_str,))
        rows = cur.fetchall()
        if not rows:
            self.day_masters_list.addItem('График мастеров на эту дату не задан')
        for name, start, end, is_working in rows:
            text = f'👤 {name}     {str(start)[:5]} – {str(end)[:5]}' if is_working else f'👤 {name}     выходной'
            self.day_masters_list.addItem(text)
    finally:
        if conn: conn.close()


def ha_refresh_calendar_marks(self):
    """Подсветка календаря РФ: суббота, воскресенье и праздники красные; дни с записями синие, кроме праздников/выходных."""
    if not hasattr(self, 'calendar'):
        return

    year = self.calendar.yearShown()
    month = self.calendar.monthShown()
    holidays = globals().get('RU_HOLIDAYS', set())

    default_fmt = QTextCharFormat()

    holiday_fmt = QTextCharFormat()
    holiday_fmt.setForeground(QColor('#DC2626'))
    holiday_fmt.setFontWeight(600)

    busy_fmt = QTextCharFormat()
    busy_fmt.setBackground(QColor('#DBEAFE'))
    busy_fmt.setForeground(QColor('#1E40AF'))
    busy_fmt.setFontWeight(700)

    busy_holiday_fmt = QTextCharFormat()
    busy_holiday_fmt.setBackground(QColor('#FEE2E2'))
    busy_holiday_fmt.setForeground(QColor('#991B1B'))
    busy_holiday_fmt.setFontWeight(700)

    from calendar import monthrange
    _, days_in_month = monthrange(year, month)

    for day in range(1, days_in_month + 1):
        qdate = QDate(year, month, day)
        is_holiday = qdate.dayOfWeek() in (6, 7) or (year, month, day) in holidays
        self.calendar.setDateTextFormat(qdate, holiday_fmt if is_holiday else default_fmt)

    master_id = self.master_filter.currentData() if hasattr(self, 'master_filter') else None
    conn = None
    try:
        conn = self.get_connection()
        cur = conn.cursor()
        if master_id:
            cur.execute("""
                SELECT DISTINCT DAY(appointment_date)
                FROM appointments
                WHERE YEAR(appointment_date)=%s
                  AND MONTH(appointment_date)=%s
                  AND master_id=%s
                  AND status != 'Отменено'
            """, (year, month, master_id))
        else:
            cur.execute("""
                SELECT DISTINCT DAY(appointment_date)
                FROM appointments
                WHERE YEAR(appointment_date)=%s
                  AND MONTH(appointment_date)=%s
                  AND status != 'Отменено'
            """, (year, month))
        busy_days = {r[0] for r in cur.fetchall()}
    except Exception:
        busy_days = set()
    finally:
        if conn:
            conn.close()

    for day in busy_days:
        qdate = QDate(year, month, day)
        is_holiday = qdate.dayOfWeek() in (6, 7) or (year, month, day) in holidays
        self.calendar.setDateTextFormat(qdate, busy_holiday_fmt if is_holiday else busy_fmt)

    today = QDate.currentDate()
    if today.year() == year and today.month() == month and today.day() not in busy_days:
        today_fmt = QTextCharFormat()
        is_holiday = today.dayOfWeek() in (6, 7) or (today.year(), today.month(), today.day()) in holidays
        if is_holiday:
            today_fmt.setForeground(QColor('#DC2626'))
        today_fmt.setFontUnderline(True)
        today_fmt.setFontWeight(700)
        self.calendar.setDateTextFormat(today, today_fmt)


def _stat_card(label, color=None):
    card = _ModernCard()
    card.setMinimumHeight(88)
    lbl = QLabel(label)
    lbl.setStyleSheet('color: #64748B; font-size: 12px; background: transparent;')
    val = QLabel('—')
    style = 'font-size: 24px; font-weight: 800; background: transparent;'
    if color:
        style += f' color: {color};'
    val.setStyleSheet(style)
    card.layout.addWidget(lbl)
    card.layout.addWidget(val)
    return card, val


def _ha_setup_stats_tab(self):
    tab = QWidget()
    self.tabs.addTab(tab, 'Статистика')
    main = QVBoxLayout(tab)
    main.setContentsMargins(0, 0, 0, 0)
    main.setSpacing(12)

    top = _ModernCard()
    top_row = QHBoxLayout()
    top_row.addWidget(QLabel('Период с:'))
    self.stats_date_from = QDateEdit(QDate.currentDate().addDays(-30)); self.stats_date_from.setCalendarPopup(True)
    top_row.addWidget(self.stats_date_from)
    top_row.addWidget(QLabel('по:'))
    self.stats_date_to = QDateEdit(QDate.currentDate()); self.stats_date_to.setCalendarPopup(True)
    top_row.addWidget(self.stats_date_to)
    btn_apply = self._btn('Обновить')
    btn_apply.clicked.connect(self.load_stats)
    top_row.addWidget(btn_apply)
    btn_reset = self._btn('Сбросить', secondary=True)
    btn_reset.clicked.connect(lambda: (self.stats_date_from.setDate(QDate.currentDate().addDays(-30)), self.stats_date_to.setDate(QDate.currentDate()), self.load_stats()))
    top_row.addWidget(btn_reset)
    top_row.addStretch()
    top.layout.addLayout(top_row)
    main.addWidget(top)

    cards = QHBoxLayout()
    card_total, self.stat_total = _stat_card('Всего записей')
    card_done, self.stat_done = _stat_card('Выполнено', '#166534')
    card_wait, self.stat_wait = _stat_card('В ожидании', '#1D4ED8')
    card_canceled, self.stat_canceled = _stat_card('Отменено', '#991B1B')
    card_clients, self.stat_clients = _stat_card('Клиентов')
    for c in (card_total, card_done, card_wait, card_canceled, card_clients):
        cards.addWidget(c)
    main.addLayout(cards)

    charts = QHBoxLayout()
    status_card = _ModernCard('Записи по статусам')
    self.status_chart = _DonutChartWidget()
    status_card.layout.addWidget(self.status_chart)
    charts.addWidget(status_card, 1)

    masters_card = _ModernCard('Нагрузка мастеров')
    self.masters_chart = _BarChartWidget()
    masters_card.layout.addWidget(self.masters_chart)
    charts.addWidget(masters_card, 1)
    main.addLayout(charts, 1)

    tables = QHBoxLayout()
    days_card = _ModernCard('Записи по дням')
    self.stats_days_table = self._make_table(['Дата', 'Всего', 'Выполнено', 'Отменено'])
    days_card.layout.addWidget(self.stats_days_table)
    tables.addWidget(days_card, 1)

    works_card = _ModernCard('Популярные работы')
    self.stats_works_table = self._make_table(['Описание работы', 'Кол-во записей'])
    works_card.layout.addWidget(self.stats_works_table)
    tables.addWidget(works_card, 1)
    main.addLayout(tables, 1)

    self.stats_masters_table = self._make_table(['Мастер', 'Всего записей', 'Выполнено', 'Отменено', 'В ожидании', 'Выполняется'])
    self.load_stats()


def _ha_load_stats(self):
    date_from = self.stats_date_from.date().toString('yyyy-MM-dd')
    date_to = self.stats_date_to.date().toString('yyyy-MM-dd')
    conn = None
    try:
        conn = self.get_connection()
        cur = conn.cursor()
        cur.execute('''
            SELECT COUNT(*),
                   SUM(status='Выполнено'),
                   SUM(status='Отменено'),
                   SUM(status='В ожидании'),
                   SUM(status='Выполняется')
            FROM appointments
            WHERE appointment_date BETWEEN %s AND %s
        ''', (date_from, date_to))
        total, done, canceled, waiting, progress = cur.fetchone()
        total = int(total or 0); done = int(done or 0); canceled = int(canceled or 0)
        waiting = int(waiting or 0); progress = int(progress or 0)
        self.stat_total.setText(str(total))
        self.stat_done.setText(str(done))
        self.stat_canceled.setText(str(canceled))
        self.stat_wait.setText(str(waiting))
        cur.execute('SELECT COUNT(DISTINCT client_id) FROM appointments WHERE appointment_date BETWEEN %s AND %s', (date_from, date_to))
        self.stat_clients.setText(str(cur.fetchone()[0] or 0))
        self.status_chart.set_data([waiting, progress, done, canceled], ['В ожидании', 'Выполняется', 'Выполнено', 'Отменено'])

        cur.execute('''
            SELECT m.full_name, COUNT(*), SUM(a.status='Выполнено'), SUM(a.status='Отменено'),
                   SUM(a.status='В ожидании'), SUM(a.status='Выполняется')
            FROM appointments a
            JOIN employees m ON a.master_id = m.id
            JOIN users u ON u.employee_id = m.id
            JOIN roles r ON r.id = u.role_id
            WHERE a.appointment_date BETWEEN %s AND %s AND r.name = 'master'
            GROUP BY m.id, m.full_name
            ORDER BY COUNT(*) DESC
        ''', (date_from, date_to))
        master_rows = [(r[0], r[1], int(r[2] or 0), int(r[3] or 0), int(r[4] or 0), int(r[5] or 0)) for r in cur.fetchall()]
        self._fill_table(self.stats_masters_table, master_rows)
        self.masters_chart.set_data([(r[0], r[1]) for r in master_rows])

        cur.execute('''
            SELECT appointment_date, COUNT(*), SUM(status='Выполнено'), SUM(status='Отменено')
            FROM appointments
            WHERE appointment_date BETWEEN %s AND %s
            GROUP BY appointment_date
            ORDER BY appointment_date DESC
            LIMIT 14
        ''', (date_from, date_to))
        self._fill_table(self.stats_days_table, [(str(r[0]), r[1], int(r[2] or 0), int(r[3] or 0)) for r in cur.fetchall()])

        cur.execute('''
            SELECT notes, COUNT(*)
            FROM appointments
            WHERE appointment_date BETWEEN %s AND %s AND notes IS NOT NULL AND notes != ''
            GROUP BY notes
            ORDER BY COUNT(*) DESC
            LIMIT 10
        ''', (date_from, date_to))
        self._fill_table(self.stats_works_table, cur.fetchall())
    except Exception as e:
        QMessageBox.critical(self, 'Ошибка статистики', str(e))
    finally:
        if conn: conn.close()


HighAdminMainWindow.setup_calendar_tab = _ha_setup_calendar_tab
HighAdminMainWindow.load_calendar_data = _ha_load_calendar_data
HighAdminMainWindow._load_day_masters = _ha_load_day_masters
HighAdminMainWindow._refresh_calendar_marks = ha_refresh_calendar_marks
HighAdminMainWindow.setup_stats_tab = _ha_setup_stats_tab
HighAdminMainWindow.load_stats = _ha_load_stats


# ============================================================
# ФОРМИРОВАНИЕ WORD ЗАКАЗ-НАРЯДА ДЛЯ HighAdminMainWindow
# Кнопка работает и из вкладки "Записи", и из вкладки "Календарь".
# ============================================================
def _ha_get_selected_appointment_id_for_word(self):
    current_tab = self.tabs.tabText(self.tabs.currentIndex()) if hasattr(self, 'tabs') else ''

    if current_tab == 'Календарь':
        row = self.calendar_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, 'Ошибка', 'Выберите запись в календаре!')
            return None

        time_text = self.calendar_table.item(row, 0).text() if self.calendar_table.item(row, 0) else ''
        client_text = self.calendar_table.item(row, 1).text() if self.calendar_table.item(row, 1) else ''
        master_text = self.calendar_table.item(row, 3).text() if self.calendar_table.item(row, 3) else ''
        start_time = time_text.split('–')[0].strip().replace(' ', '')
        if len(start_time) == 5:
            start_time += ':00'
        client_name = client_text.split('\n')[0].strip()
        date_str = self.calendar.selectedDate().toString('yyyy-MM-dd')

        conn = self.get_connection()
        try:
            cur = conn.cursor()
            cur.execute('''
                SELECT a.id
                FROM appointments a
                LEFT JOIN clients c ON a.client_id = c.id
                LEFT JOIN employees m ON a.master_id = m.id
                WHERE a.appointment_date = %s
                  AND a.start_time = %s
                  AND COALESCE(c.full_name, '—') = %s
                  AND COALESCE(m.full_name, '—') = %s
                ORDER BY a.id
                LIMIT 1
            ''', (date_str, start_time, client_name, master_text))
            res = cur.fetchone()
            if not res:
                QMessageBox.warning(self, 'Ошибка', 'Не удалось найти выбранную запись из календаря.')
                return None
            return res[0]
        finally:
            conn.close()

    row = self.app_table.currentRow()
    if row < 0:
        QMessageBox.warning(self, 'Ошибка', 'Выберите запись!')
        return None
    return self.app_table.item(row, 0).text()


def _ha_generate_order_word(self):
    appointment_id = _ha_get_selected_appointment_id_for_word(self)
    if not appointment_id:
        return

    conn = self.get_connection()
    try:
        cur = conn.cursor()
        cur.execute('''
            SELECT a.id,
                   a.appointment_date,
                   a.start_time,
                   a.end_time,
                   COALESCE(a.notes, ''),
                   COALESCE(c.full_name, '—'),
                   COALESCE(c.phone, '—'),
                   COALESCE(c.email, '—'),
                   CONCAT(COALESCE(v.brand, ''), ' ', COALESCE(v.model, '')) AS vehicle,
                   COALESCE(v.plate_number, '—'),
                   COALESCE(v.vin, '—'),
                   COALESCE(m.full_name, '—'),
                   o.id AS order_id,
                   COALESCE(o.order_number, CONCAT('ЗН-', LPAD(a.id, 4, '0'))) AS order_number,
                   COALESCE(o.description, a.notes, '') AS order_description,
                   COALESCE(o.total_amount, 0) AS total_amount
            FROM appointments a
            LEFT JOIN clients c ON a.client_id = c.id
            LEFT JOIN cars v ON a.car_id = v.id
            LEFT JOIN employees m ON a.master_id = m.id
            LEFT JOIN orders o ON o.appointment_id = a.id
            WHERE a.id = %s
        ''', (appointment_id,))
        data = cur.fetchone()
        if not data:
            QMessageBox.warning(self, 'Ошибка', 'Запись не найдена!')
            return

        order_id = data[12]
        services = []
        parts = []

        if order_id:
            cur.execute('''
                SELECT s.name, os.quantity, os.price, os.quantity * os.price AS amount
                FROM order_services os
                JOIN services s ON os.service_id = s.id
                WHERE os.order_id = %s
                ORDER BY os.id
            ''', (order_id,))
            services = cur.fetchall()

            cur.execute('''
                SELECT p.name, op.quantity, op.price, op.quantity * op.price AS amount
                FROM order_parts op
                JOIN parts p ON op.part_id = p.id
                WHERE op.order_id = %s
                ORDER BY op.id
            ''', (order_id,))
            parts = cur.fetchall()

        filename = f"Заказ-наряд_{str(data[13]).replace('/', '_').replace('\\\\', '_')}.docx"
        self._create_order_word(data, services, parts, filename)
        QMessageBox.information(self, 'Готово', f'Word-файл сохранён:\n{filename}')
    except Exception as e:
        QMessageBox.critical(self, 'Ошибка', str(e))
    finally:
        conn.close()


def _ha_create_order_word(self, data, services, parts, filename):
    try:
        from docx import Document
        from docx.shared import Pt, Inches, RGBColor
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
        import datetime

        def fmt_date(value):
            if isinstance(value, (datetime.date, datetime.datetime)):
                return value.strftime('%d.%m.%Y')
            return str(value)

        def fmt_time(value):
            return str(value)[:5] if value is not None else '—'

        def money(value):
            try:
                return f"{float(value):,.2f}".replace(',', ' ').replace('.', ',')
            except Exception:
                return '0,00'

        def set_font(paragraph, size=10, bold=False, color=None):
            for run in paragraph.runs:
                run.font.name = 'Times New Roman'
                run.font.size = Pt(size)
                run.font.bold = bold
                if color:
                    run.font.color.rgb = RGBColor(*color)

        def add_blue_heading(text):
            p = doc.add_paragraph()
            run = p.add_run(text)
            run.font.name = 'Times New Roman'
            run.font.size = Pt(10)
            run.font.bold = True
            run.font.color.rgb = RGBColor(37, 99, 235)
            return p

        def fill_table_header(row, headers):
            for i, header in enumerate(headers):
                cell = row.cells[i]
                cell.text = str(header)
                cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
                set_font(cell.paragraphs[0], 10, True)

        doc = Document()
        section = doc.sections[0]
        section.top_margin = Inches(0.3)
        section.bottom_margin = Inches(0.3)
        section.left_margin = Inches(0.35)
        section.right_margin = Inches(0.35)

        p = doc.add_paragraph('Автосервис "ТВ"')
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.runs[0].font.name = 'Times New Roman'
        p.runs[0].font.size = Pt(16)
        p.runs[0].font.bold = True

        p = doc.add_paragraph('г. Москва, ул. Соловьиная роща, 16')
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.runs[0].font.name = 'Times New Roman'
        p.runs[0].font.size = Pt(10)
        p.runs[0].font.bold = True

        doc.add_paragraph('')

        order_number = data[13]
        p = doc.add_paragraph(f'ЗАКАЗ-НАРЯД № {order_number}')
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.runs[0].font.name = 'Times New Roman'
        p.runs[0].font.size = Pt(18)
        p.runs[0].font.bold = True

        date_str = fmt_date(data[1])
        p = doc.add_paragraph(f'Дата записи: {date_str}, {fmt_time(data[2])}-{fmt_time(data[3])}')
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        set_font(p, 10, True)

        main_fields = [
            ('Клиент', data[5]),
            ('Телефон', data[6]),
            ('Email', data[7]),
            ('Автомобиль', data[8]),
            ('Гос. номер', data[9]),
            ('VIN', data[10]),
            ('Мастер', data[11]),
        ]

        table = doc.add_table(rows=len(main_fields), cols=2)
        table.style = 'Table Grid'
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = True
        for i, (key, value) in enumerate(main_fields):
            table.rows[i].cells[0].text = str(key)
            table.rows[i].cells[1].text = str(value or '—')
            table.rows[i].cells[0].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            table.rows[i].cells[1].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_font(table.rows[i].cells[0].paragraphs[0], 10, True)
            set_font(table.rows[i].cells[1].paragraphs[0], 10, False)

        doc.add_paragraph('')
        add_blue_heading('Описание работ:')
        p = doc.add_paragraph(str(data[14] or data[4] or '—'))
        set_font(p, 10, False)

        doc.add_paragraph('')
        add_blue_heading('Услуги:')
        service_table = doc.add_table(rows=1, cols=4)
        service_table.style = 'Table Grid'
        service_table.alignment = WD_TABLE_ALIGNMENT.CENTER
        fill_table_header(service_table.rows[0], ['Наименование', 'Кол-во', 'Цена', 'Сумма'])
        if services:
            for name, qty, price, amount in services:
                cells = service_table.add_row().cells
                values = [name, qty, money(price), money(amount)]
                for i, value in enumerate(values):
                    cells[i].text = str(value)
                    set_font(cells[i].paragraphs[0], 10, False)
        else:
            cells = service_table.add_row().cells
            cells[0].text = str(data[14] or data[4] or '—')
            cells[1].text = '1'
            cells[2].text = '0,00'
            cells[3].text = '0,00'
            for cell in cells:
                set_font(cell.paragraphs[0], 10, False)

        doc.add_paragraph('')
        add_blue_heading('Запчасти:')
        parts_table = doc.add_table(rows=1, cols=4)
        parts_table.style = 'Table Grid'
        parts_table.alignment = WD_TABLE_ALIGNMENT.CENTER
        fill_table_header(parts_table.rows[0], ['Наименование', 'Кол-во', 'Цена', 'Сумма'])
        if parts:
            for name, qty, price, amount in parts:
                cells = parts_table.add_row().cells
                values = [name, qty, money(price), money(amount)]
                for i, value in enumerate(values):
                    cells[i].text = str(value)
                    set_font(cells[i].paragraphs[0], 10, False)
        else:
            cells = parts_table.add_row().cells
            cells[0].text = '—'
            cells[1].text = '—'
            cells[2].text = '—'
            cells[3].text = '—'
            for cell in cells:
                set_font(cell.paragraphs[0], 10, False)

        doc.add_paragraph('')
        p = doc.add_paragraph(f'Итого к оплате: {money(data[15])} руб.')
        set_font(p, 10, True)

        doc.add_paragraph('')
        doc.add_paragraph('')
        p = doc.add_paragraph('Заказчик ____________________     Исполнитель ____________________')
        set_font(p, 10, True)

        doc.save(filename)
    except Exception as e:
        QMessageBox.warning(self, 'Word', f'Ошибка:\n{e}')


HighAdminMainWindow.generate_order_word = _ha_generate_order_word
HighAdminMainWindow._create_order_word = _ha_create_order_word


# ============================================================
# ОГРАНИЧЕНИЯ ИНТЕРФЕЙСА ДЛЯ РОЛИ MANAGER
# Требования:
# - убрать вкладку "Пользователи"
# - убрать вкладку "Расписание"
# - во вкладке "Записи" убрать кнопки "Редактировать" и "Удалить"
# Для остальных ролей интерфейс не меняется.
# ============================================================
def _planning_get_current_role(self):
    info = getattr(self, "user_info", {}) or {}
    return (
        info.get("role")
        or info.get("role_name")
        or info.get("name")
        or ""
    )


def _planning_hide_tab_by_title(self, title):
    if not hasattr(self, "tabs"):
        return

    for i in range(self.tabs.count()):
        if self.tabs.tabText(i).strip().lower() == title.strip().lower():
            self.tabs.setTabVisible(i, False)
            return


def _planning_hide_appointment_admin_buttons(self):
    if not hasattr(self, "tabs"):
        return

    records_tab = None

    for i in range(self.tabs.count()):
        if self.tabs.tabText(i).strip().lower() == "записи":
            records_tab = self.tabs.widget(i)
            break

    if records_tab is None:
        return

    for button in records_tab.findChildren(QPushButton):
        button_text = button.text().strip().lower()
        if button_text in ("редактировать", "удалить"):
            button.setVisible(False)
            button.setEnabled(False)


def _planning_apply_manager_permissions(self):
    if _planning_get_current_role(self) != "manager":
        return

    _planning_hide_tab_by_title(self, "Пользователи")
    _planning_hide_tab_by_title(self, "Расписание")
    _planning_hide_appointment_admin_buttons(self)


_original_high_admin_init = HighAdminMainWindow.__init__


def _high_admin_init_with_manager_permissions(self, get_connection_func, user_info=None):
    _original_high_admin_init(self, get_connection_func, user_info)
    _planning_apply_manager_permissions(self)


HighAdminMainWindow.__init__ = _high_admin_init_with_manager_permissions
