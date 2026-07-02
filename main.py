import sys
import os
from PySide6.QtWidgets import QApplication, QMessageBox, QHeaderView
from PySide6.QtCore import QFile
from PySide6.QtUiTools import QUiLoader
#import qdarktheme

from settings_parser import get_settings
from data_fetcher import CapitalConnector
# from backtester import Backtester  # Odkomentujemy to w kolejnym kroku

def main():
    app = QApplication(sys.argv)
    #qdarktheme.setup_theme("dark")

    # Wymuszamy ścieżkę absolutną do folderu, w którym leży main.py
    script_dir = os.path.dirname(os.path.abspath(__file__))
    ui_file_path = os.path.join(script_dir, "MainUi.ui")

    ui_file = QFile(ui_file_path)
    
    # Zabezpieczenie na przyszłość, żeby od razu wiedzieć o co chodzi
    if not ui_file.open(QFile.ReadOnly):
        print(f"❌ BŁĄD KRYTYCZNY: Nie znaleziono pliku UI pod ścieżką: {ui_file_path}")
        sys.exit(-1)
        
    loader = QUiLoader()
    window = loader.load(ui_file)
    ui_file.close()

    # Inicjalizujemy wtyczkę Capitala
    capita_connector = CapitalConnector("QcnoiLTbXdNgJSzZ","Pawelski11!","piratPL620@gmail.com")

    # Ustawiamy tabele w UI (żeby była gotowa)
    window.tableWidget.setColumnCount(6)
    window.tableWidget.setHorizontalHeaderLabels([
        "Data wejścia", "Typ", "Cena wejścia", "Cena wyjścia", "Zysk/Strata ($)", "Status"
    ])
    window.tableWidget.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)

    def start_bot():
        # 1. Zczytujemy dane z okienek PO KLIKNIĘCIU
        try:
            settings = get_settings(window)
        except ValueError as e:
            QMessageBox.critical(window, "Błąd", "Wypełnij poprawnie wszystkie pola liczbowe!")
            return

        print("\n🔥 BOT WYSTARTOWAŁ! 🔥")
        print(f"Ustawienia: {settings['symbol']} | {settings['timeframe']} | {settings['days_back']} dni")
        
        # 2. Pobieramy dane używając ustawień z UI (zadziała nasz mądry Caching!)
        df_candles = capita_connector.fetch_candles(
            symbol=settings['symbol'], 
            timeframe=settings['timeframe'], 
            days_back=settings['days_back']
        )
        
        if df_candles.empty:
            QMessageBox.critical(window, "Błąd", "Nie udało się pobrać danych (Brak świeczek).")
            return
            
        print("\nOto pierwsze 5 wierszy gotowych do backtestu:")
        print(df_candles.head())

        # 3. TODO: Tu odpalimy silnik Backtestera
        # silnik = Backtester(df_candles, settings)
        # wyniki = silnik.run()

    # PODPIĘCIE PRZYCISKU
    window.btn_start.clicked.connect(start_bot)

    window.showMaximized()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()