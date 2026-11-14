from PySide6.QtWidgets import (QVBoxLayout, QHBoxLayout, QPushButton, QLabel, 
                               QWidget, QFrame, QScrollArea, QFormLayout, 
                               QComboBox, QLineEdit, QCheckBox, QSizePolicy)
from PySide6.QtCore import Qt

class SettingsUIHelper:
    @staticmethod
    def setup_left_panel(main_left_panel, app_instance):
        """Pancerne generowanie lewego panelu ustawień z nowoczesnym UX."""
        layout = QVBoxLayout(main_left_panel)
        layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        
        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(0, 0, 0, 0)
        
        center_layout = QHBoxLayout()
        center_layout.addStretch()
        
        form_card = QWidget()
        form_card.setMaximumWidth(600) 
        form_card.setMinimumWidth(450)
        
        form_layout = QFormLayout(form_card)
        form_layout.setSpacing(15)
        form_layout.setContentsMargins(20, 20, 20, 40)
        form_layout.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)

        def create_header(text):
            lbl = QLabel(text)
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setObjectName("sectionHeader")
            return lbl

        # --- DANE LOGOWANIA ---
        form_layout.addRow(create_header("DANE LOGOWANIA"))

        app_instance.status_label = QLabel("🔴 BRAK POŁĄCZENIA")
        app_instance.status_label.setStyleSheet("color: #ff4444; font-weight: bold; font-size: 14px;")
        
        app_instance.window.combo_provider = QComboBox()
        app_instance.window.combo_provider.addItems(["Capital", "cTrader"])
        form_layout.addRow("Dostawca danych:", app_instance.window.combo_provider)

        # --- CAPITAL ---
        capital_widget = QWidget()
        cap_layout = QFormLayout(capital_widget)
        cap_layout.setContentsMargins(0, 0, 0, 0)
        
        app_instance.window.input_email = QLineEdit()
        app_instance.window.input_email.setPlaceholderText("Wpisz email z Capital...")
        app_instance.window.input_api_key = QLineEdit()
        app_instance.window.input_api_key.setEchoMode(QLineEdit.Password)
        app_instance.window.input_api_key.setPlaceholderText("Wpisz klucz API...")
        app_instance.window.input_password = QLineEdit()
        app_instance.window.input_password.setEchoMode(QLineEdit.Password)
        app_instance.window.input_password.setPlaceholderText("Wpisz hasło...")
        
        cap_layout.addRow("Adres Email:", app_instance.window.input_email)
        cap_layout.addRow("Klucz API:", app_instance.window.input_api_key)
        cap_layout.addRow("Hasło:", app_instance.window.input_password)

        # --- CTRADER ---
        ctrader_widget = QWidget()
        ctr_layout = QFormLayout(ctrader_widget)
        ctr_layout.setContentsMargins(0, 0, 0, 0)
        
        app_instance.window.input_client_id = QLineEdit("39619_lS3Tdr9La6Xddy66BqcUu1fSpWKLSMYAWZQLADQD7ymQjbopfi")
        app_instance.window.input_client_id.hide() 
        app_instance.window.input_client_secret = QLineEdit("ufufZy12zMFHadiB3ecD5kM6LsMFVaaIrHLfz6Igi6uNc1LPAd")
        app_instance.window.input_client_secret.hide()
        
        app_instance.window.chk_is_live = QCheckBox()
        app_instance.window.chk_is_live.setChecked(False)
        app_instance.window.chk_is_live.hide()
        
        app_instance.window.input_account_id = QLineEdit()
        app_instance.window.input_account_id.setPlaceholderText("Numer konta z IC Trading...")
        
        app_instance.window.input_access_token = QLineEdit()
        app_instance.window.input_access_token.setEchoMode(QLineEdit.Password)
        app_instance.window.input_access_token.setPlaceholderText("Token wygeneruje się sam po kliknięciu...")
        app_instance.window.input_access_token.setReadOnly(True)
        
        app_instance.btn_auto_auth = QPushButton("🔑 POŁĄCZ Z CTRADER (AUTORYZUJ)")
        app_instance.btn_auto_auth.clicked.connect(app_instance.run_auto_auth)
        app_instance.btn_auto_auth.setCursor(Qt.PointingHandCursor)

        ctr_layout.addRow("Account ID:", app_instance.window.input_account_id)
        ctr_layout.addRow("Access Token:", app_instance.window.input_access_token)
        ctr_layout.addRow(app_instance.btn_auto_auth)

        form_layout.addRow(capital_widget)
        form_layout.addRow(ctrader_widget)
        ctrader_widget.setVisible(False)

        def toggle_provider(provider_name):
            if provider_name == "Capital":
                capital_widget.setVisible(True)
                ctrader_widget.setVisible(False)
            else:
                capital_widget.setVisible(False)
                ctrader_widget.setVisible(True)
                
        app_instance.window.combo_provider.currentTextChanged.connect(toggle_provider)

        # --- USTAWIENIA STRATEGII ---
        form_layout.addRow(create_header("USTAWIENIA STRATEGII"))

        app_instance.window.combo_position_mode = QComboBox()
        app_instance.window.combo_position_mode.addItems(["Tylko Pierwsze Pozycje", "Tylko Drugie Pozycje"])
        form_layout.addRow("Tryb działania strategii:", app_instance.window.combo_position_mode)

        app_instance.window.combo_timeframe = QComboBox()
        app_instance.window.combo_timeframe.addItems(["5m", "10m", "15m", "30m", "1H", "4H"])
        app_instance.window.combo_timeframe.setCurrentText("1H")
        form_layout.addRow("Interwał (Timeframe):", app_instance.window.combo_timeframe)

        app_instance.window.input_symbol = QLineEdit("USTEC")
        
        # Przycisk nr 1: Zaciąganie bazy symboli (do podpowiedzi)
        app_instance.btn_fetch_symbols = QPushButton("Zaciągnij rynki")
        app_instance.btn_fetch_symbols.clicked.connect(app_instance.load_symbols_to_autocomplete)
        
        # Przycisk nr 2: Zaciąganie godzin zamknięcia z API 
        app_instance.btn_update_hours = QPushButton("Zaktualizuj Godziny Zamknięcia")
        app_instance.btn_update_hours.clicked.connect(app_instance.probe_market_hours_from_api)

        # Standardowy dodatek do formularza
        form_layout.addRow("Symbol rynkowy:", app_instance.window.input_symbol)

        # Kontener na przyciski
        btn_container = QWidget()
        btn_layout = QHBoxLayout(btn_container)
        btn_layout.setContentsMargins(0, 0, 0, 0)
        btn_layout.setSpacing(10)

        # Przyciski wypełniające całą szerokość
        app_instance.btn_fetch_symbols.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        app_instance.btn_update_hours.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        app_instance.btn_fetch_symbols.setCursor(Qt.PointingHandCursor)
        app_instance.btn_update_hours.setCursor(Qt.PointingHandCursor)

        btn_layout.addWidget(app_instance.btn_fetch_symbols)
        btn_layout.addWidget(app_instance.btn_update_hours)

        # Dodanie całego kontenera jako "pojedynczego widgetu" rozciąga go na całą dostępną szerokość form_layout
        form_layout.addRow(btn_container)

        app_instance.window.combo_candle_count = QComboBox()
        app_instance.window.combo_candle_count.addItems(["1 świeca", "2 świece", "3 świece", "4 świece", "5 świec", "6 świec"])
        form_layout.addRow("Liczba świec do kanału:", app_instance.window.combo_candle_count)

        app_instance.window.chk_use_body = QCheckBox("Użyj korpusu świecy do kanału")
        form_layout.addRow(app_instance.window.chk_use_body)

        app_instance.window.input_start_hour = QLineEdit("18")
        form_layout.addRow("Godzina startu strategii:", app_instance.window.input_start_hour)
        app_instance.window.input_start_minute = QLineEdit("0")
        form_layout.addRow("Minuta startu kanału:", app_instance.window.input_start_minute)
        app_instance.window.input_channel_duration = QLineEdit("120")
        form_layout.addRow("Czas trwania kanału (min):", app_instance.window.input_channel_duration)
        app_instance.window.input_initial_capital = QLineEdit("100000")
        form_layout.addRow("Kapitał początkowy ($):", app_instance.window.input_initial_capital)
        app_instance.window.input_entry_amount = QLineEdit("10000")
        form_layout.addRow("Stawka główna (USD):", app_instance.window.input_entry_amount)
        app_instance.window.input_spread = QLineEdit("1.2")
        form_layout.addRow("Średni Spread (punkty):", app_instance.window.input_spread)

        app_instance.lbl_first_trade_percent = QLabel("Dystans pierwszej transakcji (%):")
        app_instance.window.input_first_trade_percent = QLineEdit("5")
        form_layout.addRow(app_instance.lbl_first_trade_percent, app_instance.window.input_first_trade_percent)

        second_pos_widget = QWidget()
        second_pos_layout = QFormLayout(second_pos_widget)
        second_pos_layout.setContentsMargins(0, 0, 0, 0)
        second_pos_layout.setSpacing(15)
        
        app_instance.window.input_second_trade_percent = QLineEdit("0")
        second_pos_layout.addRow("Dystans drugiej transakcji (%):", app_instance.window.input_second_trade_percent)

        app_instance.window.input_second_trade_stake = QLineEdit("0")
        second_pos_layout.addRow("Stawka 2-giej transakcji (% 1-szej):", app_instance.window.input_second_trade_stake)

        form_layout.addRow(second_pos_widget)

        initial_mode = app_instance.window.combo_position_mode.currentText()
        is_init_second_mode = (initial_mode == "Tylko Drugie Pozycje")
        second_pos_widget.setVisible(is_init_second_mode)

        def toggle_position_mode(mode_text):
            is_second_mode = (mode_text == "Tylko Drugie Pozycje")
            second_pos_widget.setVisible(is_second_mode)
            if is_second_mode:
                app_instance.lbl_first_trade_percent.setText("Wyzwalacz 1-szej poz. (flaga %):")
            else:
                app_instance.lbl_first_trade_percent.setText("Dystans pierwszej transakcji (%):")

            if hasattr(app_instance, 'switch_results_view'):
                app_instance.switch_results_view(is_second_mode)

            from optimizer_ui import OptimizerUIHelper
            OptimizerUIHelper.sync_position_mode(app_instance, is_second_mode)

            if hasattr(app_instance, 'queue_panel') and hasattr(app_instance.queue_panel, 'sync_position_mode'):
                app_instance.queue_panel.sync_position_mode(is_second_mode)

        app_instance.window.combo_position_mode.currentTextChanged.connect(toggle_position_mode)
        
        app_instance.window.input_take_profit = QLineEdit("120")
        form_layout.addRow("Take Profit (%):", app_instance.window.input_take_profit)
        app_instance.window.input_stop_loss = QLineEdit("20")
        form_layout.addRow("Stop Loss (%):", app_instance.window.input_stop_loss)
        app_instance.window.chk_allow_jump = QCheckBox("Pozwalaj na luki poza kanałem")
        form_layout.addRow(app_instance.window.chk_allow_jump)
        app_instance.window.input_min_candle_height = QLineEdit("10")
        form_layout.addRow("Min. wysokość kanału:", app_instance.window.input_min_candle_height)
        app_instance.window.input_max_candle_height = QLineEdit("180")
        form_layout.addRow("Max. wysokość kanału:", app_instance.window.input_max_candle_height)
        app_instance.window.chk_close_eod = QCheckBox("Zamykaj pozycje na koniec dnia")
        app_instance.window.chk_close_eod.setChecked(True)
        form_layout.addRow(app_instance.window.chk_close_eod)
        app_instance.window.input_close_hour = QLineEdit("21")
        form_layout.addRow("Godzina zamknięcia dnia:", app_instance.window.input_close_hour)

        # --- OKRES BACKTESTU ---
        form_layout.addRow(create_header("OKRES BACKTESTU"))
        app_instance.window.chk_limit_period = QCheckBox("Ograniczaj okres wstecz")
        app_instance.window.chk_limit_period.setChecked(True)
        form_layout.addRow(app_instance.window.chk_limit_period)
        app_instance.window.input_days_back = QLineEdit("365")
        form_layout.addRow("Dni wstecz do weryfikacji:", app_instance.window.input_days_back)

        # --- ZAMYKANIE SESJI ---
        form_layout.addRow(create_header("ZAMYKANIE SESJI"))
        app_instance.window.chk_close_friday = QCheckBox("Zamykaj przymusowo w piątek")
        app_instance.window.chk_close_friday.setChecked(True)
        form_layout.addRow(app_instance.window.chk_close_friday)
        app_instance.window.input_friday_close_hour = QLineEdit("21")
        form_layout.addRow("Godzina zamknięcia (piątek):", app_instance.window.input_friday_close_hour)

        # --- MNOŻNIKI STRAT ---
        form_layout.addRow(create_header("MNOŻNIKI STRAT"))
        app_instance.window.input_multiplier_1 = QLineEdit("1")
        form_layout.addRow("Mnożnik po 1 stracie:", app_instance.window.input_multiplier_1)
        app_instance.window.input_multiplier_2 = QLineEdit("1")
        form_layout.addRow("Mnożnik po 2 stratach:", app_instance.window.input_multiplier_2)
        app_instance.window.input_multiplier_3 = QLineEdit("1")
        form_layout.addRow("Mnożnik po 3 stratach:", app_instance.window.input_multiplier_3)
        app_instance.window.input_multiplier_4 = QLineEdit("1")
        form_layout.addRow("Mnożnik po 4 stratach:", app_instance.window.input_multiplier_4)
        app_instance.window.input_multiplier_5 = QLineEdit("1")
        form_layout.addRow("Mnożnik po 5 stratach:", app_instance.window.input_multiplier_5)
        app_instance.window.input_multiplier_6 = QLineEdit("1")
        form_layout.addRow("Mnożnik po 6 stratach:", app_instance.window.input_multiplier_6)

        # START
        app_instance.window.btn_start = QPushButton("🚀 START BACKTESTU")
        app_instance.window.btn_start.setObjectName("btnStart")
        form_layout.addRow(app_instance.window.btn_start)

        center_layout.addWidget(form_card)
        center_layout.addStretch()
        scroll_layout.addLayout(center_layout)
        scroll_layout.addStretch()
        scroll.setWidget(scroll_content)
        layout.addWidget(scroll)
        
        app_instance.load_credentials()