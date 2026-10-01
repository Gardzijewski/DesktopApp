import sys
import os
import time
import json
import matplotlib.pyplot as plt
from PySide6.QtWidgets import (QApplication, QMessageBox, QHeaderView, QTableWidgetItem, 
                               QTableWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, 
                               QFileDialog, QMainWindow, QWidget, QFrame, QScrollArea,
                               QFormLayout, QComboBox, QLineEdit, QCheckBox,
                               QTabWidget) 
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
import pandas as pd
from comparer import Comparer
from settings_parser import get_settings
from data_fetcher import CapitalConnector
from backtester import Backtester
from PySide6.QtCore import QThread, Signal
from optimizer import StrategyOptimizer
from PySide6.QtWidgets import QProgressBar 
import webbrowser
import requests
from urllib.parse import urlparse, parse_qs
from http.server import BaseHTTPRequestHandler, HTTPServer


class OptimizerWorker(QThread):
    progress_update = Signal(int)
    optimization_finished = Signal(list)
    error_occurred = Signal(str)

    def __init__(self, df_candles, base_settings, opt_params, min_trades, n_trials):
        super().__init__()
        self.df_candles = df_candles
        self.base_settings = base_settings
        self.opt_params = opt_params
        self.min_trades = min_trades
        self.n_trials = n_trials

    def run(self):
        try:
            # 1. PRZYGOTOWANIE MACIERZY (RAZ NA ZAWSZE, POZA PĘTLĄ OPTUNY!)
            import pandas as pd
            df = self.df_candles.copy()
            
            # Wyciąganie czasu i flag
            df['Minute'] = df.index.minute
            df['Hour'] = df.index.hour
            df['Day'] = df.index.day
            df['Month'] = df.index.month
            df['Year'] = df.index.year
            df['IsFriday'] = (df.index.weekday == 4).astype(int)
            
            # Odcięcie historii
            use_days_limit = self.base_settings.get('use_days_limit', True)
            days_back = int(self.base_settings['days_back'])
            if use_days_limit:
                limit_time = df.index.max() - pd.Timedelta(days=days_back)
                df_filtered = df[df.index >= limit_time]
            else:
                df_filtered = df

            # Tworzymy surową tablicę NumPy
            core_matrix = df_filtered[['Minute','Hour','Day','Month','Year', 'Open', 'Close', 'High', 'Low', 'IsFriday']].to_numpy()

            # 2. PODZIAŁ 70/30 (IN-SAMPLE / OUT-OF-SAMPLE)
            total_rows = len(core_matrix)
            split_idx = int(total_rows * 0.7)
            
            core_matrix_is = core_matrix[:split_idx]
            core_matrix_oos = core_matrix[split_idx:]

            # 3. TRENOWANIE SZTUCZNEJ INTELIGENCJI
            opt = StrategyOptimizer(
                df_candles=core_matrix_is, # Przekazujemy CZYSTY NumPy
                base_settings=self.base_settings,
                opt_params=self.opt_params,
                min_trades=self.min_trades,
                n_trials=self.n_trials
            )
            
            def prog_callback(current_trial):
                self.progress_update.emit(current_trial)

            results = opt.run_optimization(progress_callback=prog_callback)
            
            # 4. WALIDACJA NA PEŁNYM OKRESIE (100% DANYCH)
            # 4. WALIDACJA NA PEŁNYM OKRESIE (GŁÓWNY SILNIK Z UWZGLĘDNIENIEM SPREADU)
            from backtester import Backtester
            
            for res in results:
                test_settings = self.base_settings.copy()
                test_settings.update(res['params'])
                test_settings['candle_count'] = str(test_settings['candle_count'])
                
                tester = Backtester(self.df_candles, test_settings)
                tester.backtest()
                
                # --- INTELIGENTNE POBIERANIE WYNIKÓW Z GŁÓWNEGO SILNIKA ---
                summary = tester.get_summary_table()
                glowne_zielone = summary.get("Główne Wygrane", 0) + summary.get("Drugie Wygrane", 0)
                glowne_czerwone = summary.get("Główne Straty", 0) + summary.get("Drugie Straty", 0)
                eod_zielone = summary.get("Wygrane (EOD)", 0)
                eod_czerwone = summary.get("Straty (EOD)", 0)
                
                # Prawdziwy Win Rate BEZ szumu z EOD
                total_glowne = glowne_zielone + glowne_czerwone
                win_rate = (glowne_zielone / total_glowne * 100) if total_glowne > 0 else 0
                
                init_cap = float(self.base_settings.get('initial_capital', 100000))
                running_profit = 0.0
                max_dd = 0.0
                total_profit = 0.0
                completed_trades = 0
                
                for trade in tester.trade_history:
                    if trade.get('profit') is not None:
                        profit = float(trade['profit'])
                        running_profit += profit
                        total_profit += profit
                        completed_trades += 1
                        
                        
                            
                        # NOWA LOGIKA: Sprawdzamy tylko spadki poniżej kapitału początkowego
                        current_balance = init_cap + running_profit
                        if current_balance < init_cap:
                            current_drop = init_cap - current_balance
                            if current_drop > max_dd:
                                max_dd = current_drop
                            
                # Złożenie ostatecznych metryk
                final_capital = init_cap + total_profit
                dd_pct = (max_dd / init_cap) * 100 if init_cap > 0 else 0
                avg_profit = total_profit / completed_trades if completed_trades > 0 else 0
                
                
                # Zapisujemy do słownika (tabela odczyta to automatycznie)
                res['full_init_cap'] = init_cap
                res['full_final_cap'] = final_capital
                res['full_dd_pct'] = dd_pct
                res['full_avg_profit'] = avg_profit
                res['full_win_rate'] = win_rate
                res['full_tp_sl'] = f"{glowne_zielone}/{glowne_czerwone}|{eod_zielone}/{eod_czerwone}"

                results.sort(key=lambda x: x.get('full_avg_profit', 0), reverse=True)
                
            self.optimization_finished.emit(results)
            
        except Exception as e:
            import traceback
            self.error_occurred.emit(str(e) + "\n" + traceback.format_exc())

class OAuthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        query = parse_qs(urlparse(self.path).query)
        if 'code' in query:
            self.server.auth_code = query['code'][0]
            # Wysyłamy ładny komunikat do przeglądarki szefa
            self.send_response(200)
            self.send_header('Content-type', 'text/html')
            self.end_headers()
            html = """
            <html>
            <body style="background-color:#121215; color:#00e676; display:flex; justify-content:center; align-items:center; height:100vh; font-family:sans-serif;">
                <div style="text-align:center;">
                    <h1> Sukces! Autoryzacja zakonczona.</h1>
                </div>
            </body>
            </html>
            """
            self.wfile.write(html.encode('utf-8'))
        else:
            self.send_response(400)
            self.end_headers()

class OAuthWorker(QThread):
    token_received = Signal(str)
    error_occurred = Signal(str)

    def __init__(self, client_id, client_secret):
        super().__init__()
        self.client_id = client_id
        self.client_secret = client_secret

    def run(self):
        try:
            # 1. Startujemy ukryty mini-serwer na porcie 8080
            server = HTTPServer(('localhost', 8080), OAuthHandler)
            
            # 2. Otwieramy szefowi przeglądarkę
            auth_url = f"https://openapi.ctrader.com/apps/auth?client_id={self.client_id}&redirect_uri=http://localhost:8080/&scope=trading"
            webbrowser.open(auth_url)
            
            # 3. Czekamy na DOKŁADNIE JEDNĄ odpowiedź od przeglądarki
            server.handle_request()
            code = getattr(server, 'auth_code', None)
            server.server_close() # Zamykamy serwer od razu
            
            if not code:
                raise ValueError("Nie otrzymano kodu autoryzacji.")
                
            # 4. Wymieniamy kod na Token (w tle)
            token_url = "https://openapi.ctrader.com/oauth/v2/token"
            data = {
                "grant_type": "authorization_code",
                "code": code,
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "redirect_uri": "http://localhost:8080/"
            }
            resp = requests.post(token_url, data=data).json()
            
            if "accessToken" in resp:
                self.token_received.emit(resp["accessToken"])
            else:
                self.error_occurred.emit(str(resp))
                
        except Exception as e:
            self.error_occurred.emit(str(e))

