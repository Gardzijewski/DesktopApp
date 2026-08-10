import pandas as pd
import numpy as np
from numba import njit
import os
import time 

# Wyłączamy kompilację na czas testów w VS Code
#os.environ['NUMBA_DISABLE_JIT'] = '1'

# ==========================================
# ŚWIAT ROBOTNIKA (NUMBA)
# ==========================================
@njit(nogil=True)
def faster_loop(data, start_hour, start_minute, entry_amount, sl, tp, min_candle_height, max_candle_height, entry_height, multiplier_1, multiplier_2, multiplier_3, multiplier_4, multiplier_5, close_friday, friday_close_hour, close_eod, close_hour, second_trade_procent, second_trade_stake):
    
    # 1. Deklaracja stanu początkowego (Pamięć bota)
    transaction_status = 0
    actual_losestreak = 0
    actual_tp = 0.0
    actual_sl = 0.0
    actual_entry = 0.0
    actual_qty = 0.0
    actual_entry_2 = 0.0
    actual_qty_2 = 0.0
    actual_multiplier = 1.0

    already_opened_this_channel = False
    second_opened_this_channel = False
    trade_was_shredded = False

    # Liczniki statystyk
    net_profit = 0.0
    main_loses = 0
    main_wins = 0
    double_loses = 0
    double_wins = 0
    eod_wins = 0
    eod_loses = 0
    white_candles = 0

    # 2. Główna pętla w prędkości światła
    for i in range(len(data)):
        minute = data[i, 0]
        hour = data[i, 1]
        day = data[i, 2]
        month = data[i, 3]
        year = data[i, 4]
        channel_top = data[i, 5]
        channel_bot = data[i, 6]
        open_price = data[i, 7]
        close_price = data[i, 8]
        high_price = data[i, 9]
        low_price = data[i, 10]
        is_friday = data[i, 11]

        just_opened_long = False
        just_opened_short = False

        if hour == start_hour and minute == start_minute:
            already_opened_this_channel = False
            second_opened_this_channel = False
                
        # === OTWIERANIE GŁÓWNYCH POZYCJI ===
        if transaction_status == 0:
            # W Numbie nan != nan, to najszybszy sposób na sprawdzenie czy kanał nie jest pusty
            if channel_bot == channel_bot and channel_top == channel_top:
                channel_height = channel_top - channel_bot
                        
                if min_candle_height <= channel_height <= max_candle_height:
                    buyEntry = channel_top + channel_height * entry_height
                    sellEntry = channel_bot - channel_height * entry_height
                    
                    mainBuyTP = channel_top + channel_height * tp
                    mainBuySL = channel_bot - channel_height * sl
                    mainSellTP = channel_bot - channel_height * tp
                    mainSellSL = channel_top + channel_height * sl

                    if actual_losestreak == 0:
                        multiplier = 1.0
                    elif actual_losestreak == 1:
                        multiplier = multiplier_1
                    elif actual_losestreak == 2:
                        multiplier = multiplier_2
                    elif actual_losestreak == 3:
                        multiplier = multiplier_3
                    elif actual_losestreak == 4:
                        multiplier = multiplier_4
                    elif actual_losestreak == 5:
                        multiplier = multiplier_5
                    else:
                        multiplier = multiplier_1
                    
                    lot_size = entry_amount * multiplier

                    if not already_opened_this_channel:
                        if high_price >= buyEntry and low_price <= sellEntry:
                            trade_was_shredded = True

                    # otwieranie longa
                    if high_price >= buyEntry and not already_opened_this_channel:
                        transaction_status = 1
                        just_opened_long = True
                        actual_multiplier = multiplier
                        actual_tp = mainBuyTP
                        actual_sl = mainBuySL
                        actual_entry = buyEntry
                        already_opened_this_channel = True
                        distance_tp = channel_height * tp
                        actual_qty = (entry_amount * multiplier) / distance_tp if distance_tp != 0 else 0
                        
                    # otwierania shorta
                    elif low_price <= sellEntry and not already_opened_this_channel:
                        transaction_status = -1
                        just_opened_short = True
                        actual_multiplier = multiplier
                        actual_tp = mainSellTP
                        actual_sl = mainSellSL
                        actual_entry = sellEntry
                        already_opened_this_channel = True
                        distance_tp = channel_height * tp
                        actual_qty = (entry_amount * multiplier) / distance_tp if distance_tp != 0 else 0
                                
        # === ZAMYKANIE EOD (KONIEC DNIA) ===
        if transaction_status != 0:
            time_to_close = False
            
            if is_friday == 1 and close_friday:
                if hour == friday_close_hour:
                    time_to_close = True
            elif close_eod:
                if hour == close_hour:
                    time_to_close = True
                    
            if time_to_close:
                won_amount = 0.0
                
                if transaction_status in [1, 2]:
                    won_amount = (close_price - actual_entry) * actual_qty
                    net_profit += won_amount
                    
                elif transaction_status in [-1, -2]:
                    won_amount = (actual_entry - close_price) * actual_qty
                    net_profit += won_amount
                    
                if won_amount > 0:
                    eod_wins += 1
                elif won_amount < 0:
                    eod_loses += 1
                white_candles += 1

                # Zamknięcie Drugiej Pozycji (EOD)
                if transaction_status in [2, -2]:
                    if transaction_status == 2:
                        won_amount_2 = (close_price - actual_entry_2) * actual_qty_2
                        net_profit += won_amount_2
                    else:
                        won_amount_2 = (actual_entry_2 - close_price) * actual_qty_2
                        net_profit += won_amount_2
                
                transaction_status = 0
                trade_was_shredded = False
                actual_sl = 0.0
                actual_tp = 0.0
                actual_entry = 0.0
                actual_entry_2 = 0.0
                continue

        # === LOGIKA LONG ===
        if transaction_status in [1, 2]:
            
            # 1. OTWIERANIE DRUGIEJ POZYCJI (LONG)
            if transaction_status == 1 and not second_opened_this_channel and second_trade_stake > 0 and not just_opened_long:
                secondBuyEntry = channel_top - channel_height * second_trade_procent
                if low_price <= secondBuyEntry:
                    actual_entry_2 = secondBuyEntry
                    dist_to_second_tp = actual_tp - secondBuyEntry
                    stake_multiplier = second_trade_stake / 100.0 
                    actual_qty_2 = (entry_amount * actual_multiplier * stake_multiplier) / dist_to_second_tp if dist_to_second_tp != 0 else 0
                    second_opened_this_channel = True
                    transaction_status = 2
                                    
            # 2. ZAMYKANIE NA TAKE PROFIT (LONG)
            if high_price >= actual_tp:
                won_amount_1 = (actual_tp - actual_entry) * actual_qty
                is_fake_win = trade_was_shredded and won_amount_1 > 0
                
                if is_fake_win:
                    estimated_loss_dist = channel_height * (1.0 + entry_height + sl)
                    won_amount_1 = -1 * estimated_loss_dist * actual_qty
                    main_loses += 1
                else:
                    main_wins += 1
                    
                net_profit += won_amount_1
                
                if transaction_status == 2:
                    won_amount_2 = (actual_tp - actual_entry_2) * actual_qty_2
                    if is_fake_win:
                        won_amount_2 = -abs(won_amount_2) 
                        double_loses += 1
                    else:
                        double_wins += 1
                        
                    net_profit += won_amount_2
                    
                if is_fake_win:
                    actual_losestreak += 1
                else:
                    actual_losestreak = 0
                    
                trade_was_shredded = False
                actual_sl = 0.0
                actual_tp = 0.0
                actual_entry = 0.0 
                actual_entry_2 = 0.0
                transaction_status = 0

            # 3. ZAMYKANIE NA STOP LOSS (LONG)
            elif low_price <= actual_sl:
                won_amount_1 = (actual_sl - actual_entry) * actual_qty
                net_profit += won_amount_1
                main_loses += 1
                
                if transaction_status == 2:
                    won_amount_2 = (actual_sl - actual_entry_2) * actual_qty_2
                    net_profit += won_amount_2
                    double_loses += 1
                    
                actual_losestreak += 1
                trade_was_shredded = False
                actual_sl = 0.0 
                actual_tp = 0.0
                actual_entry = 0.0
                actual_entry_2 = 0.0
                transaction_status = 0

        # === LOGIKA SHORT ===
        if transaction_status in [-1, -2]:
            
            # 1. OTWIERANIE DRUGIEJ POZYCJI (SHORT)
            if transaction_status == -1 and not second_opened_this_channel and second_trade_stake > 0 and not just_opened_short:
                secondSellEntry = channel_bot + channel_height * second_trade_procent
                if high_price >= secondSellEntry:
                    actual_entry_2 = secondSellEntry
                    dist_to_second_tp = secondSellEntry - actual_tp
                    stake_multiplier = second_trade_stake / 100.0 
                    actual_qty_2 = (entry_amount * actual_multiplier * stake_multiplier) / dist_to_second_tp if dist_to_second_tp != 0 else 0
                    second_opened_this_channel = True
                    transaction_status = -2
                
            # 2. ZAMYKANIE NA TAKE PROFIT (SHORT)
            if low_price <= actual_tp:
                won_amount_1 = (actual_entry - actual_tp) * actual_qty
                is_fake_win = trade_was_shredded and won_amount_1 > 0
                
                if is_fake_win:
                    estimated_loss_dist = channel_height * (1.0 + entry_height + sl)
                    won_amount_1 = -1 * estimated_loss_dist * actual_qty
                    main_loses += 1
                else:
                    main_wins += 1
                    
                net_profit += won_amount_1
                
                if transaction_status == -2:
                    won_amount_2 = (actual_entry_2 - actual_tp) * actual_qty_2
                    if is_fake_win:
                        won_amount_2 = -abs(won_amount_2)
                        double_loses += 1
                    else:
                        double_wins += 1
                        
                    net_profit += won_amount_2
                    
                if is_fake_win:
                    actual_losestreak += 1
                else:
                    actual_losestreak = 0
                    
                trade_was_shredded = False
                actual_sl = 0.0 
                actual_tp = 0.0 
                actual_entry = 0.0 
                actual_entry_2 = 0.0
                transaction_status = 0
                
            # 3. ZAMYKANIE NA STOP LOSS (SHORT)
            elif high_price >= actual_sl:
                won_amount_1 = (actual_entry - actual_sl) * actual_qty
                net_profit += won_amount_1
                main_loses += 1
                
                if transaction_status == -2:
                    won_amount_2 = (actual_entry_2 - actual_sl) * actual_qty_2
                    net_profit += won_amount_2
                    double_loses += 1
                    
                actual_losestreak += 1
                trade_was_shredded = False
                actual_sl = 0.0 
                actual_tp = 0.0 
                actual_entry = 0.0 
                actual_entry_2 = 0.0
                transaction_status = 0

    # === PODSUMOWANIE PO PĘTLI ===
    total_trades = main_wins + double_wins + main_loses + double_loses
    win_rate = 0.0
    if total_trades != 0:        
        win_rate = ((main_wins + double_wins) / total_trades) * 100.0 

    return net_profit, total_trades, win_rate

