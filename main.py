import sys
import os
import time
from PySide6.QtWidgets import (QApplication, QMessageBox, QHeaderView, QTableWidgetItem, 
                               QTableWidget, QVBoxLayout, QPushButton, QLabel, QFileDialog)
from PySide6.QtCore import QFile, Qt
from PySide6.QtUiTools import QUiLoader
from PySide6.QtGui import QColor
import pandas as pd
from comparer import Comparer
from settings_parser import get_settings
from data_fetcher import CapitalConnector
from backtester import Backtester

class BacktesterApp:
    def __init__(self):
        # 1. Ładowanie Interfejsu (pliku MainUi.ui)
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

        # 3. Przygotowanie całego UI
        self.setup_tables()
        self.setup_comparer_ui()
        
        # 4. Podpięcie przycisku START
        self.window.btn_start.clicked.connect(self.run_backtest)

    def setup_tables(self):
        """Konfiguruje nagłówki i wygląd obu tabel w środkowym panelu."""
        # --- GŁÓWNA TABELA TRANSAKCJI ---
        self.window.tableWidget.setColumnCount(7)
        self.window.tableWidget.setHorizontalHeaderLabels([
            "Nr", "Typ", "Sygnał", "Data i godzina", "Cena", "Ilość", "Zysk/Strata ($)"
        ])
        self.window.tableWidget.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.window.tableWidget.setEditTriggers(QTableWidget.NoEditTriggers)

        # --- TABELA PODSUMOWUJĄCA (Tworzona dynamicznie nad listą) ---
        self.summary_table = QTableWidget()
        self.summary_table.setColumnCount(2)
        self.summary_table.setHorizontalHeaderLabels(["Statystyka", "Wartość"])
        self.summary_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.summary_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.summary_table.verticalHeader().setVisible(False)
        self.summary_table.setMaximumHeight(350) 
        
        layout = self.window.main_center_panel.layout()
        layout.insertWidget(0, self.summary_table)

    def setup_comparer_ui(self):
        """Tworzy dynamicznie interfejs porównywarki w prawym panelu."""
        right_layout = QVBoxLayout(self.window.main_right_panel)

        # --- Sekcja: Załączanie pliku ---
        self.btn_load_csv = QPushButton("1. Załącz plik CSV z TradingView")
        self.btn_load_csv.clicked.connect(self.load_tv_file)
        right_layout.addWidget(self.btn_load_csv)

        self.lbl_file_path = QLabel("Brak załączonego pliku")
        self.lbl_file_path.setWordWrap(True)
        self.lbl_file_path.setStyleSheet("color: #aaaaaa; margin-bottom: 10px;")
        right_layout.addWidget(self.lbl_file_path)

        # --- Sekcja: Przycisk porównania ---
        self.btn_compare = QPushButton("2. Porównaj Wyniki")
        self.btn_compare.clicked.connect(self.run_comparison)
        self.btn_compare.setStyleSheet("background-color: #00509e; font-weight: bold; padding: 10px;")
        right_layout.addWidget(self.btn_compare)

        # --- Sekcja: Tabela statystyk z wynikami porównania ---
        self.compare_stats_table = QTableWidget()
        self.compare_stats_table.setColumnCount(2)
        self.compare_stats_table.setHorizontalHeaderLabels(["Porównanie", "Wynik"])
        self.compare_stats_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.compare_stats_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.compare_stats_table.verticalHeader().setVisible(False)
        self.compare_stats_table.setMaximumHeight(85)
        right_layout.addWidget(self.compare_stats_table)

        # --- Sekcja: Tabela błędnych transakcji ---
        lbl_mismatches = QLabel("Niepasujące transakcje (oryginały z pliku TV):")
        lbl_mismatches.setStyleSheet("font-weight: bold; margin-top: 10px;")
        right_layout.addWidget(lbl_mismatches)

        self.mismatch_table = QTableWidget()
        self.mismatch_table.setColumnCount(7)
        self.mismatch_table.setHorizontalHeaderLabels([
            "Nr", "Typ", "Sygnał", "Data i godzina", "Cena", "Ilość", "Zysk/Strata ($)"
        ])
        self.mismatch_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.mismatch_table.setEditTriggers(QTableWidget.NoEditTriggers)
        right_layout.addWidget(self.mismatch_table)

    def load_tv_file(self):
        """Otwiera okno dialogowe do wyboru pliku CSV."""
        file_path, _ = QFileDialog.getOpenFileName(self.window, "Wybierz plik CSV", "", "CSV Files (*.csv)")
        if file_path:
            self.tv_file_path = file_path
            self.lbl_file_path.setText(f"Plik: {file_path.split('/')[-1]}")

    def run_comparison(self):
        """Odpala moduł porównujący i wyświetla błędy."""
        if not hasattr(self, 'tv_file_path') or not self.tv_file_path:
            QMessageBox.warning(self.window, "Błąd", "Najpierw załącz plik CSV z TradingView!")
            return
            
        if not hasattr(self, 'silnik') or not self.silnik.trade_history:
            QMessageBox.warning(self.window, "Błąd", "Najpierw odpal backtest bota (START), żeby mieć z czym porównać!")
            return
            
        try:
            comparer = Comparer()
            zgodnosc_pct, odd_trades = comparer.Compare(self.silnik.trade_history, self.tv_file_path)
            
            # Wypełniamy małą tabelkę wyników (Procent i Ilość)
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
            
            # Wypełniamy dolną tabelę listą niepasujących wierszy z TV
            self.mismatch_table.setRowCount(len(odd_trades))
            for row_idx, trade in enumerate(odd_trades):
                item_id = QTableWidgetItem(str(trade['id']))
                item_type = QTableWidgetItem(str(trade['type']))
                item_signal = QTableWidgetItem(str(trade['signal']))
                item_date = QTableWidgetItem(str(trade['date']))
                item_price = QTableWidgetItem(f"{float(trade['price']):.5f}" if pd.notna(trade['price']) else "-")
                item_qty = QTableWidgetItem(f"{float(trade['qty']):.5f}" if pd.notna(trade['qty']) else "-")
                
                if trade['profit'] is not None and pd.notna(trade['profit']):
                    item_profit = QTableWidgetItem(f"{float(trade['profit']):.2f}")
                    if float(trade['profit']) > 0: item_profit.setForeground(Qt.green)
                    elif float(trade['profit']) < 0: item_profit.setForeground(Qt.red)
                else:
                    item_profit = QTableWidgetItem("-")
                    
                self.mismatch_table.setItem(row_idx, 0, item_id)
                self.mismatch_table.setItem(row_idx, 1, item_type)
                self.mismatch_table.setItem(row_idx, 2, item_signal)
                self.mismatch_table.setItem(row_idx, 3, item_date)
                self.mismatch_table.setItem(row_idx, 4, item_price)
                self.mismatch_table.setItem(row_idx, 5, item_qty)
                self.mismatch_table.setItem(row_idx, 6, item_profit)
                
        except Exception as e:
            QMessageBox.critical(self.window, "Błąd Porównania", f"Wystąpił błąd:\n{str(e)}")
            import traceback
            traceback.print_exc()

    def populate_summary(self, silnik, exec_time):
        """Wypełnia główną tabelę podsumowującą danymi z bota (lewa strona)."""
        tv_stats = silnik.get_summary_table()
        tv_stats["Czas wykonania"] = f"{exec_time:.3f} s"
        
        self.summary_table.setRowCount(len(tv_stats))
        for row_idx, (name, val) in enumerate(tv_stats.items()):
            item_name = QTableWidgetItem(name)
            item_val = QTableWidgetItem(str(val))
            
            item_val.setTextAlignment(Qt.AlignCenter)
            font = item_name.font()
            font.setBold(True)
            item_name.setFont(font)
            
            # Kolorowanie
            if "Wygrane" in name and name != "Procent Wygranych":
                item_name.setForeground(Qt.green); item_val.setForeground(Qt.green)
            elif "Straty" in name and not name.startswith("Serie") and name != "Aktualna Seria Strat":
                item_name.setForeground(Qt.red); item_val.setForeground(Qt.red)
            elif "Serie po" in name or name == "Aktualna Seria Strat":
                orange_color = QColor(255, 165, 0)
                item_name.setForeground(orange_color); item_val.setForeground(orange_color)
            elif name == "Zysk Netto":
                item_val.setFont(font)
                item_val.setText(f"{val} $")
                try:
                    if float(val) > 0:
                        item_name.setForeground(Qt.green); item_val.setForeground(Qt.green)
                    elif float(val) < 0:
                        item_name.setForeground(Qt.red); item_val.setForeground(Qt.red)
                except: pass
            
            self.summary_table.setItem(row_idx, 0, item_name)
            self.summary_table.setItem(row_idx, 1, item_val)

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
                
            self.window.tableWidget.setItem(row_idx, 0, item_id)
            self.window.tableWidget.setItem(row_idx, 1, item_type)
            self.window.tableWidget.setItem(row_idx, 2, item_signal)
            self.window.tableWidget.setItem(row_idx, 3, item_date)
            self.window.tableWidget.setItem(row_idx, 4, item_price)
            self.window.tableWidget.setItem(row_idx, 5, item_qty)
            self.window.tableWidget.setItem(row_idx, 6, item_profit)

    def run_backtest(self):
        """Pobiera dane, odpala bota i wyświetla wyniki."""
        try:
            settings = get_settings(self.window)
        except ValueError:
            QMessageBox.critical(self.window, "Błąd", "Wypełnij poprawnie wszystkie pola liczbowe!")
            return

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

            # Zapisanie silnika w klasie (aby comparer miał do niego dostęp)
            self.silnik = silnik

            self.populate_table(silnik.trade_history[::-1])
            execution_time = time.perf_counter() - start_time
            self.populate_summary(silnik, execution_time)

        except Exception as e:
            QMessageBox.critical(self.window, "Błąd Bota", f"Błąd w obliczeniach:\n{str(e)}")
            import traceback
            traceback.print_exc()

def main():
    app = QApplication(sys.argv)
    
    # --- GLOBALNY STYL APLIKACJI (CIEMNOSZARY MOTYW) ---
    app.setStyleSheet("""
        QWidget { background-color: #2b2b2b; color: #ffffff; }
        QTableWidget { background-color: #1e1e1e; color: #ffffff; gridline-color: #444444; border: 1px solid #444444; }
        QHeaderView::section { background-color: #3a3a3a; color: #ffffff; border: 1px solid #444444; padding: 4px; font-weight: bold; }
        QPushButton { background-color: #3a3a3a; color: #ffffff; border: 1px solid #555555; border-radius: 4px; padding: 6px; }
        QPushButton:hover { background-color: #505050; }
        QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox { background-color: #3a3a3a; color: #ffffff; border: 1px solid #555555; padding: 2px; }
    """)
    
    bot_app = BacktesterApp()
    bot_app.window.showMaximized()
    
    sys.exit(app.exec())

if __name__ == "__main__":
    main()