class BacktesterApp:
    def __init__(self):
        self.window = QMainWindow()
        self.window.setWindowTitle("Autorski Backtester - Python Edition 01.10.2026")
        self.window.resize(1200, 800)

        
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet("""
            QTabBar::tab { background-color: #3a3a3a; padding: 10px 20px; margin-right: 2px; font-weight: bold; }
            QTabBar::tab:selected { background-color: #00509e; }
        """)
        self.window.setCentralWidget(self.tabs)

        # 4 glowne panele
        self.main_left_panel = QFrame()
        self.main_center_panel = QFrame()
        self.main_right_panel = QFrame()
        self.main_opt_panel = QFrame() # NOWY PANEL OPTYMALIZATORA

        # kazdy panel to 1 zakladka
        self.tabs.addTab(self.main_left_panel, "⚙️ Ustawienia Strategii")
        self.tabs.addTab(self.main_center_panel, "📊 Wyniki Bota")
        self.tabs.addTab(self.main_right_panel, "🔍 Porównywarka TV")
        self.tabs.addTab(self.main_opt_panel, "🤖 Optymalizator AI") # NOWA ZAKŁADKA

        self.connector = None

        # 3. Inicjalizacja wszystkich paneli 
        self.setup_left_panel()  
        self.setup_tables()
        self.setup_comparer_ui()
        self.setup_optimizer_tab() # INICJALIZACJA NOWEGO UI
        
        self.window.btn_start.clicked.connect(self.run_backtest)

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

    def setup_optimizer_tab(self):
        """Buduje UI dla zakładki Optymalizatora ze scrollem"""
        main_layout = QVBoxLayout(self.main_opt_panel)
        main_layout.setSpacing(10)
        
        # --- SCROLL AREA DLA PARAMETRÓW ---
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        
        scroll_content = QWidget()
        layout = QVBoxLayout(scroll_content)
        layout.setSpacing(15)
        
        # --- SEKCJA GŁÓWNA USTAWIEŃ ---
        top_layout = QHBoxLayout()
        form_layout = QFormLayout()
        
        self.input_n_trials = QLineEdit("500")
        form_layout.addRow("Liczba prób:", self.input_n_trials)
        
        self.input_min_trades = QLineEdit("100")
        form_layout.addRow("Min. liczba transakcji:", self.input_min_trades)
        
        top_layout.addLayout(form_layout)
        top_layout.addStretch()
        layout.addLayout(top_layout)
        
        # --- SEKCJA PARAMETRÓW DO OPTYMALIZACJI ---
        lbl = QLabel("Wybierz parametry do optymalizacji (Min / Max / Krok):")
        lbl.setObjectName("sectionHeader")
        layout.addWidget(lbl)
        
        # Słownik przechowujący referencje do pól UI
        self.opt_ui_elements = {}
        
        def add_opt_row(label, param_key, def_min, def_max, def_step):
            row_layout = QHBoxLayout()
            chk = QCheckBox(label)
            inp_min = QLineEdit(def_min)
            inp_max = QLineEdit(def_max)
            inp_step = QLineEdit(def_step)
            
            inp_min.setFixedWidth(60)
            inp_max.setFixedWidth(60)
            inp_step.setFixedWidth(60)
            
            row_layout.addWidget(chk)
            row_layout.addWidget(QLabel("Min:"))
            row_layout.addWidget(inp_min)
            row_layout.addWidget(QLabel("Max:"))
            row_layout.addWidget(inp_max)
            row_layout.addWidget(QLabel("Krok:"))
            row_layout.addWidget(inp_step)
            row_layout.addStretch()
            
            layout.addLayout(row_layout)
            self.opt_ui_elements[param_key] = (chk, inp_min, inp_max, inp_step)
        
        # 1. Czas startu i struktura kanału
        add_opt_row("Godzina startu", "start_hour", "8", "12", "1")
        add_opt_row("Minuta startu", "start_minute", "0", "45", "5")
        add_opt_row("Liczba świec do kanału", "candle_count", "1", "6", "1")
        add_opt_row("Czas trwania kanału (min)", "channel_duration", "240", "480", "60")
        add_opt_row("Min. wysokość kanału", "min_candle_height", "40", "100", "10")
        add_opt_row("Max. wysokość kanału", "max_candle_height", "200", "1000", "100")
        
        # 2. Główna logika zarządzania ryzykiem
        add_opt_row("Dystans 1-szej poz. (%)", "first_trade_percent", "0", "50", "5")
        add_opt_row("Take Profit (%)", "take_profit", "50", "200", "10")
        add_opt_row("Stop Loss (%)", "stop_loss", "0", "100", "10")
        
        # 3. Logika drugiej pozycji
        add_opt_row("Dystans 2-giej poz. (%)", "second_trade_percent", "0", "50", "5")
        add_opt_row("Stawka 2-giej poz. (% 1-szej)", "second_trade_stake", "0", "100", "10")
        
        # 4. Zamykanie sesji
        add_opt_row("Godzina zamknięcia (EOD)", "close_hour", "20", "23", "1")
        add_opt_row("Godzina zamknięcia (Piątek)", "friday_close_hour", "20", "23", "1")
        
        # 5. Systematyka mnożników (Martyngał)
        add_opt_row("Mnożnik po 1 stracie", "multiplier_1", "1", "4", "1")
        add_opt_row("Mnożnik po 2 stratach", "multiplier_2", "1", "4", "1")
        add_opt_row("Mnożnik po 3 stratach", "multiplier_3", "1", "4", "1")
        add_opt_row("Mnożnik po 4 stratach", "multiplier_4", "1", "4", "1")
        add_opt_row("Mnożnik po 5 stratach", "multiplier_5", "1", "4", "1")

        layout.addStretch() # Dopycha na górę
        scroll.setWidget(scroll_content)
        main_layout.addWidget(scroll) # Dodajemy scrolla do głównego widoku
        
        # --- PASEK POSTĘPU I PRZYCISK (POZA SCROLLEM - STATYCZNE) ---
        self.opt_progress = QProgressBar()
        self.opt_progress.setValue(0)
        self.opt_progress.setTextVisible(True)
        self.opt_progress.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(self.opt_progress)
        
        self.btn_start_opt = QPushButton("🤖 URUCHOM SZTUCZNĄ INTELIGENCJĘ")
        self.btn_start_opt.setObjectName("btnOpt")
        self.btn_start_opt.clicked.connect(self.start_optimization)
        main_layout.addWidget(self.btn_start_opt)
        
        # --- TABELA WYNIKÓW (POZA SCROLLEM - STATYCZNE) ---
        self.opt_results_table = QTableWidget()
        self.opt_results_table.setColumnCount(7) 
        self.opt_results_table.setHorizontalHeaderLabels([
            "Kapitał Początkowy", 
            "Max obsuniecie od kapitalu poczatkowego", 
            "Średni Zysk", 
            "Win Rate", 
            "Główne i koniec dnia i TP/SL",
            "Kapitał Końcowy", 
            "Kopiuj ustawienia"
        ])
        self.opt_results_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.opt_results_table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeToContents) # Dopasowanie do ostatniej
        self.opt_results_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.opt_results_table.verticalHeader().setVisible(False)
        self.opt_results_table.setMinimumHeight(200)
        
        # PODPIĘCIE KLIKNIĘCIA DO KOPIOWANIA
        main_layout.addWidget(self.opt_results_table)

    def start_optimization(self):
        """Zbiera dane z UI i odpala wątek Optuny"""
        # 1. Zbieranie bazy (musimy mieć połączonego connectora)
        if not hasattr(self, 'connector') or self.connector is None:
            provider = self.window.combo_provider.currentText()
            
            if provider == "Capital":
                email = self.window.input_email.text().strip()
                api_key = self.window.input_api_key.text().strip()
                password = self.window.input_password.text().strip()
                if not email or not api_key:
                    QMessageBox.warning(self.window, "Błąd", "Wypełnij dane API w lewym panelu!")
                    return
                self.connector = CapitalConnector(api_key, password, email)
                
            elif provider == "cTrader":
                client_id = self.window.input_client_id.text().strip()
                client_secret = self.window.input_client_secret.text().strip()
                account_id = self.window.input_account_id.text().strip()
                token = self.window.input_access_token.text().strip()
                if not client_id or not token:
                    QMessageBox.warning(self.window, "Błąd", "Wypełnij klucze cTrader w lewym panelu!")
                    return
                from data_fetcher import CTraderConnector
                self.connector = CTraderConnector(client_id, client_secret, account_id, token)
            
        try:
            base_settings = get_settings(self.window)
            base_settings['initial_capital'] = float(self.window.input_initial_capital.text()) # Wstrzykujemy kapitał
            n_trials = int(self.input_n_trials.text())
            min_trades = int(self.input_min_trades.text())
        except ValueError:
            QMessageBox.critical(self.window, "Błąd", "Błędne wartości w polach głównych optymalizatora!")
            return

        # 2. Tworzenie słownika optymalizacyjnego
        opt_params = {}
        for key, (chk, i_min, i_max, i_step) in self.opt_ui_elements.items():
            if chk.isChecked():
                try:
                    # Rzutujemy na int lub float w zależności od stepu (Optuna tego wymaga)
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

        # 3. Pobieranie danych
        self.btn_start_opt.setText("⏳ Pobieranie danych z API...")
        self.btn_start_opt.setEnabled(False)
        self.opt_progress.setMaximum(n_trials)
        self.opt_progress.setValue(0)
        self.opt_results_table.setRowCount(0)
        QApplication.processEvents() # Odświeżenie UI
        
        try:
            df_candles = self.connector.fetch_candles(
                symbol=base_settings['symbol'], 
                timeframe=base_settings['timeframe'], 
                days_back=base_settings['days_back']
            )
        except Exception as e:
            QMessageBox.critical(self.window, "Błąd", f"Błąd pobierania danych: {e}")
            self.btn_start_opt.setText("🤖 URUCHOM SZTUCZNĄ INTELIGENCJĘ")
            self.btn_start_opt.setEnabled(True)
            return

        # 4. Odpalenie Wątku w tle (Zabezpieczenie UI przed Freezem)
        self.btn_start_opt.setText("🔥 Optymalizacja w toku... (Zajmij procesorowi chwilę)")
        
        self.opt_thread = OptimizerWorker(df_candles, base_settings, opt_params, min_trades, n_trials)
        self.opt_thread.progress_update.connect(self.update_opt_progress)
        self.opt_thread.optimization_finished.connect(self.on_optimization_finished)
        self.opt_thread.error_occurred.connect(self.on_optimization_error)
        
        self.opt_thread.start()

    def show_equity_chart(self):
        """Generuje interaktywny wykres kapitału z podglądem daty po najechaniu myszką."""
        if not hasattr(self, 'silnik') or not self.silnik.trade_history:
            QMessageBox.warning(self.window, "Błąd", "Najpierw uruchom backtest, aby wygenerować dane!")
            return

        import matplotlib.pyplot as plt

        # Pobieramy kapitał początkowy
        try:
            equity = float(self.window.input_initial_capital.text())
        except:
            equity = 100000.0

        equity_curve = [equity]
        dates = ["Start"] # Lista przechowująca daty równolegle do kapitału

        # Budowanie krzywej kapitału transakcja po transakcji
        for trade in self.silnik.trade_history:
            if trade.get('profit') is not None:
                equity += float(trade['profit'])
                equity_curve.append(equity)
                dates.append(trade['date']) # Pobieranie daty z historii

        # Ustawienia stylu
        plt.style.use('dark_background')
        fig, ax = plt.subplots(figsize=(10, 6))
        fig.canvas.manager.set_window_title('Analiza Ryzyka - Krzywa Kapitału')
        
        # Rysowanie głównej linii (zapisujemy obiekt linii do zmiennej, by móc ją śledzić)
        line, = ax.plot(equity_curve, color='#00e676', linewidth=2.5)
        
        ax.set_title("Krzywa Aktualnego Kapitału", fontsize=14, fontweight='bold', pad=15)
        ax.set_xlabel("Numer Transakcji")
        ax.set_ylabel("Stan Konta ($)")
        ax.grid(color='#2b2b36', linestyle='--', linewidth=0.5)

        # Tworzenie "dymka" z informacją (domyślnie ukrytego)
        annot = ax.annotate(
            "", xy=(0,0), xytext=(15, 15),
            textcoords="offset points",
            bbox=dict(boxstyle="round4,pad=0.5", fc="#22222b", ec="#3b82f6", lw=1.5),
            color="white", fontsize=10, fontweight="bold",
            arrowprops=dict(arrowstyle="->", color="#3b82f6")
        )
        annot.set_visible(False)

        # Funkcja aktualizująca tekst w dymku na podstawie pozycji myszki
        def update_annot(ind):
            x, y = line.get_data()
            index = ind["ind"][0] # Pobranie najbliższego punktu na wykresie
            annot.xy = (x[index], y[index])
            
            text = f"Data: {dates[index]}\nKapitał: {y[index]:.2f} $"
            annot.set_text(text)
            
            # --- ZABEZPIECZENIE PRZED WYCHODZENIEM ZA EKRAN ---
            xlim = ax.get_xlim()
            # Sprawdzamy, czy punkt jest w prawej połowie osi X
            if x[index] > (xlim[0] + xlim[1]) / 2:
                annot.set_position((-15, 15)) # Przesuwamy w lewo i do góry
                annot.set_ha('right')         # Tekst przyciągnięty do prawej krawędzi
            else:
                annot.set_position((15, 15))  # Przesuwamy w prawo i do góry
                annot.set_ha('left')          # Tekst przyciągnięty do lewej krawędzi

        # Funkcja reagująca na ruch myszki po wykresie
        def hover(event):
            vis = annot.get_visible()
            if event.inaxes == ax:
                cont, ind = line.contains(event)
                if cont:
                    update_annot(ind)
                    annot.set_visible(True)
                    fig.canvas.draw_idle()
                else:
                    if vis:
                        annot.set_visible(False)
                        fig.canvas.draw_idle()

        # Podpięcie naszego nasłuchiwacza do okna Matplotlib
        fig.canvas.mpl_connect("motion_notify_event", hover)

        plt.tight_layout()
        plt.show()

    def update_opt_progress(self, current_trial):
        """Aktualizuje pasek postępu (wywoływane przez QThread)"""
        self.opt_progress.setValue(current_trial)
        maks = self.opt_progress.maximum()
        # Wymusza na QProgressBar pokazanie niestandardowego tekstu
        self.opt_progress.setFormat(f"Próba {current_trial} / {maks} (%p%)")

    def on_optimization_error(self, err_msg):
        """Obsługa błędu krytycznego z wątku Optuny"""
        QMessageBox.critical(self.window, "Błąd Optymalizacji", f"Błąd JIT/Optuny:\n{err_msg}")
        self.btn_start_opt.setText("🤖 URUCHOM SZTUCZNĄ INTELIGENCJĘ")
        self.btn_start_opt.setEnabled(True)

    def on_optimization_finished(self, results):
        """Wyświetla TOP 20 po zakończeniu pracy QThread"""
        self.btn_start_opt.setText("🤖 URUCHOM SZTUCZNĄ INTELIGENCJĘ")
        self.btn_start_opt.setEnabled(True)
        self.opt_progress.setValue(self.opt_progress.maximum())
        
        if not results:
            QMessageBox.information(self.window, "Koniec", "Żadna konfiguracja nie przebiła minimalnego progu transakcji.")
            return
            
        self.opt_results_table.setRowCount(len(results))
        for row, res in enumerate(results):
            # 1. Kapitał Początkowy
            item_init = QTableWidgetItem(f"{res.get('full_init_cap', 0):.2f} $")
            
            # 2. Max Drawdown % (Zawsze czerwony dla ostrzeżenia)
            item_dd = QTableWidgetItem(f"{res.get('full_dd_pct', 0):.2f} %")
            item_dd.setForeground(QColor(255, 100, 100))
            
            # 3. Średni Zysk
            item_avg = QTableWidgetItem(f"{res.get('full_avg_profit', 0):.2f} $")
            item_avg.setForeground(QColor(0, 255, 0) if res.get('full_avg_profit', 0) > 0 else QColor(255, 0, 0))
            
            # 4. Win Rate
            item_wr = QTableWidgetItem(f"{res.get('full_win_rate', 0):.2f} %")
            item_wr.setTextAlignment(Qt.AlignCenter)
            
            # 5. Stosunek Główne / EOD / TP SL
            wl_str = str(res.get('full_tp_sl', '-|-'))
            if "|" in wl_str:
                glowne_str, eod_str = wl_str.split("|")
                glowne_zielone, glowne_czerwone = glowne_str.split("/")
                eod_zielone, eod_czerwone = eod_str.split("/")
            else:
                glowne_zielone, glowne_czerwone = "-", "-"
                eod_zielone, eod_czerwone = "-", "-"
            
            # Pobieramy surowe wartości dla TP/SL
            tp_raw = float(res['params'].get('take_profit', self.window.input_take_profit.text()))
            sl_raw = float(res['params'].get('stop_loss', self.window.input_stop_loss.text()))
            entry_dist = float(res['params'].get('first_trade_percent', self.window.input_first_trade_percent.text()))
            
            real_tp = tp_raw - entry_dist
            real_sl = sl_raw + entry_dist
            
            html_text = f"""
            <div style='text-align: center;'>
                <!-- Główne -->
                <span title='Główne Wygrane' style='color: #00e676; font-weight: bold; font-size: 14px;'>{glowne_zielone}</span>
                <span style='color: #9ca3af; font-weight: bold; font-size: 14px;'> / </span>
                <span title='Główne Straty' style='color: #ff4444; font-weight: bold; font-size: 14px;'>{glowne_czerwone}</span>
                
                <span style='color: #9ca3af; font-size: 13px;'> &nbsp; i &nbsp; </span>
                
                <!-- EOD (nieco mniejsze i w pastelowych barwach) -->
                <span title='Wygrane EOD' style='color: #a7f3d0; font-weight: bold; font-size: 12px;'>{eod_zielone}</span>
                <span style='color: #9ca3af; font-weight: bold; font-size: 12px;'> / </span>
                <span title='Straty EOD' style='color: #fca5a5; font-weight: bold; font-size: 12px;'>{eod_czerwone}</span>
                
                <span style='color: #9ca3af; font-size: 13px;'> &nbsp; i &nbsp; </span>
                
                <!-- Rzeczywisty TP/SL -->
                <span title='Rzeczywisty TP / SL' style='color: #3b82f6; font-weight: bold; font-size: 13px;'>{real_tp:g}% / {real_sl:g}%</span>
            </div>
            """
            lbl_tpsl = QLabel(html_text)
            lbl_tpsl.setAlignment(Qt.AlignCenter)
            
            dummy_item = QTableWidgetItem() # Pusta komórka jako "stelaż" dla HTML
            # Przypinamy ukryte dane parametrów (zabezpieczenie dla funkcji kopiowania)
            dummy_item.setData(Qt.UserRole, res.get('params', {})) 
            
            # 6. Kapitał Końcowy (Pogrubiony, zielony jeśli wyższy niż początkowy)
            final_cap = res.get('full_final_cap', 0)
            item_final = QTableWidgetItem(f"{final_cap:.2f} $")
            font = item_final.font()
            font.setBold(True)
            item_final.setFont(font)
            item_final.setForeground(QColor(0, 255, 0) if final_cap > res.get('full_init_cap', 0) else QColor(255, 0, 0))
            
            # 7. Przycisk Kopiowania
            btn_copy = QPushButton("📥 Skopiuj do ustawień")
            btn_copy.setObjectName("btnCopy")
            btn_copy.setCursor(Qt.PointingHandCursor)
            btn_copy.clicked.connect(lambda checked, p=res['params']: self.apply_optimized_settings(p))

            # Ustawienie 7 elementów (zmieniony indeks nr 4)
            self.opt_results_table.setItem(row, 0, item_init)
            self.opt_results_table.setItem(row, 1, item_dd)
            self.opt_results_table.setItem(row, 2, item_avg)
            self.opt_results_table.setItem(row, 3, item_wr)
            
            self.opt_results_table.setItem(row, 4, dummy_item)
            self.opt_results_table.setCellWidget(row, 4, lbl_tpsl)
            
            self.opt_results_table.setItem(row, 5, item_final)
            self.opt_results_table.setCellWidget(row, 6, btn_copy)
            
        QMessageBox.information(self.window, "Sukces!", "Optymalizacja zakończona! Koniecznie porównaj Zysk z Treningu z Zyskiem OOS.")

    def apply_optimized_settings(self, params):
        """Teleportuje zoptymalizowane parametry prosto do głównych inputów w UI"""
        
        # 1. Kompletna mapa drogowa (Klucz Optuny -> Pola tekstowe w UI)
        mapping = {
            "start_hour": self.window.input_start_hour,
            "start_minute": self.window.input_start_minute,
            "channel_duration": self.window.input_channel_duration,
            "min_candle_height": self.window.input_min_candle_height,
            "max_candle_height": self.window.input_max_candle_height,
            "first_trade_percent": self.window.input_first_trade_percent,
            "take_profit": self.window.input_take_profit,
            "stop_loss": self.window.input_stop_loss,
            "second_trade_percent": self.window.input_second_trade_percent,
            "second_trade_stake": self.window.input_second_trade_stake,
            "close_hour": self.window.input_close_hour,
            "friday_close_hour": self.window.input_friday_close_hour,
            "multiplier_1": self.window.input_multiplier_1,
            "multiplier_2": self.window.input_multiplier_2,
            "multiplier_3": self.window.input_multiplier_3,
            "multiplier_4": self.window.input_multiplier_4,
            "multiplier_5": self.window.input_multiplier_5,
        }

        # 2. Pętla wpisująca dane do okienek
        for key, value in params.items():
            if key in mapping:
                mapping[key].setText(str(value))
            elif key == "candle_count":
                for i in range(self.window.combo_candle_count.count()):
                    if str(value) in self.window.combo_candle_count.itemText(i):
                        self.window.combo_candle_count.setCurrentIndex(i)
                        break

        # 3. Kopiowanie do schowka jako bonus
        formatted_params = "\n".join([f"{k}: {v}" for k, v in params.items()])
        clipboard = QApplication.clipboard()
        clipboard.setText(formatted_params)
        
        # 4. Potwierdzenie i "Teleportacja"
        QMessageBox.information(
            self.window, 
            "Zastosowano!", 
            "Parametry zostały wczytane do Głównej Zakładki!\nMożesz teraz od razu kliknąć 'START BACKTESTU'."
        )
        self.tabs.setCurrentIndex(0)

    def get_app_dir(self):
        """Tworzy i zwraca ukryty systemowy folder aplikacji"""
        import os
        if os.name == 'nt':
            base_dir = os.getenv('APPDATA')
        else:
            base_dir = os.path.expanduser('~')
            
        app_dir = os.path.join(base_dir, 'AutorskiBacktester')
        os.makedirs(app_dir, exist_ok=True)
        return app_dir

    def load_credentials(self):
        """Pancerne wczytywanie danych logowania z ukrytego folderu."""
        import json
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
                    
                    # Przywracanie ostatnio wybranego dostawcy
                    provider = data.get("last_provider", "Capital")
                    self.window.combo_provider.setCurrentText(provider)
                    
                    # Przywracanie checkboxa LIVE
                    self.window.chk_is_live.setChecked(data.get("is_live", False))
            except Exception as e:
                print(f"⚠️ Nie udało się wczytać config.json: {e}")

    def save_credentials(self):
        """Zapisuje wszystkie dane z UI do pliku JSON."""
        import json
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
        except Exception as e:
            print(f"⚠️ Nie udało się zapisać config.json: {e}")
    

    def setup_left_panel(self):
        """Pancerne generowanie lewego panelu ustawień z nowoczesnym UX."""
        layout = QVBoxLayout(self.main_left_panel)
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

        # --- USTAWIENIA GŁÓWNE I WYBÓR DOSTAWCY ---
        form_layout.addRow(create_header("DANE LOGOWANIA"))

        # 1. TWORZENIE WSKAŹNIKA STATUSU
        self.status_label = QLabel("🔴 BRAK POŁĄCZENIA")
        self.status_label.setStyleSheet("color: #ff4444; font-weight: bold; font-size: 14px;")
        
        # Tworzymy poziomy układ, by obok rozwijanej listy zmieścił
        
        self.window.combo_provider = QComboBox()
        self.window.combo_provider.addItems(["Capital", "cTrader"])
        form_layout.addRow("Dostawca danych:", self.window.combo_provider)

        # --- KONTENER: CAPITAL ---
        self.capital_widget = QWidget()
        cap_layout = QFormLayout(self.capital_widget)
        cap_layout.setContentsMargins(0, 0, 0, 0)
        
        self.window.input_email = QLineEdit()
        self.window.input_email.setPlaceholderText("Wpisz email z Capital...")
        self.window.input_api_key = QLineEdit()
        self.window.input_api_key.setEchoMode(QLineEdit.Password)
        self.window.input_api_key.setPlaceholderText("Wpisz klucz API...")
        self.window.input_password = QLineEdit()
        self.window.input_password.setEchoMode(QLineEdit.Password)
        self.window.input_password.setPlaceholderText("Wpisz hasło...")
        
        cap_layout.addRow("Adres Email:", self.window.input_email)
        cap_layout.addRow("Klucz API:", self.window.input_api_key)
        cap_layout.addRow("Hasło:", self.window.input_password)

        # --- KONTENER: CTRADER ---
        self.ctrader_widget = QWidget()
        ctr_layout = QFormLayout(self.ctrader_widget)
        ctr_layout.setContentsMargins(0, 0, 0, 0)
        
        # Ukryte tajne klucze aplikacji
        self.window.input_client_id = QLineEdit("39619_lS3Tdr9La6Xddy66BqcUu1fSpWKLSMYAWZQLADQD7ymQjbopfi")
        self.window.input_client_id.hide() 
        self.window.input_client_secret = QLineEdit("ufufZy12zMFHadiB3ecD5kM6LsMFVaaIrHLfz6Igi6uNc1LPAd")
        self.window.input_client_secret.hide()
        
        # Ukryty checkbox LIVE (zostawiamy w kodzie jako False na sztywno, żeby nie szpecił UI)
        self.window.chk_is_live = QCheckBox()
        self.window.chk_is_live.setChecked(False)
        self.window.chk_is_live.hide()
        
        # Widoczne pola dla użytkownika
        self.window.input_account_id = QLineEdit()
        self.window.input_account_id.setPlaceholderText("Numer konta z IC Trading (np. 10112672)...")
        
        self.window.input_access_token = QLineEdit()
        self.window.input_access_token.setEchoMode(QLineEdit.Password)
        self.window.input_access_token.setPlaceholderText("Token wygeneruje się sam po kliknięciu...")
        self.window.input_access_token.setReadOnly(True)
        
        # Przycisk ląduje na samym dole, pod tokenem, tak jak w normalnych aplikacjach
        self.btn_auto_auth = QPushButton("🔑 POŁĄCZ Z CTRADER (AUTORYZUJ)")
        self.btn_auto_auth.clicked.connect(self.run_auto_auth)
        self.btn_auto_auth.setCursor(Qt.PointingHandCursor)

        ctr_layout.addRow("Account ID:", self.window.input_account_id)
        ctr_layout.addRow("Access Token:", self.window.input_access_token)
        ctr_layout.addRow(self.btn_auto_auth) # Przycisk na dole pod spodem

        form_layout.addRow(self.capital_widget)
        form_layout.addRow(self.ctrader_widget)
        self.ctrader_widget.setVisible(False)

        # --- LOGIKA PRZEŁĄCZANIA WIZUALNEGO ---
        def toggle_provider(provider_name):
            if provider_name == "Capital":
                self.capital_widget.setVisible(True)
                self.ctrader_widget.setVisible(False)
            else:
                self.capital_widget.setVisible(False)
                self.ctrader_widget.setVisible(True)
                
        self.window.combo_provider.currentTextChanged.connect(toggle_provider)

        # Reszta ustawień (Interwał) zostaje poniżej...
        form_layout.addRow(create_header("USTAWIENIA STRATEGII"))

        self.window.combo_timeframe = QComboBox()
        self.window.combo_timeframe.addItems(["5m", "10m", "15m", "30m", "1H", "4H"])
        self.window.combo_timeframe.setCurrentText("1H")
        form_layout.addRow("Interwał (Timeframe):", self.window.combo_timeframe)

        # --- Zmiana na pole z przyciskiem podpowiedzi ---
        symbol_layout = QHBoxLayout()
        symbol_layout.setContentsMargins(0, 0, 0, 0)
        
        self.window.input_symbol = QLineEdit("USTEC")
        
        self.btn_fetch_symbols = QPushButton("🔄")
        self.btn_fetch_symbols.setFixedWidth(40)
        self.btn_fetch_symbols.setToolTip("Pobierz listę rynków z cTrader")
        self.btn_fetch_symbols.clicked.connect(self.load_symbols_to_autocomplete)
        
        symbol_layout.addWidget(self.window.input_symbol)
        symbol_layout.addWidget(self.btn_fetch_symbols)
        
        form_layout.addRow("Symbol rynkowy:", symbol_layout)

        self.window.combo_candle_count = QComboBox()
        self.window.combo_candle_count.addItems(["1 świeca", "2 świece", "3 świece", "4 świece", "5 świec", "6 świec"])
        form_layout.addRow("Liczba świec do kanału:", self.window.combo_candle_count)

        self.window.chk_use_body = QCheckBox("Użyj korpusu świecy do kanału (zamiast knotów)")
        form_layout.addRow(self.window.chk_use_body)

        self.window.input_start_hour = QLineEdit("18")
        form_layout.addRow("Godzina startu strategii:", self.window.input_start_hour)

        self.window.input_start_minute = QLineEdit("0")
        form_layout.addRow("Minuta startu kanału:", self.window.input_start_minute)

        self.window.input_channel_duration = QLineEdit("120")
        form_layout.addRow("Czas trwania kanału (min):", self.window.input_channel_duration)

        self.window.input_initial_capital = QLineEdit("100000")
        form_layout.addRow("Kapitał początkowy ($):", self.window.input_initial_capital)

        self.window.input_entry_amount = QLineEdit("10000")
        form_layout.addRow("Stawka główna (USD):", self.window.input_entry_amount)

        self.window.input_spread = QLineEdit("1.2")
        form_layout.addRow("Średni Spread (punkty):", self.window.input_spread)

        self.window.input_first_trade_percent = QLineEdit("5")
        form_layout.addRow("Dystans pierwszej transakcji (%):", self.window.input_first_trade_percent)

        self.window.input_second_trade_percent = QLineEdit("0")
        form_layout.addRow("Dystans drugiej transakcji (%):", self.window.input_second_trade_percent)

        self.window.input_second_trade_stake = QLineEdit("0")
        form_layout.addRow("Stawka 2-giej transakcji (% 1-szej):", self.window.input_second_trade_stake)

        self.window.input_take_profit = QLineEdit("120")
        form_layout.addRow("Take Profit (%):", self.window.input_take_profit)

        self.window.input_stop_loss = QLineEdit("20")
        form_layout.addRow("Stop Loss (%):", self.window.input_stop_loss)

        self.window.chk_allow_jump = QCheckBox("Pozwalaj na luki (gap) poza kanałem")
        form_layout.addRow(self.window.chk_allow_jump)

        self.window.input_min_candle_height = QLineEdit("10")
        form_layout.addRow("Min. wysokość kanału:", self.window.input_min_candle_height)

        self.window.input_max_candle_height = QLineEdit("180")
        form_layout.addRow("Max. wysokość kanału:", self.window.input_max_candle_height)

        self.window.chk_close_eod = QCheckBox("Zamykaj pozycje na koniec dnia")
        self.window.chk_close_eod.setChecked(True)
        form_layout.addRow(self.window.chk_close_eod)

        self.window.input_close_hour = QLineEdit("21")
        form_layout.addRow("Godzina zamknięcia dnia:", self.window.input_close_hour)

        # --- OKRES BACKTESTU ---
        form_layout.addRow(create_header("OKRES BACKTESTU"))

        self.window.chk_limit_period = QCheckBox("Ograniczaj okres wstecz")
        self.window.chk_limit_period.setChecked(True)
        form_layout.addRow(self.window.chk_limit_period)

        self.window.input_days_back = QLineEdit("365")
        form_layout.addRow("Dni wstecz do weryfikacji:", self.window.input_days_back)

        # --- ZAMYKANIE SESJI ---
        form_layout.addRow(create_header("ZAMYKANIE SESJI"))

        self.window.chk_close_friday = QCheckBox("Zamykaj przymusowo w piątek")
        self.window.chk_close_friday.setChecked(True)
        form_layout.addRow(self.window.chk_close_friday)

        self.window.input_friday_close_hour = QLineEdit("21")
        form_layout.addRow("Godzina zamknięcia (piątek):", self.window.input_friday_close_hour)

        # --- MNOŻNIKI STRAT ---
        form_layout.addRow(create_header("MNOŻNIKI STRAT"))

        self.window.input_multiplier_1 = QLineEdit("1")
        form_layout.addRow("Mnożnik po 1 stracie:", self.window.input_multiplier_1)
        self.window.input_multiplier_2 = QLineEdit("1")
        form_layout.addRow("Mnożnik po 2 stratach:", self.window.input_multiplier_2)
        self.window.input_multiplier_3 = QLineEdit("1")
        form_layout.addRow("Mnożnik po 3 stratach:", self.window.input_multiplier_3)
        self.window.input_multiplier_4 = QLineEdit("1")
        form_layout.addRow("Mnożnik po 4 stratach:", self.window.input_multiplier_4)
        self.window.input_multiplier_5 = QLineEdit("1")
        form_layout.addRow("Mnożnik po 5 stratach:", self.window.input_multiplier_5)
        self.window.input_multiplier_6 = QLineEdit("1")
        form_layout.addRow("Mnożnik po 6 stratach:", self.window.input_multiplier_6)

        # Gigantyczny przycisk START
        self.window.btn_start = QPushButton("🚀 START BACKTESTU")
        self.window.btn_start.setObjectName("btnStart")

        form_layout.addRow(self.window.btn_start)

        # Pakujemy kartę między sprężyny i zabezpieczamy od dołu
        center_layout.addWidget(form_card)
        center_layout.addStretch() # SPRĘŻYNA PRAWA (wypycha formularz na środek)

        scroll_layout.addLayout(center_layout)
        scroll_layout.addStretch() # SPRĘŻYNA DOLNA (trzyma formularz przy górnej krawędzi)

        scroll.setWidget(scroll_content)
        layout.addWidget(scroll)

        # --- Wczytanie zapisanych danych logowania na sam koniec budowy UI ---
        self.load_credentials()

    def setup_tables(self):
        """Konfiguruje nagłówki i wygląd obu tabel w środkowym panelu (całkowicie z kodu)."""
        center_layout = QVBoxLayout(self.main_center_panel)

        self.btn_show_dd = QPushButton("📈 Pokaż Wykres Kapitału")
        self.btn_show_dd.setObjectName("btnGreen")

        self.btn_show_dd.clicked.connect(self.show_equity_chart)
        center_layout.addWidget(self.btn_show_dd)
        
        # 2. Tabela Podsumowująca (na górze)
        self.summary_table = QTableWidget()
        self.summary_table.setColumnCount(2)
        self.summary_table.setHorizontalHeaderLabels(["Statystyka", "Wartość"])
        self.summary_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.summary_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.summary_table.verticalHeader().setVisible(False)
        self.summary_table.setMaximumHeight(350) 
        center_layout.addWidget(self.summary_table)

        # 3. Główna Tabela Transakcji (na dole)
        self.window.tableWidget = QTableWidget()
        self.window.tableWidget.setColumnCount(7)
        self.window.tableWidget.setHorizontalHeaderLabels([
            "Nr", "Typ", "Sygnał", "Data i godzina", "Cena", "Ilość", "Zysk/Strata ($)"
        ])
        
        self.window.tableWidget.verticalHeader().setVisible(False)
        self.window.tableWidget.setEditTriggers(QTableWidget.NoEditTriggers)

        # Mądre skalowanie szerokości kolumn i zawijanie tekstu
        header = self.window.tableWidget.horizontalHeader()
        
        # Wymusza by KAŻDA kolumna dopasowała się do najszerszego napisu
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        
        # Ostatnia kolumna (Zysk) dociąga tabelę do prawej krawędzi ekranu
        header.setStretchLastSection(True)

        # Kluczowe: Pozwala na zawijanie bardzo długich tekstów w wielu rzędach
        self.window.tableWidget.setWordWrap(True)

        center_layout.addWidget(self.window.tableWidget)
    def setup_comparer_ui(self):
        """Tworzy dynamicznie interfejs porównywarki w prawym panelu."""
        right_layout = QVBoxLayout(self.main_right_panel)

        self.btn_load_csv = QPushButton("1. Załącz plik CSV z TradingView")
        self.btn_load_csv.clicked.connect(self.load_tv_file)
        right_layout.addWidget(self.btn_load_csv)

        self.lbl_file_path = QLabel("Brak załączonego pliku")
        self.lbl_file_path.setWordWrap(True)
        self.lbl_file_path.setStyleSheet("color: #aaaaaa; margin-bottom: 10px;")
        right_layout.addWidget(self.lbl_file_path)

        self.btn_compare = QPushButton("2. Porównaj Wyniki")
        self.btn_compare.clicked.connect(self.run_comparison)
        right_layout.addWidget(self.btn_compare)

        self.compare_stats_table = QTableWidget()
        self.compare_stats_table.setColumnCount(2)
        self.compare_stats_table.setHorizontalHeaderLabels(["Porównanie", "Wynik"])
        self.compare_stats_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.compare_stats_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.compare_stats_table.verticalHeader().setVisible(False)
        self.compare_stats_table.setMaximumHeight(85)
        right_layout.addWidget(self.compare_stats_table)

        # --- SEKCJA: LUSTRZANE ODBICIE (Dwie tabele) ---
        lbl_mismatches = QLabel("Wizualizacja rozjazdów: TradingView vs Bot")
        lbl_mismatches.setStyleSheet("font-weight: bold; margin-top: 10px; color: #ffaa00; font-size: 14px;")
        right_layout.addWidget(lbl_mismatches)

        tables_layout = QHBoxLayout()
        
        # --- Tabela 1: TradingView ---
        self.tv_mismatch_table = QTableWidget()
        self.tv_mismatch_table.setColumnCount(5)
        self.tv_mismatch_table.setHorizontalHeaderLabels(["TV Sygnał", "Data", "Cena", "Ilość", "Zysk ($)"])
        
        tv_header = self.tv_mismatch_table.horizontalHeader()
        tv_header.setSectionResizeMode(QHeaderView.Interactive) # Pozwala użytkownikowi ręcznie zmieniać szerokość w razie W
        tv_header.setSectionResizeMode(0, QHeaderView.ResizeToContents) # Sygnał (dopasowuje do np. "Zamknięcie pozycji...")
        tv_header.setSectionResizeMode(1, QHeaderView.ResizeToContents) # Data
        tv_header.setSectionResizeMode(2, QHeaderView.Stretch) # Cena - rozciąga się na puste pole
        tv_header.setSectionResizeMode(3, QHeaderView.Stretch) # Ilość - rozciąga się na puste pole
        tv_header.setSectionResizeMode(4, QHeaderView.Stretch) # Zysk - rozciąga się na puste pole
        
        self.tv_mismatch_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tv_mismatch_table.verticalHeader().setVisible(False)
        self.tv_mismatch_table.setWordWrap(True)
        
        # --- Tabela 2: Bot Python ---
        self.bot_mismatch_table = QTableWidget()
        self.bot_mismatch_table.setColumnCount(5)
        self.bot_mismatch_table.setHorizontalHeaderLabels(["Bot Sygnał", "Data", "Cena", "Ilość", "Zysk ($)"])
        
        bot_header = self.bot_mismatch_table.horizontalHeader()
        bot_header.setSectionResizeMode(QHeaderView.Interactive)
        bot_header.setSectionResizeMode(0, QHeaderView.ResizeToContents) # Sygnał
        bot_header.setSectionResizeMode(1, QHeaderView.ResizeToContents) # Data
        bot_header.setSectionResizeMode(2, QHeaderView.Stretch) # Cena
        bot_header.setSectionResizeMode(3, QHeaderView.Stretch) # Ilość
        bot_header.setSectionResizeMode(4, QHeaderView.Stretch) # Zysk
        
        self.bot_mismatch_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.bot_mismatch_table.verticalHeader().setVisible(False)
        self.bot_mismatch_table.setWordWrap(True)

        tables_layout.addWidget(self.tv_mismatch_table)
        tables_layout.addWidget(self.bot_mismatch_table)
        
        right_layout.addLayout(tables_layout)

        self.bot_mismatch_table.itemClicked.connect(self.show_candle_details)
        # --- PRZYCISK DEWELOPERSKI (Eksport do Excela) ---
        self.btn_export_excel = QPushButton("💾 Eksportuj rozjazdy do Excela")
        self.btn_export_excel.setObjectName("btnGreen")
        self.btn_export_excel.clicked.connect(self.export_mismatches)
        self.btn_export_excel.setVisible(False) # Domyślnie ukryty, pojawia się tylko gdy są błędy
        right_layout.addWidget(self.btn_export_excel)

    def setup_login_ui(self):
        """Generuje panel logowania w 100% z poziomu kodu i wstrzykuje go na górę."""
        from PySide6.QtWidgets import QLineEdit
        
        # 1. Tworzymy pola
        self.input_email = QLineEdit()
        self.input_email.setPlaceholderText("Wpisz email...")
        self.input_email.setStyleSheet("background-color: #3a3a3a; color: #ffffff; border: 1px solid #555555; padding: 2px;")
        
        self.input_api_key = QLineEdit()
        self.input_api_key.setPlaceholderText("Wpisz API Key...")
        self.input_api_key.setEchoMode(QLineEdit.Password) # Pancernie: ukrywa znaki
        self.input_api_key.setStyleSheet("background-color: #3a3a3a; color: #ffffff; border: 1px solid #555555; padding: 2px;")
        
        self.input_password = QLineEdit()
        self.input_password.setPlaceholderText("Wpisz hasło...")
        self.input_password.setEchoMode(QLineEdit.Password) # Pancernie: ukrywa znaki
        self.input_password.setStyleSheet("background-color: #3a3a3a; color: #ffffff; border: 1px solid #555555; padding: 2px;")
        
        form_layout = self.window.scrollAreaWidgetContents_2.layout()
        
        # 3. Wstawiamy na samą górę (indeks 0). 
        # Ponieważ wstawiamy zawsze na pozycję 0, robimy to od dołu do góry.
        form_layout.insertRow(0, "Hasło:", self.input_password)
        form_layout.insertRow(0, "Klucz API:", self.input_api_key)
        form_layout.insertRow(0, "Adres Email:", self.input_email)

    def load_tv_file(self):
        """Otwiera okno dialogowe do wyboru pliku CSV."""
        file_path, _ = QFileDialog.getOpenFileName(self.window, "Wybierz plik CSV", "", "CSV Files (*.csv)")
        if file_path:
            self.tv_file_path = file_path
            self.lbl_file_path.setText(f"Plik: {file_path.split('/')[-1]}")

    def run_comparison(self):
        """Odpala moduł porównujący i wyświetla błędy lustrzanie."""
        if not hasattr(self, 'tv_file_path') or not self.tv_file_path:
            QMessageBox.warning(self.window, "Błąd", "Najpierw załącz plik CSV z TradingView!")
            return
            
        if not hasattr(self, 'silnik') or not self.silnik.trade_history:
            QMessageBox.warning(self.window, "Błąd", "Najpierw odpal backtest bota (START), żeby mieć z czym porównać!")
            return
            
        try:
            #zwracamy zgodnosc w procentach i tablice zlych transakcji
            comparer = Comparer()
            zgodnosc_pct, odd_trades = comparer.Compare(self.silnik.trade_history, self.tv_file_path)
            
            # --- ZAPIS W PAMIĘCI DLA EXCELA I POKAZANIE PRZYCISKU ---
            self.last_odd_trades = odd_trades
            if len(odd_trades) > 0:
                self.btn_export_excel.setVisible(True)
            else:
                self.btn_export_excel.setVisible(False)
            
            self.compare_stats_table.setRowCount(2)
            self.compare_stats_table.setItem(0, 0, QTableWidgetItem("Zgodność (%)"))
            item_pct = QTableWidgetItem(f"{zgodnosc_pct:.2f} %")
            item_pct.setTextAlignment(Qt.AlignCenter)
            item_pct.setForeground(Qt.green if zgodnosc_pct == 100 else Qt.red)
            self.compare_stats_table.setItem(0, 1, item_pct)
            
            self.compare_stats_table.setItem(1, 0, QTableWidgetItem("Błędnych transakcji"))
            item_odd = QTableWidgetItem(str(len(odd_trades)))
            item_odd.setTextAlignment(Qt.AlignCenter)
            item_odd.setForeground(Qt.red if len(odd_trades) > 0 else Qt.green)
            self.compare_stats_table.setItem(1, 1, item_odd)
            
            # Wypełniamy obie tabele ramię w ramię
            self.tv_mismatch_table.setRowCount(len(odd_trades))
            self.bot_mismatch_table.setRowCount(len(odd_trades))
            
            for row_idx, trade_pair in enumerate(odd_trades):
                # --- STRONA LEWA: TRADINGVIEW ---
                tv = trade_pair["tv"]
                self.tv_mismatch_table.setItem(row_idx, 0, QTableWidgetItem(str(tv['signal'])))
                self.tv_mismatch_table.setItem(row_idx, 1, QTableWidgetItem(str(tv['date'])))
                self.tv_mismatch_table.setItem(row_idx, 2, QTableWidgetItem(f"{float(tv['price']):.5f}" if pd.notna(tv['price']) else "-"))
                self.tv_mismatch_table.setItem(row_idx, 3, QTableWidgetItem(f"{float(tv['qty']):.5f}" if pd.notna(tv['qty']) else "-"))
                
                if tv['profit'] is not None and pd.notna(tv['profit']):
                    item_profit = QTableWidgetItem(f"{float(tv['profit']):.2f}")
                    item_profit.setForeground(Qt.green if float(tv['profit']) > 0 else Qt.red)
                else:
                    item_profit = QTableWidgetItem("-")
                self.tv_mismatch_table.setItem(row_idx, 4, item_profit)

                # --- STRONA PRAWA: BOT PYTHON ---
                bot = trade_pair["bot"]
                if bot:
                    # Odczytujemy flagę z bota
                    is_yellow = bot.get("is_yellow", False)
                    signal_str = f"🟨 {bot['signal']}" if is_yellow else str(bot['signal'])
                    
                    item_signal = QTableWidgetItem(signal_str)

                    item_signal.setData(Qt.UserRole, bot)

                    item_date = QTableWidgetItem(str(bot['date']))
                    item_price = QTableWidgetItem(f"{bot['price']:.5f}" if bot['price'] is not None else "-")
                    item_qty = QTableWidgetItem(f"{bot['qty']:.5f}" if bot['qty'] is not None else "-")
                    
                    if bot['profit'] is not None:
                        item_profit = QTableWidgetItem(f"{bot['profit']:.2f}")
                        if not is_yellow:
                            item_profit.setForeground(Qt.green if float(bot['profit']) > 0 else Qt.red)
                    else:
                        item_profit = QTableWidgetItem("-")

                    # Wizualny alarm dla żółtych świec
                    if is_yellow:
                        yellow_bg = QColor(60, 50, 0)       # Ciemny, zgaszony żółty (nie razi w Dark Mode)
                        yellow_text = QColor(255, 215, 0)   # Złoty tekst dla kontrastu
                        
                        for item in (item_signal, item_date, item_price, item_qty, item_profit):
                            item.setBackground(yellow_bg)
                            item.setForeground(yellow_text)

                    self.bot_mismatch_table.setItem(row_idx, 0, item_signal)
                    self.bot_mismatch_table.setItem(row_idx, 1, item_date)
                    self.bot_mismatch_table.setItem(row_idx, 2, item_price)
                    self.bot_mismatch_table.setItem(row_idx, 3, item_qty)
                    self.bot_mismatch_table.setItem(row_idx, 4, item_profit)
                    # ========================================================
                    # === NOWOŚĆ: INTELIGENTNE KOLOROWANIE POJEDYNCZYCH KOMÓREK ===
                    # ========================================================
                    mismatch_bg = QColor(255, 60, 60, 70) # Przygaszony, półprzezroczysty czerwony
                    
                    for col in range(3):
                        tv_itm = self.tv_mismatch_table.item(row_idx, col)
                        bot_itm = self.bot_mismatch_table.item(row_idx, col)
                        
                        if tv_itm and bot_itm:
                            tv_text = tv_itm.text().strip()
                            # Usuwamy ikonę żółtej świecy, żeby nie psuła porównania sygnału
                            bot_text = bot_itm.text().replace("🟨 ", "").strip()
                            is_mismatch = False
                            
                            # Próbujemy najpierw porównać to jako liczby (Cena, Ilość, Zysk)
                            # Zapobiega fałszywym błędom typu "10.5" != "10.50"
                            try:
                                if float(tv_text) != float(bot_text):
                                    is_mismatch = True
                            except ValueError:
                                # Jeśli to tekst (Data, Sygnał) - porównujemy jako czysty tekst
                                if tv_text != bot_text:
                                    is_mismatch = True
                                    
                            # Jeśli wykryto rozjazd, malujemy komórki w OBU tabelach
                            if is_mismatch:
                                tv_itm.setBackground(mismatch_bg)
                                bot_itm.setBackground(mismatch_bg)
                    # ========================================================
                else:
                    # Bot przegapił to wejście! Wypełniamy komórki na szaro.
                    for col in range(5):
                        empty_item = QTableWidgetItem("BRAK AKCJI BOTA")
                        empty_item.setForeground(QColor(100, 100, 100))
                        self.bot_mismatch_table.setItem(row_idx, col, empty_item)
                
        except Exception as e:
            QMessageBox.critical(self.window, "Błąd Porównania", f"Wystąpił błąd:\n{str(e)}")
            import traceback
            traceback.print_exc()
    def export_mismatches(self):
        """Generuje plik Excel/CSV ze wszystkimi rozjazdami."""
        if not hasattr(self, 'last_odd_trades') or not self.last_odd_trades:
            QMessageBox.information(self.window, "Info", "Brak błędnych transakcji do wyeksportowania.")
            return

        # Okno wyboru miejsca zapisu
        file_path, _ = QFileDialog.getSaveFileName(self.window, "Zapisz raport rozjazdów", "Raport_Rozjazdow.xlsx", "Excel Files (*.xlsx);;CSV Files (*.csv)")
        if not file_path:
            return

        # Budowanie tabeli danych
        data = []
        for i, trade_pair in enumerate(self.last_odd_trades, 1):
            tv = trade_pair.get("tv", {})
            bot = trade_pair.get("bot")
            
            # Zabezpieczenie, jeśli bot całkowicie przegapił transakcję
            if bot is None:
                bot = {"signal": "BRAK AKCJI", "date": "-", "price": "-", "profit": "-"}

            data.append({
                "Nr": i,
                "TV Sygnał": tv.get("signal", ""),
                "TV Data": tv.get("date", ""),
                "TV Cena": tv.get("price", ""),
                "TV Zysk ($)": tv.get("profit", ""),
                "---": "|", # Separator wizualny
                "BOT Sygnał": bot.get("signal", ""),
                "BOT Data": bot.get("date", ""),
                "BOT Cena": bot.get("price", ""),
                "BOT Zysk ($)": bot.get("profit", "")
            })

        try:
            import pandas as pd
            df = pd.DataFrame(data)
            
            if file_path.endswith('.xlsx'):
                try:
                    df.to_excel(file_path, index=False)
                except ModuleNotFoundError:
                    # Jeśli nie masz biblioteki openpyxl, bot sam sprytnie zapisze to jako CSV kompatybilne z polskim Excelem
                    QMessageBox.warning(self.window, "Brak biblioteki", "Brakuje modułu 'openpyxl' do czystego Excela.\nZapisuję jako plik CSV (otworzy się w Excelu).")
                    file_path = file_path.replace('.xlsx', '.csv')
                    df.to_csv(file_path, sep=';', index=False, decimal=',')
            else:
                df.to_csv(file_path, sep=';', index=False, decimal=',')
                
            QMessageBox.information(self.window, "Sukces", f"Zapisano raport pod adresem:\n{file_path}")
        except Exception as e:
            QMessageBox.critical(self.window, "Błąd Zapisu", f"Nie udało się wygenerować raportu:\n{str(e)}")
            
    def populate_summary(self, silnik, exec_time):
        """Wypełnia główną tabelę podsumowującą danymi z bota (lewa strona)."""
        tv_stats = silnik.get_summary_table()
        
        # =================================================================
        # === NOWE METRYKI SZEFA (Drawdown, Średni Zysk, Recovery Factor) ===
        # =================================================================
        running_equity = 0.0
        max_peak = 0.0
        max_dd = 0.0
        total_profit = 0.0
        completed_trades = 0
        
        try:
            init_cap = float(self.window.input_initial_capital.text())
        except:
            init_cap = 100000.0

        running_profit = 0.0
        max_dd = 0.0
        total_profit = 0.0
        completed_trades = 0
        
        for trade in silnik.trade_history:
            if trade.get('profit') is not None:
                profit = float(trade['profit'])
                running_profit += profit
                total_profit += profit
                completed_trades += 1
                
                # NOWA LOGIKA SZEFÓW: Mierzymy tylko głębokość straty własnych pieniędzy
                current_balance = init_cap + running_profit
                if current_balance < init_cap:
                    current_drop = init_cap - current_balance
                    if current_drop > max_dd:
                        max_dd = current_drop
                    
        avg_profit = total_profit / completed_trades if completed_trades > 0 else 0.0
        recovery_factor = total_profit / max_dd if max_dd > 0 else total_profit
        
        # Wstrzykujemy nowe metryki do tabeli
        tv_stats["Maksumalne obsuniecie kapitalu"] = f"{(max_dd / init_cap * 100):.2f} %"
        tv_stats["Średni Zysk na Transakcję"] = round(avg_profit, 2)
        tv_stats["Wskaźnik Odbudowy"] = round(recovery_factor, 2)
        tv_stats["Czas wykonania"] = f"{exec_time:.3f} s"
        
        # =================================================================
        # === RYSOWANIE TABELI I KOLOROWANIE ==============================
        # =================================================================
        self.summary_table.setRowCount(len(tv_stats))
        for row_idx, (name, val) in enumerate(tv_stats.items()):
            item_name = QTableWidgetItem(name)
            item_val = QTableWidgetItem(str(val))
            
            item_val.setTextAlignment(Qt.AlignCenter)
            font = item_name.font()
            font.setBold(True)
            item_name.setFont(font)
            
            # Zaawansowane Kolorowanie
            if "Wygrane" in name and name != "Procent Wygranych":
                item_name.setForeground(Qt.green); item_val.setForeground(Qt.green)
            elif "Straty" in name and not name.startswith("Serie") and name != "Aktualna Seria Strat":
                item_name.setForeground(Qt.red); item_val.setForeground(Qt.red)
            elif "Serie po" in name or name == "Aktualna Seria Strat":
                orange_color = QColor(255, 165, 0)
                item_name.setForeground(orange_color); item_val.setForeground(orange_color)
                
            # Kolorowanie zysków szefa
            elif name in ["Zysk Netto", "Średni Zysk na Transakcję", "Recovery Factor"]:
                item_val.setFont(font)
                if name != "Recovery Factor":
                    item_val.setText(f"{val} $")
                try:
                    if float(val) > 0:
                        item_name.setForeground(Qt.green); item_val.setForeground(Qt.green)
                    elif float(val) < 0:
                        item_name.setForeground(Qt.red); item_val.setForeground(Qt.red)
                except: pass
                
            # Drawdown zawsze zaznaczamy ostrzegawczym kolorem
            elif name == "Maksumalne obsuniecie kapitalu" or name == "Max Drawdown (DD)":
                item_val.setFont(font)
                alert_color = QColor(255, 100, 100) # Jasnoczerwony
                item_name.setForeground(alert_color)
                item_val.setForeground(alert_color)
            
            self.summary_table.setItem(row_idx, 0, item_name)
            self.summary_table.setItem(row_idx, 1, item_val)

    def show_candle_details(self, item):
        """Wyciąga ukryte dane z klikniętego rzędu i wyświetla szczegóły świecy."""
        # Pobieramy numer klikniętego rzędu
        row = item.row()
        
        # Dane ukryliśmy w pierwszej kolumnie (Sygnał), więc pobieramy tę komórkę
        signal_item = self.bot_mismatch_table.item(row, 0)
        
        # Wyciągamy nasz słownik!
        bot_data = signal_item.data(Qt.UserRole)
        
        if bot_data:
            # Pamiętaj, że w backtester.py nazwałeś te klucze z dopiskiem _price!
            open_p = bot_data.get("open_price", "Brak")
            high_p = bot_data.get("high_price", "Brak")
            low_p = bot_data.get("low_price", "Brak")
            close_p = bot_data.get("close_price", "Brak")
            
            # Tworzymy ładny komunikat
            msg = (
                f"Szczegóły wejścia Bota:\n"
                f"Data: {bot_data.get('date', '')}\n"
                f"Sygnał: {bot_data.get('signal', '')}\n\n"
                f"📈 High:  {high_p}\n"
                f"🟢 Open:  {open_p}\n"
                f"🔴 Close: {close_p}\n"
                f"📉 Low:   {low_p}"
            )
            
            QMessageBox.information(self.window, "Dane Świecy (OHLC)", msg)

    def populate_table(self, trade_history):
        """Wpisuje historię transakcji prosto do głównej tabeli UI."""
        self.window.tableWidget.setRowCount(len(trade_history))
        for row_idx, trade in enumerate(trade_history):
            item_id = QTableWidgetItem(str(trade['id']))
            item_type = QTableWidgetItem(trade['type'])
            item_signal = QTableWidgetItem(trade['signal'])
            item_date = QTableWidgetItem(trade['date'])
            item_price = QTableWidgetItem(f"{trade['price']:.5f}")
            item_qty = QTableWidgetItem(f"{trade['qty']:.5f}")
            
            if trade['profit'] is not None:
                item_profit = QTableWidgetItem(f"{trade['profit']:.2f}")
                if trade['profit'] > 0: item_profit.setForeground(Qt.green)
                elif trade['profit'] < 0: item_profit.setForeground(Qt.red)
            else:
                item_profit = QTableWidgetItem("-")

            is_yellow = trade.get('is_yellow', False)
            is_white = "biała świeca" in str(trade.get('signal', '')).lower()

            bg_color = None
            text_color = None

            if is_white:
                bg_color = QColor(100, 100, 100)
                text_color = QColor(0, 0, 0)
                if trade['profit'] is not None:
                    item_profit.setForeground(QColor(0, 100, 0) if trade['profit'] > 0 else QColor(150, 0, 0))

            elif is_yellow:
                bg_color = QColor(100, 80, 0)
                text_color = QColor(255, 215, 0)
                
                if trade['profit'] is not None:
                    item_profit.setForeground(QColor(0, 255, 0) if trade['profit'] > 0 else QColor(255, 100, 100))

            if bg_color:
                for item in (item_id, item_type, item_signal, item_date, item_price, item_qty, item_profit):
                    item.setBackground(bg_color)
                    if text_color and item != item_profit: 
                        item.setForeground(text_color)
                
            self.window.tableWidget.setItem(row_idx, 0, item_id)
            self.window.tableWidget.setItem(row_idx, 1, item_type)
            self.window.tableWidget.setItem(row_idx, 2, item_signal)
            self.window.tableWidget.setItem(row_idx, 3, item_date)
            self.window.tableWidget.setItem(row_idx, 4, item_price)
            self.window.tableWidget.setItem(row_idx, 5, item_qty)
            self.window.tableWidget.setItem(row_idx, 6, item_profit)


    def run_backtest(self):
        """Pobiera dane, odpala bota i wyświetla wyniki."""
        print("▶️ START - run_backtest wywołane") # <--- DODANY PRINT
        provider = self.window.combo_provider.currentText()
        print(f"▶️ Wybrany dostawca: {provider}") # <--- DODANY PRINT
        
        # NOWY SPOSÓB ZAPISU (Bez parametrów, zapisuje całą aplikację)
        self.save_credentials() 
        print("▶️ Zapisano poświadczenia") # <--- DODANY PRINT
        
        if provider == "Capital":
            email = self.window.input_email.text().strip()
            api_key = self.window.input_api_key.text().strip()
            password = self.window.input_password.text().strip()
            print(f"▶️ Dane Capital: Email={email}, API Key={api_key}, Password={password}") # <--- DODANY PRINT (usuń potem ze względów bezp.!)
            if not email or not api_key or not password:
                QMessageBox.warning(self.window, "Błąd Logowania", "Wypełnij dane dla Capital!")
                return
            self.connector = CapitalConnector(api_key, password, email)
            print("▶️ Utworzono CapitalConnector") # <--- DODANY PRINT
            
        elif provider == "cTrader":
            client_id = self.window.input_client_id.text().strip()
            client_secret = self.window.input_client_secret.text().strip()
            account_id = self.window.input_account_id.text().strip()
            token = self.window.input_access_token.text().strip()
            is_live = self.window.chk_is_live.isChecked() # Zczytujemy status serwera
            
            if not account_id or not token:
                QMessageBox.warning(self.window, "Błąd Logowania", "Podaj numer konta i kliknij 'POŁĄCZ Z CTRADER'!")
                return
            from data_fetcher import CTraderConnector
            self.connector = CTraderConnector(client_id, client_secret, account_id, token, is_live)

        try:
            settings = get_settings(self.window)
        except ValueError:
            QMessageBox.critical(self.window, "Błąd", "Wypełnij poprawnie wszystkie pola liczbowe!")
            return

        self.tabs.setCurrentIndex(1)

        self.window.tableWidget.setRowCount(0)
        self.summary_table.setRowCount(0)

        start_time = time.perf_counter()
        
        try:
            df_candles = self.connector.fetch_candles(
                symbol=settings['symbol'], 
                timeframe=settings['timeframe'], 
                days_back=settings['days_back']
            )
            
            self.status_label.setText(f"🟢 POŁĄCZONO ({provider})")
            self.status_label.setStyleSheet("color: #00e676; font-weight: bold; font-size: 14px;")
            
        except ValueError as e:
            self.status_label.setText("🔴 BŁĄD POŁĄCZENIA")
            self.status_label.setStyleSheet("color: #ff4444; font-weight: bold; font-size: 14px;")
            QMessageBox.critical(self.window, "Błąd Autoryzacji", str(e))
            return
        
        if df_candles.empty:
            QMessageBox.critical(self.window, "Błąd", "Nie udało się pobrać danych.")
            return

        try:
            silnik = Backtester(df_candles, settings)
            silnik.backtest()

            # Zapisanie silnika w klasie (aby comparer miał do niego dostęp)
            self.silnik = silnik

            self.populate_table(silnik.trade_history[::-1])
            execution_time = time.perf_counter() - start_time
            self.populate_summary(silnik, execution_time)

        except Exception as e:
            import traceback
            full_error = traceback.format_exc()
            QMessageBox.critical(self.window, "Błąd Krytyczny", f"Bot napotkał problem:\n{str(e)}\n\nSzczegóły:\n{full_error}")

    def copy_opt_parameters(self, item):
        """Wstrzykuje parametry z klikniętego rzędu prosto do pierwszej zakładki!"""
        row = item.row()
        
        # Pobieramy nasz ukryty słownik z parametrami
        params_item = self.opt_results_table.item(row, 4)
        params_dict = params_item.data(Qt.UserRole)
        
        if params_dict:
            # 1. Mapa drogowa: Klucz Optuny -> Twoje obiekty QLineEdit w UI
            mapping = {
                "start_hour": self.window.input_start_hour,
                "start_minute": self.window.input_start_minute,
                "channel_duration": self.window.input_channel_duration,
                "min_candle_height": self.window.input_min_candle_height,
                "max_candle_height": self.window.input_max_candle_height,
                "first_trade_percent": self.window.input_first_trade_percent,
                "take_profit": self.window.input_take_profit,
                "stop_loss": self.window.input_stop_loss,
                "second_trade_percent": self.window.input_second_trade_percent,
                "second_trade_stake": self.window.input_second_trade_stake,
                "close_hour": self.window.input_close_hour,
                "friday_close_hour": self.window.input_friday_close_hour,
                "multiplier_1": self.window.input_multiplier_1,
                "multiplier_2": self.window.input_multiplier_2,
                "multiplier_3": self.window.input_multiplier_3,
                "multiplier_4": self.window.input_multiplier_4,
                "multiplier_5": self.window.input_multiplier_5,
            }

            # 2. Pętla wpisująca dane do okienek
            for key, value in params_dict.items():
                if key in mapping:
                    # QLineEdit wymaga czystego tekstu (stringa)
                    mapping[key].setText(str(value))
                elif key == "candle_count":
                    # Specjalna logika dla rozwijanej listy (QComboBox) - np. "2 świece"
                    for i in range(self.window.combo_candle_count.count()):
                        if str(value) in self.window.combo_candle_count.itemText(i):
                            self.window.combo_candle_count.setCurrentIndex(i)
                            break

            # 3. Kopiujemy do schowka jako bonus (żeby można było wkleić np. szefom na Slacku)
            formatted_params = "\n".join([f"{k}: {v}" for k, v in params_dict.items()])
            clipboard = QApplication.clipboard()
            clipboard.setText(formatted_params)
            
            # 4. Potwierdzenie i "Teleportacja"
            QMessageBox.information(
                self.window, 
                "Zastosowano!", 
                "Parametry zostały wczytane do Głównej Zakładki!\nMożesz teraz od razu kliknąć 'START BACKTESTU'."
            )
            # Przerzucamy użytkownika od razu na pierwszą zakładkę z załadowanymi danymi
            self.tabs.setCurrentIndex(0)

    def load_symbols_to_autocomplete(self):
        """Pobiera symbole i doczepia mechanizm podpowiadania do QLineEdit"""
        from PySide6.QtWidgets import QCompleter # Importujemy brakujący moduł
        
        provider = self.window.combo_provider.currentText()
        if provider != "cTrader":
            QMessageBox.information(self.window, "Info", "Pobieranie symboli działa obecnie tylko dla cTrader.")
            return
            
        client_id = self.window.input_client_id.text().strip()
        client_secret = self.window.input_client_secret.text().strip()
        account_id = self.window.input_account_id.text().strip()
        token = self.window.input_access_token.text().strip()
        
        if not client_id or not token:
            QMessageBox.warning(self.window, "Błąd", "Najpierw uzupełnij klucze cTrader po lewej stronie!")
            return
            
        self.btn_fetch_symbols.setText("⏳")
        self.btn_fetch_symbols.setEnabled(False)
        QApplication.processEvents() # Wymusza odświeżenie UI (żeby przycisk zmienił się w klepsydrę)
        
        try:
            from data_fetcher import CTraderConnector
            is_live = self.window.chk_is_live.isChecked()
            connector = CTraderConnector(client_id, client_secret, account_id, token, is_live)
            symbols = connector.get_all_symbols()
            
            if symbols:
                # Tworzymy podpowiadarkę
                completer = QCompleter(symbols)
                completer.setCaseSensitivity(Qt.CaseInsensitive) # Nie reaguje na wielkość liter (u = U)
                
                # Ustawiamy styl rozwijanej listy pod ciemny motyw
                completer.popup().setStyleSheet("""
                    QListView {
                        background-color: #22222b;
                        color: white;
                        border: 1px solid #3b82f6;
                    }
                    QListView::item:selected {
                        background-color: #3b82f6;
                    }
                """)
                
                # Podpinamy pod nasze pole tekstowe
                self.window.input_symbol.setCompleter(completer)
                self.window.input_symbol.clear()
                self.window.input_symbol.setPlaceholderText("Zacznij pisać (np. US...)")
                QMessageBox.information(self.window, "Gotowe!", f"Zassano {len(symbols)} symboli. Zacznij pisać w polu!")
            else:
                QMessageBox.warning(self.window, "Błąd", "Nie udało się pobrać listy. Sprawdź klucze i konsolę.")
        except Exception as e:
            QMessageBox.critical(self.window, "Krytyczny Błąd", f"Wystąpił błąd:\n{str(e)}")
        finally:
            self.btn_fetch_symbols.setText("🔄")
            self.btn_fetch_symbols.setEnabled(True)