# ==========================================
# ŚWIAT MANAGERA (PANDAS)
# ==========================================
class FastBacktester:
    def __init__(self, df_candles, settings:dict):
        self.df = df_candles.copy()       
        self.settings = settings.copy()
        
        self.start_hour = int(settings['start_hour'])
        self.start_minute = int(settings['start_minute'])
        self.channel_duration = int(settings['channel_duration'])
        self.use_body = bool(settings['use_body'])
        self.candle_count = int(str(settings['candle_count']).split()[0])
        self.min_candle_height = float(settings['min_candle_height'])
        self.max_candle_height = float(settings['max_candle_height'])

        self.entry_amount = float(settings['entry_amount'])
        self.spread = float(settings['spread'])

        self.entry_height = float(settings['first_trade_percent']) / 100.0
        self.tp = float(settings['take_profit']) / 100
        self.sl = float(settings['stop_loss']) / 100

        self.second_trade_procent = float(settings['second_trade_percent']) / 100.0
        self.second_trade_stake = float(settings['second_trade_stake'])

        self.allow_jump = bool(settings['allow_jump'])
        self.close_eod = bool(settings['close_eod'])
        self.close_hour = int(settings['close_hour'])
        self.close_friday = bool(settings['close_friday'])
        self.friday_close_hour = int(settings['friday_close_hour'])

        self.multiplier_1 = float(settings['multiplier_1'])
        self.multiplier_2 = float(settings['multiplier_2'])
        self.multiplier_3 = float(settings['multiplier_3'])
        self.multiplier_4 = float(settings['multiplier_4'])
        self.multiplier_5 = float(settings['multiplier_5'])

        self.use_days_limit = settings.get('use_days_limit', True) 
        self.days_back = int(settings['days_back'])
        
        # Zmienne wynikowe zapisane po odpaleniu pętli
        self.net_profit = 0.0
        self.total_trades = 0
        self.win_rate = 0.0

    def backtest(self):
        # tworzenie kanalu
        self.df['Channel_Top'] = None
        self.df['Channel_Bottom'] = None

        is_filtered = (self.df.index.hour == self.start_hour) & (self.df.index.minute == self.start_minute)
        
        if self.use_body:
            choosing_top = self.df[["Open","Close"]].max(axis=1)
            channel_top = choosing_top.rolling(window=self.candle_count).max().shift(1)
            choosing_bot = self.df[["Open","Close"]].min(axis=1)
            channel_bottom = choosing_bot.rolling(window=self.candle_count).min().shift(1)
        else:
            channel_top = self.df["High"].rolling(window=self.candle_count).max().shift(1)
            channel_bottom = self.df["Low"].rolling(window=self.candle_count).min().shift(1)
            
        self.df.loc[is_filtered, 'Channel_Top'] = channel_top
        self.df.loc[is_filtered, 'Channel_Bottom'] = channel_bottom
    
        # wyznaczanie calego kanalu
        if self.settings["timeframe"] == "15m":
            time_limit = self.channel_duration//15
        elif self.settings["timeframe"] == "30m":
            time_limit = self.channel_duration//30
        elif self.settings["timeframe"] == "1H":
            time_limit = self.channel_duration//60
        elif self.settings["timeframe"] == "4H":
            time_limit = self.channel_duration//240
        else:
            time_limit = 1
            
        self.df["Channel_Top"] = self.df["Channel_Top"].ffill(limit=time_limit)
        self.df["Channel_Bottom"] = self.df["Channel_Bottom"].ffill(limit=time_limit) 
        
        # Wyciąganie czasu do kolumn (MAŁE LITERY W PANDAS)
        self.df['Minute'] = self.df.index.minute
        self.df['Hour'] = self.df.index.hour
        self.df['Day'] = self.df.index.day
        self.df['Month'] = self.df.index.month
        self.df['Year'] = self.df.index.year
        # Zapisujemy jako Int (0 lub 1), bo Numba lepiej to trawi niż obiekty boolean z Pandas
        self.df['IsFriday'] = (self.df.index.weekday == 4).astype(int)

        if self.use_days_limit:
            self.limit_time = self.df.index.max() - pd.Timedelta(days=self.days_back)
        else:
            self.limit_time = self.df.index.min()

        # Filtracja przed Numbą
        df_filtered = self.df[self.df.index >= self.limit_time]

        # Konwersja do macierzy NumPy
        core = df_filtered[['Minute','Hour','Day','Month','Year','Channel_Top' , 'Channel_Bottom' , 'Open' , 'Close' , 'High' , 'Low', 'IsFriday']].to_numpy()

        # ODPALENIE SILNIKA JIT Z WSZYSTKIMI ARGUMENTAMI
        self.net_profit, self.total_trades, self.win_rate = faster_loop(
            core,
            self.start_hour,
            self.start_minute,
            self.entry_amount,
            self.sl,
            self.tp,
            self.min_candle_height,
            self.max_candle_height,
            self.entry_height,
            self.multiplier_1,
            self.multiplier_2,
            self.multiplier_3,
            self.multiplier_4,
            self.multiplier_5,
            self.close_friday,
            self.friday_close_hour,
            self.close_eod,
            self.close_hour,
            self.second_trade_procent,
            self.second_trade_stake
        )

    def get_results(self):
        return self.win_rate, self.net_profit, self.total_trades


