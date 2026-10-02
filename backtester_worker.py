import time
import traceback
from PySide6.QtCore import QThread, Signal
# Upewnij się, że Twój silnik znajduje się w pliku 'backtester.py'
from backtester import Backtester 

class BacktestWorker(QThread):
    # Sygnały do komunikacji z głównym UI (żeby aktualizować tabele z innego wątku)
    finished = Signal(object, float) # Zwraca (obiekt_silnika_backtestera, czas_wykonania)
    error = Signal(str)

    def __init__(self, connector, symbol, timeframe, days_back, settings):
        super().__init__()
        self.connector = connector
        self.symbol = symbol
        self.timeframe = timeframe
        self.days_back = days_back
        self.settings = settings

    def run(self):
        try:
            start_time = time.perf_counter()
            
            # 1. Pobieranie danych giełdowych z API
            df_candles = self.connector.fetch_candles(
                symbol=self.symbol, 
                timeframe=self.timeframe, 
                days_back=self.days_back
            )
            
            if df_candles.empty:
                raise ValueError("Brak danych (pusty DataFrame).")

            # 2. Odpalenie głównego silnika z Pythonową logiką
            silnik = Backtester(df_candles, self.settings)
            silnik.backtest()

            execution_time = time.perf_counter() - start_time
            
            # 3. Zwracamy gotowy silnik (z historią transakcji) do głównego wątku
            self.finished.emit(silnik, execution_time)

        except Exception as e:
            full_error = traceback.format_exc()
            self.error.emit(f"{str(e)}\n\nSzczegóły:\n{full_error}")