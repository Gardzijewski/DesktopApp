import os
import json
from PySide6.QtWidgets import (QApplication, QMainWindow, QFrame, QTabWidget, QMessageBox, QStackedWidget)
from PySide6.QtCore import Qt

# -- Helpery Widoków (Rysowanie interfejsu) --
from settings_ui import SettingsUIHelper
from backtester_ui import BacktesterUIHelper
from second_backtester_ui import SecondBacktesterUIHelper
from comparer_ui import ComparerUIHelper
from optimizer_ui import OptimizerUIHelper
from queue_ui import QueueUI

# -- Wątki Zewnętrzne i Logika (Obliczenia w tle) --
from settings_parser import get_settings
from data_fetcher import CapitalConnector, CTraderConnector, OAuthWorker
from backtester_worker import BacktestWorker
from second_backtester_worker import SecondBacktestWorker
from optimizer import OptimizerWorker
from queue_worker import QueueWorker
from queue_results_ui import QueueResultsUI


class BacktesterApp:
    def __init__(self):
        self.window = QMainWindow()
        self.window.setWindowTitle("Autorski Backtester - Python Edition 07.11.2026")
        self.window.resize(1200, 800)

        self.tabs = QTabWidget()
        self.tabs.setStyleSheet("""
            QTabBar::tab { background-color: #3a3a3a; padding: 10px 20px; margin-right: 2px; font-weight: bold; }
            QTabBar::tab:selected { background-color: #00509e; }
        """)
        self.window.setCentralWidget(self.tabs)

        # Główne panele 
        self.main_left_panel = QFrame()
        self.results_stack = QStackedWidget()
        self.normal_center_panel = QFrame()
        self.second_center_panel = QFrame()
        self.results_stack.addWidget(self.normal_center_panel)
        self.results_stack.addWidget(self.second_center_panel)
        
        self.main_right_panel = QFrame()
        self.main_opt_panel = QFrame() 
        self.queue_panel = QueueUI()
        self.queue_results_panel = QueueResultsUI(self)

        self.tabs.addTab(self.main_left_panel, "⚙️ Ustawienia Strategii")
        self.tabs.addTab(self.results_stack, "📊 Wyniki Bota")
        self.tabs.addTab(self.main_right_panel, "🔍 Porównywarka TV")
        self.tabs.addTab(self.main_opt_panel, "🤖 Optymalizator AI")
        self.tabs.addTab(self.queue_panel, "⏳ Kolejkowanie")
        self.tabs.addTab(self.queue_results_panel, "Wyniki Kolejkowania")

        self.connector = None

        # Konfiguracja obu widoków wyników (Normalne oraz Drugie Pozycje)
        self.summary_table, self.window.tableWidget, self.btn_show_dd = BacktesterUIHelper.setup_tables(
            self.normal_center_panel, self.window, self._trigger_equity_chart
        )
        self.second_summary_table, self.window.second_tableWidget, self.btn_show_dd_second = SecondBacktesterUIHelper.setup_tables(
            self.second_center_panel, self.window, self._trigger_second_equity_chart
        )

        SettingsUIHelper.setup_left_panel(self.main_left_panel, self)
        ComparerUIHelper.setup_ui(self.main_right_panel, self)
        OptimizerUIHelper.setup_ui(self.main_opt_panel, self)

        init_is_second = (self.window.combo_position_mode.currentText() == "Tylko Drugie Pozycje")
        OptimizerUIHelper.sync_position_mode(self, init_is_second)
        self.queue_panel.sync_position_mode(init_is_second)

        self.window.btn_start.clicked.connect(self.run_backtest)
        self.queue_panel.btn_start_queue.clicked.connect(self.start_queue_process)

        # Inicjalizacja tablic buforujących godziny zamknięcia
        self.capital_hours_cache = {}
        self.ctrader_hours_cache = {}

        # Inicjalizacja tablic buforujących listy rynków
        self.capital_symbols_cache = []
        self.ctrader_symbols_cache = []
        self.window.closeEvent = self._on_close_event

    def switch_results_view(self, is_second_mode: bool):
        """Przełącza widok w zakładce Wyniki Bota pomiędzy pierwszymi a drugimi pozycjami."""
        self.results_stack.setCurrentIndex(1 if is_second_mode else 0)
        
    
    # ==========================================
    # === LOGIKA POBIERANIA ODPOWIEDNIEJ GODZINY ZAMKNIECIA ===
    # ==========================================
    def _build_current_connector(self):
        """Tworzy instancję konektora na podstawie aktualnie wpisanych danych logowania."""
        provider = self.window.combo_provider.currentText()
        if provider == "Capital":
            email = self.window.input_email.text().strip()
            api_key = self.window.input_api_key.text().strip()
            password = self.window.input_password.text().strip()
            if email and api_key and password:
                return CapitalConnector(api_key, password, email)
        elif provider == "cTrader":
            client_id = self.window.input_client_id.text().strip()
            client_secret = self.window.input_client_secret.text().strip()
            account_id = self.window.input_account_id.text().strip()
            token = self.window.input_access_token.text().strip()
            is_live = self.window.chk_is_live.isChecked()
            if client_id and client_secret and account_id and token:
                return CTraderConnector(client_id, client_secret, account_id, token, is_live)
        return None

    # def probe_market_hours_from_api(self):
    #     """Aktualizuje godziny zamknięcia po kliknięciu przycisku. Wykorzystuje tablice pamięci (Cache)."""
    #     symbol = self.window.input_symbol.text().strip().upper()
    #     timeframe = self.window.combo_timeframe.currentText()
    #     provider = self.window.combo_provider.currentText()

    #     if not symbol:
    #         QMessageBox.warning(self.window, "Brak symbolu", "Najpierw wpisz symbol rynkowy, aby pobrać godziny.")
    #         return

    #     # 1. Odczyt właściwej tablicy z pamięci podręcznej (Cache)
    #     cache_key = f"{symbol}_{timeframe}"
    #     active_cache = self.capital_hours_cache if provider == "Capital" else self.ctrader_hours_cache

    #     # 2. Sprawdzenie, czy już kiedyś pobieraliśmy ten rynek w tej sesji
    #     if cache_key in active_cache:
    #         eod_h, fri_h = active_cache[cache_key]
    #         self.window.input_close_hour.setText(str(eod_h))
    #         self.window.input_friday_close_hour.setText(str(fri_h))
    #         print(f"📦 [CACHE] Wczytano zapisane godziny z pamięci: {cache_key} -> (Dzień: {eod_h}, Piątek: {fri_h})")
    #         print(f"📊 Stan tablicy {provider}:", active_cache)
    #         return

    #     # 3. Jeśli nie ma w pamięci -> Odpytujemy API (tylko jeden proces naraz)
    #     if hasattr(self, 'probe_worker') and self.probe_worker.isRunning():
    #         return

    #     connector = self._build_current_connector()
    #     if connector is None:
    #         QMessageBox.warning(self.window, "Błąd Autoryzacji", f"Uzupełnij klucze dostępu do brokera {provider}, aby pobrać dane.")
    #         return

    #     print(f"🌐 [API] Otwieram połączenie z {provider}, aby pobrać godziny dla {symbol}...")
    #     self.window.input_close_hour.setPlaceholderText("⏳ Pobieram...")
    #     self.window.input_friday_close_hour.setPlaceholderText("⏳ Pobieram...")
        
    #     # Wyłączamy przycisk, aby nikt nie klikał 10 razy naraz
    #     if hasattr(self, 'btn_update_hours'):
    #         self.btn_update_hours.setEnabled(False)
    #         self.btn_update_hours.setText("⏳ Zaktualizuj Godziny Zamknięcia")

    #     self.probe_worker = CloseHoursProbeWorker(connector, symbol, timeframe)

    #     def on_detected(eod_h, fri_h):
    #         self.window.input_close_hour.setText(str(eod_h))
    #         self.window.input_friday_close_hour.setText(str(fri_h))
            
    #         # Zapisujemy nowy wynik do tablicy, aby przy kolejnym kliknięciu/kolejkowaniu nie pytać serwera!
    #         active_cache[cache_key] = (eod_h, fri_h)
            
    #         print(f"✅ [API] Sukces! Zapisano do tablicy {cache_key} -> (Dzień: {eod_h}, Piątek: {fri_h})")
    #         print(f"📊 Nowy stan tablicy {provider}:", active_cache)
            
    #         if hasattr(self, 'btn_update_hours'):
    #             self.btn_update_hours.setEnabled(True)
    #             self.btn_update_hours.setText("Zaktualizuj Godziny Zamknięcia")

    #     def on_failed(err):
    #         print(f"❌ [API BŁĄD] Nie udało się pobrać godzin: {err}")
    #         QMessageBox.critical(self.window, "Błąd Pobierania", f"Nie udało się pobrać godzin z serwera:\n{err}")
            
    #         self.window.input_close_hour.clear()
    #         self.window.input_friday_close_hour.clear()
            
    #         if hasattr(self, 'btn_update_hours'):
    #             self.btn_update_hours.setEnabled(True)
    #             self.btn_update_hours.setText("Zaktualizuj Godziny Zamknięcia")

    #     self.probe_worker.hours_detected.connect(on_detected)
    #     self.probe_worker.probe_failed.connect(on_failed)
    #     self.probe_worker.start()

    def probe_market_hours_from_api(self):
        """
        Zastępcza metoda przypisująca godziny zamknięcia "na sztywno" ze zdefiniowanego słownika.
        Omija odpytywanie API (na prośbę użytkownika), rozwiązując problemy z ułamkami lub dziwnymi strefami.
        """
        symbol = self.window.input_symbol.text().strip().upper()

        if not symbol:
            QMessageBox.warning(self.window, "Brak symbolu", "Najpierw wpisz symbol rynkowy, aby pobrać godziny.")
            return

        # Słownik z godzinami zamknięcia wpisanymi "na sztywno" 
        # (Zasada: Jeśli to US30, weź wartość 5, dla DE40 wartość 23, itd.)
        hardcoded_hours = {
            "US30": 5, "USTEC": 5, "US500": 5, "US2000": 5,
            "DE40": 23,
            "JP225": 15,
            "F40": 21,
            "UK100": 0,
            "STOXX50": 21,
            "SWI20": 17
        }

        # Jeśli wpisanego symbolu nie ma w słowniku, ustawimy domyślnie 21
        eod_h = hardcoded_hours.get(symbol, 21)
        fri_h = eod_h  # Na razie zakładamy, że w piątek rynek zamyka się o tej samej godzinie

        # Aktualizacja pól w UI (zakładka "Ustawienia Strategii")
        self.window.input_close_hour.setText(str(eod_h))
        self.window.input_friday_close_hour.setText(str(fri_h))
        
        print(f"📌 [HARDCODED] Ustawiono na sztywno godziny dla {symbol}: Dzień={eod_h}, Piątek={fri_h}")
    # ==========================================
    # === LOGIKA BACKTESTERA (NORMALNY + DRUGIE POZYCJE) ===
    # ==========================================
    def _trigger_equity_chart(self):
        if not hasattr(self, 'silnik') or not self.silnik.trade_history:
            QMessageBox.warning(self.window, "Błąd", "Najpierw uruchom backtest (Normalny), aby wygenerować dane!")
            return
        BacktesterUIHelper.show_equity_chart(self.silnik, self.window.input_initial_capital.text())

    def _trigger_second_equity_chart(self):
        if not hasattr(self, 'second_silnik') or not self.second_silnik.trade_history:
            QMessageBox.warning(self.window, "Błąd", "Najpierw uruchom backtest (Tylko Drugie Pozycje), aby wygenerować dane!")
            return
        SecondBacktesterUIHelper.show_equity_chart(self.second_silnik, self.window.input_initial_capital.text())

    def run_backtest(self):
        provider = self.window.combo_provider.currentText()
        self.save_credentials() 
        
        if provider == "Capital":
            email = self.window.input_email.text().strip()
            api_key = self.window.input_api_key.text().strip()
            password = self.window.input_password.text().strip()
            if not email or not api_key or not password:
                QMessageBox.warning(self.window, "Błąd", "Wypełnij dane dla Capital!")
                return
            self.connector = CapitalConnector(api_key, password, email)
            
        elif provider == "cTrader":
            client_id = self.window.input_client_id.text().strip()
            client_secret = self.window.input_client_secret.text().strip()
            account_id = self.window.input_account_id.text().strip()
            token = self.window.input_access_token.text().strip()
            is_live = self.window.chk_is_live.isChecked()
            if not account_id or not token:
                QMessageBox.warning(self.window, "Błąd", "Podaj numer konta i połącz z cTrader!")
                return
            self.connector = CTraderConnector(client_id, client_secret, account_id, token, is_live)

        try:
            settings = get_settings(self.window)
        except ValueError:
            QMessageBox.critical(self.window, "Błąd", "Wypełnij poprawnie wszystkie pola liczbowe!")
            return

        is_second_mode = (settings.get("position_mode") == "second")
        self.switch_results_view(is_second_mode)
        self.tabs.setCurrentIndex(1)

        self.window.btn_start.setText("⏳ Trwa analizowanie rynku...")
        self.window.btn_start.setEnabled(False)

        if is_second_mode:
            self.window.second_tableWidget.setRowCount(0)
            self.second_summary_table.setRowCount(0)

            self.bt_worker = SecondBacktestWorker(
                connector=self.connector,
                symbol=settings['symbol'],
                timeframe=settings['timeframe'],
                days_back=settings['days_back'],
                settings=settings
            )
            self.bt_worker.finished.connect(self._on_second_backtest_finished)
            self.bt_worker.error.connect(self._on_backtest_error)
            self.bt_worker.start()
        else:
            self.window.tableWidget.setRowCount(0)
            self.summary_table.setRowCount(0)

            self.bt_worker = BacktestWorker(
                connector=self.connector,
                symbol=settings['symbol'], 
                timeframe=settings['timeframe'], 
                days_back=settings['days_back'],
                settings=settings
            )
            self.bt_worker.finished.connect(self._on_backtest_finished)
            self.bt_worker.error.connect(self._on_backtest_error)
            self.bt_worker.start()

    def _on_backtest_finished(self, silnik, execution_time):
        self.window.btn_start.setText("🚀 START BACKTESTU")
        self.window.btn_start.setEnabled(True)
        self.silnik = silnik
        init_cap_str = self.window.input_initial_capital.text()
        BacktesterUIHelper.populate_table(self.window.tableWidget, silnik.trade_history[::-1])
        BacktesterUIHelper.populate_summary(self.summary_table, silnik, execution_time, init_cap_str)

    def _on_second_backtest_finished(self, silnik, execution_time):
        self.window.btn_start.setText("🚀 START BACKTESTU")
        self.window.btn_start.setEnabled(True)
        self.second_silnik = silnik
        init_cap_str = self.window.input_initial_capital.text()
        SecondBacktesterUIHelper.populate_table(self.window.second_tableWidget, silnik.trade_history[::-1])
        SecondBacktesterUIHelper.populate_summary(self.second_summary_table, silnik, execution_time, init_cap_str)

    def _on_backtest_error(self, err_msg):
        self.window.btn_start.setText("🚀 START BACKTESTU")
        self.window.btn_start.setEnabled(True)
        QMessageBox.critical(self.window, "Błąd Backtestu", err_msg)


    # ==========================================
    # === LOGIKA OPTYMALIZATORA ===
    # ==========================================
    def start_optimization(self):
        if not hasattr(self, 'connector') or self.connector is None:
            QMessageBox.warning(self.window, "Błąd", "Najpierw podłącz się z API (Zakładka Ustawienia Strategii)!")
            return
            
        try:
            base_settings = get_settings(self.window)
            base_settings['initial_capital'] = float(self.window.input_initial_capital.text())
            n_trials = int(self.input_n_trials.text())
            min_trades = int(self.input_min_trades.text())
        except ValueError:
            QMessageBox.critical(self.window, "Błąd", "Błędne wartości w polach głównych optymalizatora!")
            return

        opt_params = {}
        for key, (chk, i_min, i_max, i_step) in self.opt_ui_elements.items():
            if chk.isChecked():
                try:
                    step_val = float(i_step.text()) if '.' in i_step.text() else int(i_step.text())
                    min_val = float(i_min.text()) if isinstance(step_val, float) else int(i_min.text())
                    max_val = float(i_max.text()) if isinstance(step_val, float) else int(i_max.text())
                    opt_params[key] = {"min": min_val, "max": max_val, "step": step_val}
                except ValueError:
                    QMessageBox.warning(self.window, "Błąd", f"Błędne wartości Min/Max/Krok dla parametru {key}")
                    return
                    
        if not opt_params:
            QMessageBox.warning(self.window, "Błąd", "Zaznacz przynajmniej jeden parametr do optymalizacji!")
            return

        self.btn_start_opt.setText("⏳ Pobieranie danych z API...")
        self.btn_start_opt.setEnabled(False)
        self.opt_progress.setMaximum(n_trials)
        self.opt_progress.setValue(0)
        self.opt_results_table.setRowCount(0)
        QApplication.processEvents() 
        
        try:
            df_candles = self.connector.fetch_candles(
                symbol=base_settings['symbol'], timeframe=base_settings['timeframe'], days_back=base_settings['days_back']
            )
        except Exception as e:
            QMessageBox.critical(self.window, "Błąd", f"Błąd pobierania danych: {e}")
            self.btn_start_opt.setText("🤖 URUCHOM SZTUCZNĄ INTELIGENCJĘ")
            self.btn_start_opt.setEnabled(True)
            return

        self.btn_start_opt.setText("🔥 Optymalizacja w toku... (Zajmij procesorowi chwilę)")
        
        self.opt_thread = OptimizerWorker(df_candles, base_settings, opt_params, min_trades, n_trials)
        self.opt_thread.progress_update.connect(self.update_opt_progress)
        self.opt_thread.optimization_finished.connect(lambda res: OptimizerUIHelper.on_optimization_finished(self, res))
        self.opt_thread.error_occurred.connect(self.on_optimization_error)
        self.opt_thread.start()

    def update_opt_progress(self, current_trial):
        self.opt_progress.setValue(current_trial)
        maks = self.opt_progress.maximum()
        self.opt_progress.setFormat(f"Próba {current_trial} / {maks} (%p%)")

    def on_optimization_error(self, err_msg):
        QMessageBox.critical(self.window, "Błąd Optymalizacji", err_msg)
        self.btn_start_opt.setText("🤖 URUCHOM SZTUCZNĄ INTELIGENCJĘ")
        self.btn_start_opt.setEnabled(True)


    # ==========================================
    # === LOGIKA KOLEJKOWANIA ===
    # ==========================================
    def start_queue_process(self):
        if not hasattr(self, 'connector') or self.connector is None:
            QMessageBox.warning(self.window, "Błąd", "Najpierw podłącz się z API (Zakładka Ustawienia Strategii)!")
            return
            
        try:
            base_settings = get_settings(self.window)
            base_settings['initial_capital'] = float(self.window.input_initial_capital.text()) 
            n_trials = int(self.input_n_trials.text()) 
            min_trades = int(self.input_min_trades.text())
        except ValueError:
            QMessageBox.critical(self.window, "Błąd", "Masz błędy w polach liczbowych!")
            return

        opt_params = {}
        for key, (chk, i_min, i_max, i_step) in self.opt_ui_elements.items():
            if chk.isChecked():
                try:
                    step_val = float(i_step.text()) if '.' in i_step.text() else int(i_step.text())
                    min_val = float(i_min.text()) if isinstance(step_val, float) else int(i_min.text())
                    max_val = float(i_max.text()) if isinstance(step_val, float) else int(i_max.text())
                    opt_params[key] = {"min": min_val, "max": max_val, "step": step_val}
                except ValueError: return

        if not opt_params:
            QMessageBox.warning(self.window, "Błąd", "Zaznacz w zakładce Optymalizator AI parametry (np. TP, SL)!")
            return

        try:
            queue_config = {
                'hour_min': int(self.queue_panel.input_hour_start.text()),
                'hour_max': int(self.queue_panel.input_hour_end.text()),
                'hour_step': int(self.queue_panel.inp_h_step.text()),
                'min_min': int(self.queue_panel.inp_m_min.text()),
                'min_max': int(self.queue_panel.inp_m_max.text()),
                'min_step': int(self.queue_panel.inp_m_step.text()),
                'candle_min': int(self.queue_panel.inp_c_min.text()),
                'candle_max': int(self.queue_panel.inp_c_max.text()),
                'candle_step': int(self.queue_panel.inp_c_step.text()),
                'top_n': int(self.queue_panel.input_top_n.text())
            }
        except ValueError:
            QMessageBox.critical(self.window, "Błąd", "Błędne wartości zakresów w kolejkowaniu!")
            return

        self.queue_panel.btn_start_queue.setText("⏳ Pobieranie danych...")
        self.queue_panel.btn_start_queue.setEnabled(False)
        QApplication.processEvents()
        
        try:
            df_candles = self.connector.fetch_candles(symbol=base_settings['symbol'], timeframe=base_settings['timeframe'], days_back=base_settings['days_back'])
        except Exception as e:
            QMessageBox.critical(self.window, "Błąd", f"Błąd pobierania danych: {e}")
            self.queue_panel.btn_start_queue.setEnabled(True)
            self.queue_panel.btn_start_queue.setText("⏳ ROZPOCZNIJ NOCNE KOLEJKOWANIE")
            return

        self.queue_panel.btn_start_queue.setText("🔥 NOCNA ZMIANA PRACUJE...")
        self.queue_panel.progress_optuna.setMaximum(n_trials)
        
        self.q_worker = QueueWorker(df_candles, base_settings, opt_params, queue_config, n_trials, min_trades, self.get_app_dir())
        
        self.q_worker.progress_queue_update.connect(
            lambda cur, tot, msg: (self.queue_panel.progress_queue.setMaximum(tot),
                                   self.queue_panel.progress_queue.setValue(cur),
                                   self.queue_panel.lbl_queue_status.setText(msg))
        )
        self.q_worker.progress_optuna_update.connect(self.queue_panel.progress_optuna.setValue)
        
        def on_finished(save_path):
            self.queue_panel.btn_start_queue.setEnabled(True)
            self.queue_panel.btn_start_queue.setText("⏳ ROZPOCZNIJ NOCNE KOLEJKOWANIE")
            QMessageBox.information(self.window, "Zakończono", f"Zakończono wszystkie pętle!\nWyniki zapisane bezpiecznie w:\n{save_path}")
            
        def on_error(err):
            self.queue_panel.btn_start_queue.setEnabled(True)
            QMessageBox.critical(self.window, "Błąd Kolejki", err)

        self.q_worker.finished_all.connect(on_finished)
        self.q_worker.error_occurred.connect(on_error)
        self.q_worker.start()


    # ==========================================
    # === ZARZĄDZANIE KONTEM (API / cTrader) ===
    # ==========================================
    def run_auto_auth(self):
        c_id = self.window.input_client_id.text().strip()
        c_sec = self.window.input_client_secret.text().strip()
        if not c_id or not c_sec:
            QMessageBox.warning(self.window, "Błąd", "Wprowadź Client ID i Secret, aby użyć autoryzacji 1-Click.")
            return
            
        self.btn_auto_auth.setText("⏳ Oczekiwanie na przeglądarkę...")
        self.btn_auto_auth.setEnabled(False)
        self.auth_thread = OAuthWorker(c_id, c_sec)
        self.auth_thread.token_received.connect(self.on_token_success)
        self.auth_thread.error_occurred.connect(self.on_token_error)
        self.auth_thread.start()

    def on_token_success(self, token):
        self.window.input_access_token.setText(token)
        self.btn_auto_auth.setText("🔑 POŁĄCZ Z CTRADER")
        self.btn_auto_auth.setEnabled(True)
        QMessageBox.information(self.window, "Sukces", "Token wygenerowany i wstawiony automatycznie!")

    def on_token_error(self, err):
        self.btn_auto_auth.setText("🔑 POŁĄCZ Z CTRADER")
        self.btn_auto_auth.setEnabled(True)
        QMessageBox.critical(self.window, "Błąd", f"Nie udało się połączyć:\n{err}")

    def load_symbols_to_autocomplete(self):
        from PySide6.QtWidgets import QCompleter
        
        provider = self.window.combo_provider.currentText()
        
        # 1. Sprawdzamy czy mamy już rynki w pamięci aplikacji
        active_cache = self.capital_symbols_cache if provider == "Capital" else self.ctrader_symbols_cache
        
        if active_cache:
            # Jeśli tablica nie jest pusta, ładujemy completera od razu i przerywamy funkcję
            completer = QCompleter(active_cache)
            completer.setCaseSensitivity(Qt.CaseInsensitive)
            completer.popup().setStyleSheet("""
                QListView { background-color: #22222b; color: white; border: 1px solid #3b82f6; }
                QListView::item:selected { background-color: #3b82f6; }
            """)
            self.window.input_symbol.setCompleter(completer)
            self.window.input_symbol.clear()
            self.window.input_symbol.setPlaceholderText("Zacznij pisać (np. US...)")
            print(f"📦 [CACHE] Wczytano {len(active_cache)} rynków bezpośrednio z pamięci dla: {provider}")
            return
            
        # 2. Tablica jest pusta (pierwsze kliknięcie po odpaleniu programu) -> Pobieramy z API
        if hasattr(self, 'btn_fetch_symbols'):
            self.btn_fetch_symbols.setText("⏳ Zaciąganie...")
            self.btn_fetch_symbols.setEnabled(False)
        QApplication.processEvents() 
        
        try:
            connector = self._build_current_connector()
            if connector is None:
                QMessageBox.warning(self.window, "Błąd", "Najpierw uzupełnij klucze dla wybranego brokera po lewej stronie!")
                return
                
            symbols = connector.get_all_symbols()
            
            if symbols:
                # Zapisujemy rynki do tablicy na przyszłość!
                if provider == "Capital":
                    self.capital_symbols_cache = symbols
                else:
                    self.ctrader_symbols_cache = symbols
                    
                completer = QCompleter(symbols)
                completer.setCaseSensitivity(Qt.CaseInsensitive)
                completer.popup().setStyleSheet("""
                    QListView { background-color: #22222b; color: white; border: 1px solid #3b82f6; }
                    QListView::item:selected { background-color: #3b82f6; }
                """)
                self.window.input_symbol.setCompleter(completer)
                self.window.input_symbol.clear()
                self.window.input_symbol.setPlaceholderText("Zacznij pisać (np. US...)")
                QMessageBox.information(self.window, "Gotowe!", f"Pomyślnie zassano {len(symbols)} symboli. Zapisano w pamięci podręcznej.")
            else:
                QMessageBox.warning(self.window, "Błąd", "Nie udało się pobrać listy lub API zwróciło pusty wynik.")
        except Exception as e:
            QMessageBox.critical(self.window, "Błąd", str(e))
        finally:
            if hasattr(self, 'btn_fetch_symbols'):
                self.btn_fetch_symbols.setText("Zaciągnij rynki")
                self.btn_fetch_symbols.setEnabled(True)

    # ==========================================
    # === PLIKI I KONFIGURACJE ===
    # ==========================================
    def get_app_dir(self):
        base_dir = os.getenv('APPDATA') if os.name == 'nt' else os.path.expanduser('~')
        app_dir = os.path.join(base_dir, 'AutorskiBacktester')
        os.makedirs(app_dir, exist_ok=True)
        return app_dir

    def load_credentials(self):
        config_file = os.path.join(self.get_app_dir(), "config.json")
        if os.path.exists(config_file):
            try:
                with open(config_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.window.input_email.setText(data.get("email", ""))
                    self.window.input_api_key.setText(data.get("api_key", ""))
                    self.window.input_password.setText(data.get("password", ""))
                    self.window.input_account_id.setText(data.get("account_id", ""))
                    self.window.input_access_token.setText(data.get("access_token", ""))
                    self.window.combo_provider.setCurrentText(data.get("last_provider", "Capital"))
                    self.window.chk_is_live.setChecked(data.get("is_live", False))
            except: pass

    def save_credentials(self):
        config_file = os.path.join(self.get_app_dir(), "config.json")
        try:
            data = {
                "email": self.window.input_email.text().strip(),
                "api_key": self.window.input_api_key.text().strip(),
                "password": self.window.input_password.text().strip(),
                "account_id": self.window.input_account_id.text().strip(),
                "access_token": self.window.input_access_token.text().strip(),
                "last_provider": self.window.combo_provider.currentText(),
                "is_live": self.window.chk_is_live.isChecked()
            }
            with open(config_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=4)
        except: pass

    def _on_close_event(self, event):
        for attr in ('bt_worker', 'opt_thread', 'q_worker', 'auth_thread'):
            worker = getattr(self, attr, None)
            if worker is not None and worker.isRunning():
                reply = QMessageBox.question(
                    self.window,
                    "Trwa operacja w tle",
                    "Backtest lub optymalizacja nadal pracuje. Czy na pewno zamknąć program?",
                    QMessageBox.Yes | QMessageBox.No
                )
                if reply == QMessageBox.No:
                    event.ignore()
                    return
                worker.terminate()
                worker.wait(1000)
        event.accept()