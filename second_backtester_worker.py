import time
import traceback
from PySide6.QtCore import QThread, Signal
from second_backtester import SecondBacktester

class SecondBacktestWorker(QThread):
    finished = Signal(object, float)  # Zwraca (obiekt_silnika_second_backtestera, czas_wykonania)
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

            df_candles = self.connector.fetch_candles(
                symbol=self.symbol,
                timeframe=self.timeframe,
                days_back=self.days_back
            )

            if df_candles.empty:
                raise ValueError("Brak danych (pusty DataFrame).")

            silnik = SecondBacktester(df_candles, self.settings)
            silnik.backtest()

            execution_time = time.perf_counter() - start_time
            self.finished.emit(silnik, execution_time)

        except Exception as e:
            full_error = traceback.format_exc()
            self.error.emit(f"{str(e)}\n\nSzczegóły:\n{full_error}")