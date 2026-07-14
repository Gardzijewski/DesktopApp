import sys
import os
import time
from PySide6.QtWidgets import QApplication, QMessageBox, QHeaderView, QTableWidgetItem, QTableWidget
from PySide6.QtCore import QFile, Qt
from PySide6.QtUiTools import QUiLoader
from PySide6.QtGui import QColor
from comparer import Comparer
from settings_parser import get_settings
from data_fetcher import CapitalConnector
from backtester import Backtester

class BacktesterApp:
    def __init__(self):
        # 1. Ładowanie Interfejsu
        script_dir = os.path.dirname(os.path.abspath(__file__))
        ui_file_path = os.path.join(script_dir, "MainUi.ui")
        
        ui_file = QFile(ui_file_path)
        if not ui_file.open(QFile.ReadOnly):
            print(f"❌ BŁĄD KRYTYCZNY: Nie znaleziono pliku UI: {ui_file_path}")
            sys.exit(-1)
            
        self.window = QUiLoader().load(ui_file)
        ui_file.close()

        # 2. Inicjalizacja połączenia API
        self.connector = CapitalConnector("QcnoiLTbXdNgJSzZ", "Pawelski11!", "piratPL620@gmail.com")

        # 3. Przygotowanie UI (Tworzymy obie tabele)
        self.setup_tables()
        self.window.btn_start.clicked.connect(self.run_backtest)

    def setup_tables(self):
        """Konfiguruje nagłówki i wygląd obu tabel przy starcie aplikacji."""
        # --- TABELA TRANSAKCJI (Istniejąca w UI) ---
        self.window.tableWidget.setColumnCount(6)
        self.window.tableWidget.setHorizontalHeaderLabels([
            "Data wejścia", "Typ", "Cena wejścia", "Cena wyjścia", "Zysk/Strata ($)", "Status"
        ])
        self.window.tableWidget.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.window.tableWidget.setEditTriggers(QTableWidget.NoEditTriggers)

        # --- TABELA PODSUMOWUJĄCA (Tworzona dynamicznie) ---
        self.summary_table = QTableWidget()
        self.summary_table.setColumnCount(2)
        self.summary_table.setHorizontalHeaderLabels(["Statystyka", "Wartość"])
        self.summary_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        
        # Wygląd podsumowania
        self.summary_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.summary_table.verticalHeader().setVisible(False)
        self.summary_table.setMaximumHeight(230) # Blokujemy wysokość, by nie zjadła głównej tabeli
        
        # Wstrzykujemy nową tabelę na pozycję '0' w layoucie środkowego panelu (nad listę)
        layout = self.window.main_center_panel.layout()
        layout.insertWidget(0, self.summary_table)

    def populate_summary(self, silnik, exec_time):
        """Wypełnia tabelę podsumowującą danymi z bota (wzór z TradingView)."""
        
        # 1. Pobieramy pełne statystyki ze słownika
        tv_stats = silnik.get_summary_table()
        
        # 2. Dodajemy czas wykonania na koniec słownika
        tv_stats["Czas wykonania"] = f"{exec_time:.3f} s"
        
        self.summary_table.setRowCount(len(tv_stats))
        
        for row_idx, (name, val) in enumerate(tv_stats.items()):
            item_name = QTableWidgetItem(name)
            item_val = QTableWidgetItem(str(val))
            
            # Centrowanie wartości i pogrubienie nazwy
            item_val.setTextAlignment(Qt.AlignCenter)
            font = item_name.font()
            font.setBold(True)
            item_name.setFont(font)
            
            # --- KOLOROWANIE ZGODNE Z TRADINGVIEW ---
            # Wygrane na zielono (omijamy "Procent Wygranych")
            if "Wygrane" in name and name != "Procent Wygranych":
                item_name.setForeground(Qt.green)
                item_val.setForeground(Qt.green)
            
            # Straty na czerwono (omijamy serie)
            elif "Straty" in name and not name.startswith("Serie") and name != "Aktualna Seria Strat":
                item_name.setForeground(Qt.red)
                item_val.setForeground(Qt.red)
                
            # Serie strat na pomarańczowo
            elif "Serie po" in name or name == "Aktualna Seria Strat":
                orange_color = QColor(255, 165, 0)
                item_name.setForeground(orange_color)
                item_val.setForeground(orange_color)
                
            # Zysk Netto – zielony na plusie, czerwony na minusie
            elif name == "Zysk Netto":
                item_val.setFont(font) # Pogrubiamy samą kwotę zysku
                item_val.setText(f"{val} $")
                try:
                    profit_val = float(val)
                    if profit_val > 0:
                        item_name.setForeground(Qt.green)
                        item_val.setForeground(Qt.green)
                    elif profit_val < 0:
                        item_name.setForeground(Qt.red)
                        item_val.setForeground(Qt.red)
                except ValueError:
                    pass
            
            # Wrzucenie kafelków do tabeli
            self.summary_table.setItem(row_idx, 0, item_name)
            self.summary_table.setItem(row_idx, 1, item_val)

    def populate_table(self, trade_history):
        """Wpisuje zadaną listę transakcji prosto do tabeli UI."""
        self.window.tableWidget.setRowCount(len(trade_history))
        
        for row_idx, trade in enumerate(trade_history):
            item_date = QTableWidgetItem(str(trade['date']))
            item_type = QTableWidgetItem(trade['type'])
            item_entry = QTableWidgetItem(f"{trade['entry']:.5f}")
            item_exit = QTableWidgetItem(f"{trade['exit']:.5f}")
            
            item_profit = QTableWidgetItem(f"{trade['profit']:.2f}")
            if trade['profit'] > 0:
                item_profit.setForeground(Qt.green)
            elif trade['profit'] < 0:
                item_profit.setForeground(Qt.red)
                
            item_status = QTableWidgetItem(trade['status'])

            self.window.tableWidget.setItem(row_idx, 0, item_date)
            self.window.tableWidget.setItem(row_idx, 1, item_type)
            self.window.tableWidget.setItem(row_idx, 2, item_entry)
            self.window.tableWidget.setItem(row_idx, 3, item_exit)
            self.window.tableWidget.setItem(row_idx, 4, item_profit)
            self.window.tableWidget.setItem(row_idx, 5, item_status)

    def run_backtest(self):
        """Pobiera dane, odpala bota i wyświetla wyniki."""
        try:
            settings = get_settings(self.window)
        except ValueError:
            QMessageBox.critical(self.window, "Błąd", "Wypełnij poprawnie wszystkie pola liczbowe!")
            return

        # Czyścimy tabele przed nowym startem
        self.window.tableWidget.setRowCount(0)
        self.summary_table.setRowCount(0)

        start_time = time.perf_counter()
        
        df_candles = self.connector.fetch_candles(
            symbol=settings['symbol'], 
            timeframe=settings['timeframe'], 
            days_back=settings['days_back']
        )
        
        if df_candles.empty:
            QMessageBox.critical(self.window, "Błąd", "Nie udało się pobrać danych.")
            return

        try:
            silnik = Backtester(df_candles, settings)
            silnik.backtest()

            # Wypełniamy główną tabelę historią z bota
            self.populate_table(silnik.trade_history[::-1])

            # Wypełniamy nasze nowe podsumowanie ZAMIAST QMessageBox
            execution_time = time.perf_counter() - start_time
            self.populate_summary(silnik, execution_time)

        except Exception as e:
            QMessageBox.critical(self.window, "Błąd Bota", f"Błąd w obliczeniach:\n{str(e)}")
            import traceback
            traceback.print_exc()

