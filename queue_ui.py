from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, 
                               QLabel, QLineEdit, QPushButton, QProgressBar, 
                               QFrame)
from PySide6.QtCore import Qt

class QueueUI(QWidget):
    def __init__(self):
        super().__init__()
        self.setup_ui()

    def setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(15)
        main_layout.setContentsMargins(20, 20, 20, 20)

        def create_header(text):
            lbl = QLabel(text)
            lbl.setObjectName("sectionHeader")
            return lbl

        # Baner pokazujący aktywny tryb kolejkowania
        self.lbl_mode_banner = QLabel("🔵 AKTYWNY TRYB KOLEJKOWANIA: TYLKO PIERWSZE POZYCJE")
        self.lbl_mode_banner.setStyleSheet(
            "background-color: #1e293b; color: #60a5fa; padding: 10px 14px; "
            "border-radius: 6px; font-weight: bold; border: 1px solid #3b82f6;"
        )
        main_layout.addWidget(self.lbl_mode_banner)

        # --- SEKCJA 1: GODZINY BAZOWE ---
        main_layout.addWidget(create_header("Wybierz ramy czasowe strategii"))
        
        top_form = QFormLayout()

        self.input_hour_start = QLineEdit("0")
        self.input_hour_start.setFixedWidth(200)
        top_form.addRow("Godzina startu strategii (Od):", self.input_hour_start)

        self.input_hour_end = QLineEdit("23")
        self.input_hour_end.setFixedWidth(200)
        top_form.addRow("Godzina startu strategii (Do):", self.input_hour_end)

        self.input_top_n = QLineEdit("3")
        self.input_top_n.setFixedWidth(200)
        top_form.addRow("Ilość zapisywanych strategii (Top N):", self.input_top_n)

        main_layout.addLayout(top_form)

        # --- SEKCJA 2: ZAKRESY KOLEJKOWANIA ---
        main_layout.addWidget(create_header("Wybierz parametry do wygenerowania kolejki"))

        def create_range_row(label_text, def_min, def_max, def_step):
            row_layout = QHBoxLayout()
            row_layout.addWidget(QLabel(label_text))
            
            row_layout.addSpacing(20)
            row_layout.addWidget(QLabel("Min:"))
            inp_min = QLineEdit(def_min)
            inp_min.setFixedWidth(60)
            row_layout.addWidget(inp_min)
            
            row_layout.addSpacing(10)
            row_layout.addWidget(QLabel("Max:"))
            inp_max = QLineEdit(def_max)
            inp_max.setFixedWidth(60)
            row_layout.addWidget(inp_max)
            
            row_layout.addSpacing(10)
            row_layout.addWidget(QLabel("Krok:"))
            inp_step = QLineEdit(def_step)
            inp_step.setFixedWidth(60)
            row_layout.addWidget(inp_step)
            
            row_layout.addStretch()
            return row_layout, inp_min, inp_max, inp_step

        layout_candles, self.inp_c_min, self.inp_c_max, self.inp_c_step = create_range_row("Liczba świec do kanału:", "1", "6", "1")
        layout_minutes, self.inp_m_min, self.inp_m_max, self.inp_m_step = create_range_row("Minuta startu:", "0", "45", "15")
        
        # Dla godziny podajemy tylko Krok, bo Min i Max bierzemy z sekcji 1
        layout_hours = QHBoxLayout()
        layout_hours.addWidget(QLabel("Godzina startu (Krok):"))
        self.inp_h_step = QLineEdit("1")
        self.inp_h_step.setFixedWidth(60)
        layout_hours.addWidget(self.inp_h_step)
        layout_hours.addStretch()

        main_layout.addLayout(layout_candles)
        main_layout.addLayout(layout_minutes)
        main_layout.addLayout(layout_hours)

        main_layout.addStretch()

        # --- SEKCJA 3: STATUS I START ---
        self.lbl_queue_status = QLabel("Oczekuję na start...")
        self.lbl_queue_status.setAlignment(Qt.AlignCenter)
        self.lbl_queue_status.setStyleSheet("color: #9ca3af; font-size: 14px; font-weight: bold;")
        main_layout.addWidget(self.lbl_queue_status)

        # Pasek postępu dla całej KOLEJKI
        self.progress_queue = QProgressBar()
        self.progress_queue.setValue(0)
        self.progress_queue.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(self.progress_queue)

        # Pasek postępu dla bieżącej OPTYMALIZACJI (Optuna)
        self.progress_optuna = QProgressBar()
        self.progress_optuna.setValue(0)
        self.progress_optuna.setAlignment(Qt.AlignCenter)
        self.progress_optuna.setStyleSheet("QProgressBar::chunk { background-color: #7b1fa2; }")
        main_layout.addWidget(self.progress_optuna)

        self.btn_start_queue = QPushButton("⏳ ROZPOCZNIJ NOCNE KOLEJKOWANIE")
        self.btn_start_queue.setObjectName("btnOpt") # Użyje Twojego fioletowego stylu CSS!
        main_layout.addWidget(self.btn_start_queue)

    def sync_position_mode(self, is_second_mode: bool):
        if is_second_mode:
            self.lbl_mode_banner.setText("🟣 AKTYWNY TRYB KOLEJKOWANIA: TYLKO DRUGIE POZYCJE")
            self.lbl_mode_banner.setStyleSheet(
                "background-color: #2e1065; color: #e9d5ff; padding: 10px 14px; "
                "border-radius: 6px; font-weight: bold; border: 1px solid #9333ea;"
            )
        else:
            self.lbl_mode_banner.setText("🔵 AKTYWNY TRYB KOLEJKOWANIA: TYLKO PIERWSZE POZYCJE")
            self.lbl_mode_banner.setStyleSheet(
                "background-color: #1e293b; color: #60a5fa; padding: 10px 14px; "
                "border-radius: 6px; font-weight: bold; border: 1px solid #3b82f6;"
            )