def main():
    app = QApplication(sys.argv)
    
    # --- GLOBALNY STYL APLIKACJI (CIEMNOSZARY MOTYW + WIĘKSZA CZCIONKA) ---
    # --- GLOBALNY STYL APLIKACJI (MODERN DARK THEME PREMIUM) ---
    app.setStyleSheet("""
        /* Tło główne i globalna czcionka */
        QLabel#sectionHeader {
            color: #3b82f6; /* Jasny, "neonowy" niebieski by mocno kontrastował z tłem */
            font-size: 18px;
            font-weight: 900;
            padding-top: 30px; /* Duży odstęp od poprzedniej sekcji */
            padding-bottom: 10px;
            letter-spacing: 1px;
        }
        QWidget { 
            background-color: #121215; 
            color: #d1d5db; 
            font-family: 'Segoe UI', Arial, sans-serif;
            font-size: 14px; 
        }

        /* Nowoczesne Zakładki (Tabs) */
        QTabWidget::pane { 
            border: 1px solid #2b2b36; 
            border-radius: 8px; 
            background-color: #1a1a21;
        }
        QTabBar::tab { 
            background-color: #121215; 
            color: #9ca3af; 
            padding: 12px 24px; 
            font-weight: 600;
            border-top-left-radius: 8px; 
            border-top-right-radius: 8px;
            border: 1px solid transparent;
            margin-right: 4px;
        }
        QTabBar::tab:hover {
            color: #ffffff;
            background-color: #1a1a21;
        }
        QTabBar::tab:selected { 
            background-color: #1a1a21; 
            color: #2962ff; /* Kolor główny z TradingView */
            border: 1px solid #2b2b36;
            border-bottom-color: #1a1a21; /* Zlewa się z tłem poniżej */
        }

        /* Pola tekstowe i inputy */
        QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox { 
            background-color: #22222b; 
            color: #ffffff; 
            border: 1px solid #373745; 
            border-radius: 6px; 
            padding: 8px 12px; 
            min-height: 20px;
            selection-background-color: #2962ff;
        }
        QLineEdit:focus, QComboBox:focus { 
            border: 1px solid #2962ff; /* Efekt "Glow" po kliknięciu */
            background-color: #262633;
        }
        QComboBox::drop-down {
            border: none;
        }

        /* Przyciski */
        QPushButton { 
            background-color: #2962ff; 
            color: #ffffff; 
            border: none; 
            border-radius: 6px; 
            padding: 12px 20px; 
            font-weight: bold; 
            font-size: 15px;
        }
        QPushButton:hover { background-color: #1e4bd8; }
        QPushButton:pressed { background-color: #1538a6; }

        /* Tabele - czysto i czytelnie */
        QTableWidget { 
            background-color: #1a1a21; 
            alternate-background-color: #1e1e26;
            color: #e5e7eb; 
            gridline-color: #2b2b36; 
            border: 1px solid #2b2b36; 
            border-radius: 8px;
        }
        QHeaderView::section { 
            background-color: #22222b; 
            color: #9ca3af; 
            border: none; 
            border-right: 1px solid #2b2b36;
            border-bottom: 1px solid #2b2b36;
            padding: 12px; 
            font-weight: bold; 
            text-transform: uppercase;
        }

        /* Smukły Scrollbar (Zabija stary, windowsowy suwak) */
        QScrollBar:vertical {
            border: none;
            background: #121215;
            width: 12px;
            margin: 0px 0px 0px 0px;
        }
        QScrollBar::handle:vertical {
            background: #373745;
            min-height: 30px;
            border-radius: 6px;
        }
        QScrollBar::handle:vertical:hover {
            background: #4b4b5e;
        }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
            border: none;
            background: none;
            height: 0px;
        }
        
        /* Czyste Checkboxy */
        QCheckBox {
            spacing: 8px;
            font-size: 14px;
        }
        QCheckBox::indicator {
            width: 18px;
            height: 18px;
            border: 1px solid #373745;
            border-radius: 4px;
            background-color: #22222b;
        }
        QCheckBox::indicator:checked {
            background-color: #2962ff;
            border-color: #2962ff;
        }
    """)
    
    bot_app = BacktesterApp()
    bot_app.window.showMaximized()
    
    sys.exit(app.exec())

if __name__ == "__main__":
    main()