def main():
    comparer = Comparer()
    comparer.PrepareFile("test.csv")
    # app = QApplication(sys.argv)
    
    # # --- GLOBALNY STYL APLIKACJI (CIEMNOSZARY MOTYW) ---
    # app.setStyleSheet("""
    #     /* Główne okno i domyślne tło */
    #     QWidget {
    #         background-color: #2b2b2b; /* Ciemnoszary */
    #         color: #ffffff;            /* Biały tekst */
    #     }
        
    #     /* Tabele z wynikami i historią */
    #     QTableWidget {
    #         background-color: #1e1e1e; /* Nieco ciemniejszy szary dla samych tabel */
    #         color: #ffffff;
    #         gridline-color: #444444;   /* Szare linie siatki */
    #         border: 1px solid #444444;
    #     }
        
    #     /* Nagłówki tabel (Data, Typ, Zysk itd.) */
    #     QHeaderView::section {
    #         background-color: #3a3a3a;
    #         color: #ffffff;
    #         border: 1px solid #444444;
    #         padding: 4px;
    #         font-weight: bold;
    #     }
        
    #     /* Przyciski (np. przycisk Start) */
    #     QPushButton {
    #         background-color: #3a3a3a;
    #         color: #ffffff;
    #         border: 1px solid #555555;
    #         border-radius: 4px;
    #         padding: 6px;
    #     }
        
    #     /* Efekt najechania myszką na przycisk */
    #     QPushButton:hover {
    #         background-color: #505050;
    #     }
        
    #     /* Pola wprowadzania tekstu i wartości (spinboxy, dropdowny) */
    #     QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    #         background-color: #3a3a3a;
    #         color: #ffffff;
    #         border: 1px solid #555555;
    #         padding: 2px;
    #     }
    # """)
    
    # bot_app = BacktesterApp()
    # bot_app.window.showMaximized()
    
    # sys.exit(app.exec())

if __name__ == "__main__":
    main()