if __name__ == "__main__":
    print("Rozpoczynam testy wydajnościowe...")
    import numpy as np
    import time
    
    # 1. Tworzymy duży, sztuczny DataFrame (10 000 świec)
    dates = pd.date_range("2023-01-01", periods=10000, freq="1h")
    mock_df = pd.DataFrame({
        "Open": np.random.rand(10000),
        "Close": np.random.rand(10000),
        "High": np.random.rand(10000),
        "Low": np.random.rand(10000)
    }, index=dates)
    
    mock_settings = {
        'start_hour': '8', 'start_minute': '0', 'channel_duration': '240', 'use_body': False, 
        'candle_count': '3 świece', 'min_candle_height': '10', 'max_candle_height': '100', 
        'entry_amount': '1000', 'spread': '1.0', 'first_trade_percent': '10', 'take_profit': '50', 
        'stop_loss': '50', 'second_trade_percent': '0', 'second_trade_stake': '0', 
        'allow_jump': False, 'close_eod': True, 'close_hour': '22', 'close_friday': True, 
        'friday_close_hour': '22', 'multiplier_1': '1', 'multiplier_2': '1', 'multiplier_3': '1', 
        'multiplier_4': '1', 'multiplier_5': '1', 'use_days_limit': False, 'days_back': '365', 
        'timeframe': '1H'
    }
    
    try:
        tester = FastBacktester(mock_df, mock_settings)
        
        # --- TEST 1: PIERWSZE URUCHOMIENIE (KOMPILACJA) ---
        print("\nOdpalam po raz pierwszy (Trwa kompilacja JIT do C...)")
        t0 = time.time()
        tester.backtest()
        t1 = time.time()
        print(f"Czas pierwszego uruchomienia: {t1-t0:.4f} sekundy")
        
        # --- TEST 2: SYMULACJA OPTUNY (10 000 PRÓB) ---
        print("\nOdpalam 10 000 backtestów z rzędu (Prędkość maszynowa)...")
        t0 = time.time()
        for _ in range(10000):
            tester.backtest()
        t1 = time.time()
        
        calkowity_czas = t1 - t0
        sredni_czas = calkowity_czas / 10000
        
        print(f"✅ Sukces! Zakończono 10 000 pełnych backtestów.")
        print(f"Łączny czas dla 10k prób: {calkowity_czas:.4f} sekundy")
        print(f"Średni czas JEDNEGO backtestu: {sredni_czas:.6f} sekundy!")
        
    except Exception as e:
        print("❌ Wykryto błąd!")
        import traceback
        traceback.print_exc()