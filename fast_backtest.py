import pandas as pd
from numba import njit
import os

os.environ['NUMBA_DISABLE_JIT'] = '1'

@njit
def faster_loop(data,start_hour, start_minute, entry_amount, sl, tp):
    wins = 0
    loses = 0
    tota_ltrades = 0
    net_profit = 0
    for i in range(len(data)):
        minute = data[i, 0]
        hour = data[i, 1]
        day = data[i, 2]
        month = data[i, 3]
        year = data[i, 4]
        channel_bot = data[i, 5]
        channel_top = data[i, 6]
        open = data[i, 7]
        close = data[i, 8]
        high = data[i, 9]
        low = data[i, 10]
        just_opened_long = False
        just_opened_short = False

        if hour == start_hour and minute == start_minute:
            already_opened_this_channel = False
            second_opened_this_channel = False
        
        in_time_range = actual_id >= self.limit_time
    wins = wins/tota_ltrades 
    return net_profit, tota_ltrades


class FastBacktester:
    def __init__(self, df_candles, settings:dict):
        self.df = df_candles.copy()       
        self.settings = settings.copy()
        
        self.transaction_status = 0
        self.actual_sl = None
        self.actual_tp = None
        self.actual_entry = None
        self.actual_qty = 0.0
        
        self.actual_entry_2 = None
        self.actual_qty_2 = 0.0
        self.second_opened_this_channel = False
        
        self.main_loses = 0
        self.double_loses = 0
        self.main_wins = 0
        self.double_wins = 0
        self.eod_wins = 0
        self.eod_loses = 0
        self.white_candles = 0
        self.sussy_candles = 0
        
        self.actual_losestreak = 0
        self.net_profit = 0.0
        self.lose_dictionary = dict()
        self.actual_multiplier = 1.0
        self.trade_was_shredded = False
        
        self.start_hour = int(settings['start_hour'])
        self.start_minute = int(settings['start_minute'])
        self.channel_duration = int(settings['channel_duration'])
        self.use_body = bool(settings['use_body'])
        self.candle_count = int(settings['candle_count'].split()[0])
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
        
        self.in_channel = False
        self.channel_top = None
        self.channel_bottom = None
        self.already_opened_this_channel = False
        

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
        self.df['Minute'] = self.df.index.Minute
        self.df['Hour'] = self.df.index.Hour
        self.df['Day'] = self.df.index.Day
        self.df['Month'] = self.df.index.Month
        self.df['Year'] = self.df.index.Year

        
        core = self.df_candles[['Minute','Hour','Day','Month','Year','Channel_Top' , 'Channel_Bottom' , 'Open' , 'Close' , 'High' , 'Low' ]].to_numpy()

        if self.use_days_limit:
            self.limit_time = self.df.index.max() - pd.Timedelta(days=self.days_back)
        else:
            self.limit_time = self.df.index.min()


        for row in self.df.itertuples():
            just_opened_long = False
            just_opened_short = False
            actual_id = row.Index
            open_price = row.Open
            close_price = row.Close
            high_price = row.High
            low_price = row.Low

            channel_top = row.Channel_Top
            channel_bottom = row.Channel_Bottom
            
            if actual_id.hour == self.start_hour and actual_id.minute == self.start_minute:
                self.already_opened_this_channel = False
                self.second_opened_this_channel = False

            in_time_range = actual_id >= self.limit_time

            # === OTWIERANIE GŁÓWNYCH POZYCJI ===
            if self.transaction_status == 0:
                if pd.notna(channel_bottom) and pd.notna(channel_top):
                    channel_height = channel_top - channel_bottom
                    
                    if self.min_candle_height <= channel_height <= self.max_candle_height and in_time_range:
                        buyEntry = channel_top + channel_height * self.entry_height
                        sellEntry = channel_bottom - channel_height * self.entry_height
                        
                        mainBuyTP = channel_top + channel_height * self.tp
                        mainBuySL = channel_bottom - channel_height * self.sl
                        mainSellTP = channel_bottom - channel_height * self.tp
                        mainSellSL = channel_top + channel_height * self.sl

                        if self.actual_losestreak == 0:
                            multiplier = 1.0
                        elif self.actual_losestreak == 1:
                            multiplier = self.multiplier_1
                        elif self.actual_losestreak == 2:
                            multiplier = self.multiplier_2
                        elif self.actual_losestreak == 3:
                            multiplier = self.multiplier_3
                        elif self.actual_losestreak == 4:
                            multiplier = self.multiplier_4
                        elif self.actual_losestreak == 5:
                            multiplier = self.multiplier_5
                        else:
                            multiplier = self.multiplier_1
                        
                        lot_size = self.entry_amount * multiplier

                        # DETEKCJA ŻÓŁTEJ ŚWIECY (SHREDDER BAR)
                        if not self.already_opened_this_channel:
                            if high_price >= buyEntry and low_price <= sellEntry:
                                self.sussy_candles += 1
                                self.trade_was_shredded = True

                        # otwieranie longa
                        if high_price >= buyEntry and not self.already_opened_this_channel:
                            self.transaction_status = 1
                            just_opened_long = True
                            self.actual_multiplier = multiplier
                            self.actual_tp = mainBuyTP
                            self.actual_sl = mainBuySL
                            self.actual_entry = buyEntry
                            self.already_opened_this_channel = True
                            distance_tp = channel_height * self.tp
                            self.actual_qty = (self.entry_amount * multiplier) / distance_tp if distance_tp != 0 else 0
                            
                            
                        # otwierania shorta
                        elif low_price <= sellEntry and not self.already_opened_this_channel:
                            self.transaction_status = -1
                            just_opened_short = True
                            self.actual_multiplier = multiplier
                            self.actual_tp = mainSellTP
                            self.actual_sl = mainSellSL
                            self.actual_entry = sellEntry
                            self.already_opened_this_channel = True
                            distance_tp = channel_height * self.tp
                            self.actual_qty = (self.entry_amount * multiplier) / distance_tp if distance_tp != 0 else 0
                            
                            
            # === ZAMYKANIE EOD (KONIEC DNIA) ===
            if self.transaction_status != 0:
                is_friday = actual_id.weekday() == 4
                time_to_close = False
                
                if is_friday and self.close_friday:
                    if actual_id.hour == self.friday_close_hour:
                        time_to_close = True
                elif self.close_eod:
                    if actual_id.hour == self.close_hour:
                        time_to_close = True
                        
                if time_to_close:
                    won_amount = 0.0
                    
                    if self.transaction_status in [1, 2]:
                        won_amount = (close_price - self.actual_entry) * self.actual_qty
                        self.net_profit += won_amount
                        
                    elif self.transaction_status in [-1, -2]:
                        won_amount = (self.actual_entry - close_price) * self.actual_qty
                        self.net_profit += won_amount
                        
                    if won_amount > 0:
                        self.eod_wins += 1
                    elif won_amount < 0:
                        self.eod_loses += 1
                    self.white_candles += 1

                    # Zamknięcie Drugiej Pozycji (EOD)
                    if self.transaction_status in [2, -2]:
                        if self.transaction_status == 2:
                            won_amount_2 = (close_price - self.actual_entry_2) * self.actual_qty_2
                            self.net_profit += won_amount_2
                        else:
                            won_amount_2 = (self.actual_entry_2 - close_price) * self.actual_qty_2
                            self.net_profit += won_amount_2
                    
                    self.transaction_status = 0
                    self.trade_was_shredded = False
                    self.actual_sl = None
                    self.actual_tp = None
                    self.actual_entry = None
                    self.actual_entry_2 = None
                    continue

            # === LOGIKA LONG ===
            if self.transaction_status in [1, 2]:
                
                # 1. OTWIERANIE DRUGIEJ POZYCJI (LONG)
                if self.transaction_status == 1 and not self.second_opened_this_channel and self.second_trade_stake > 0 and not just_opened_long:
                    secondBuyEntry = channel_top - channel_height * self.second_trade_procent
                    if low_price <= secondBuyEntry:
                        self.actual_entry_2 = secondBuyEntry
                        dist_to_second_tp = self.actual_tp - secondBuyEntry
                        stake_multiplier = self.second_trade_stake / 100.0 
                        self.actual_qty_2 = (self.entry_amount * self.actual_multiplier * stake_multiplier) / dist_to_second_tp if dist_to_second_tp != 0 else 0
                        self.second_opened_this_channel = True
                        self.transaction_status = 2
                        
                                        
                # 2. ZAMYKANIE NA TAKE PROFIT (LONG)
                if high_price >= self.actual_tp:
                    won_amount_1 = (self.actual_tp - self.actual_entry) * self.actual_qty
                    is_fake_win = self.trade_was_shredded and won_amount_1 > 0
                    
                    if is_fake_win:
                        estimated_loss_dist = channel_height * (1.0 + self.entry_height + self.sl)
                        won_amount_1 = -1 * estimated_loss_dist * self.actual_qty
                        self.main_loses += 1
                    else:
                        self.main_wins += 1
                        
                    self.net_profit += won_amount_1
                    
                    if self.transaction_status == 2:
                        won_amount_2 = (self.actual_tp - self.actual_entry_2) * self.actual_qty_2
                        if is_fake_win:
                            won_amount_2 = -abs(won_amount_2) 
                            self.double_loses += 1
                        else:
                            self.double_wins += 1
                            
                        self.net_profit += won_amount_2
                        
                        
                    if is_fake_win:
                        self.actual_losestreak += 1
                    else:
                        self.lose_dictionary[self.actual_losestreak] = self.lose_dictionary.get(self.actual_losestreak, 0) + 1
                        self.actual_losestreak = 0
                        
                    self.trade_was_shredded = False
                    self.actual_sl = None; self.actual_tp = None; self.actual_entry = None; self.actual_entry_2 = None
                    self.transaction_status = 0

                # 3. ZAMYKANIE NA STOP LOSS (LONG)
                elif low_price <= self.actual_sl:
                    won_amount_1 = (self.actual_sl - self.actual_entry) * self.actual_qty
                    self.net_profit += won_amount_1
                    self.main_loses += 1
                    
                    
                    if self.transaction_status == 2:
                        won_amount_2 = (self.actual_sl - self.actual_entry_2) * self.actual_qty_2
                        self.net_profit += won_amount_2
                        self.double_loses += 1
                        
                    self.actual_losestreak += 1
                    self.trade_was_shredded = False
                    self.actual_sl = None; self.actual_tp = None; self.actual_entry = None; self.actual_entry_2 = None
                    self.transaction_status = 0

            # === LOGIKA SHORT ===
            if self.transaction_status in [-1, -2]:
                
                # 1. OTWIERANIE DRUGIEJ POZYCJI (SHORT)
                if self.transaction_status == -1 and not self.second_opened_this_channel and self.second_trade_stake > 0 and not just_opened_short:
                    secondSellEntry = channel_bottom + channel_height * self.second_trade_procent
                    if high_price >= secondSellEntry:
                        self.actual_entry_2 = secondSellEntry
                        dist_to_second_tp = secondSellEntry - self.actual_tp
                        stake_multiplier = self.second_trade_stake / 100.0 
                        self.actual_qty_2 = (self.entry_amount * self.actual_multiplier * stake_multiplier) / dist_to_second_tp if dist_to_second_tp != 0 else 0
                        self.second_opened_this_channel = True
                        self.transaction_status = -2
                    
                # 2. ZAMYKANIE NA TAKE PROFIT (SHORT)
                if low_price <= self.actual_tp:
                    won_amount_1 = (self.actual_entry - self.actual_tp) * self.actual_qty
                    is_fake_win = self.trade_was_shredded and won_amount_1 > 0
                    
                    if is_fake_win:
                        estimated_loss_dist = channel_height * (1.0 + self.entry_height + self.sl)
                        won_amount_1 = -1 * estimated_loss_dist * self.actual_qty
                        self.main_loses += 1
                    else:
                        self.main_wins += 1
                        
                    self.net_profit += won_amount_1
                    
                    if self.transaction_status == -2:
                        won_amount_2 = (self.actual_entry_2 - self.actual_tp) * self.actual_qty_2
                        if is_fake_win:
                            won_amount_2 = -abs(won_amount_2)
                            self.double_loses += 1
                        else:
                            self.double_wins += 1
                            
                        self.net_profit += won_amount_2
                        
                    if is_fake_win:
                        self.actual_losestreak += 1
                    else:
                        self.lose_dictionary[self.actual_losestreak] = self.lose_dictionary.get(self.actual_losestreak, 0) + 1
                        self.actual_losestreak = 0
                        
                    self.trade_was_shredded = False
                    self.actual_sl = None; self.actual_tp = None; self.actual_entry = None; self.actual_entry_2 = None
                    self.transaction_status = 0
                    
                # 3. ZAMYKANIE NA STOP LOSS (SHORT)
                elif high_price >= self.actual_sl:
                    won_amount_1 = (self.actual_entry - self.actual_sl) * self.actual_qty
                    self.net_profit += won_amount_1
                    self.main_loses += 1
                    
                    if self.transaction_status == -2:
                        won_amount_2 = (self.actual_entry_2 - self.actual_sl) * self.actual_qty_2
                        self.net_profit += won_amount_2
                        self.double_loses += 1
                        
                    self.actual_losestreak += 1
                    self.trade_was_shredded = False
                    self.actual_sl = None; self.actual_tp = None; self.actual_entry = None; self.actual_entry_2 = None
                    self.transaction_status = 0

    def get_results(self):
        total_wins = self.main_wins + self.double_wins
        total_trades = total_wins + self.main_loses + self.double_loses
        win_rate = (total_wins / max(1, total_trades)) * 100

        #drawdown, ilosc pipsow zarobionych na transakcje
        return win_rate, self.net_profit, total_trades


if __name__ == "__main__":
    print("Rozpoczynam testy izolowane...")
    import numpy as np
    
    # 1. Tworzymy sztucznego DataFrame'a udającego dane z giełdy
    dates = pd.date_range("2023-01-01", periods=10, freq="1H")
    mock_df = pd.DataFrame({
        "Open": np.random.rand(10),
        "Close": np.random.rand(10),
        "High": np.random.rand(10),
        "Low": np.random.rand(10),
        "Channel_Top": np.random.rand(10),
        "Channel_Bottom": np.random.rand(10)
    }, index=dates)
    
    # 2. Tworzymy sztuczny słownik z ustawieniami
    mock_settings = {
        "start_hour": 8, 
        "start_minute": 0
    }
    
    # 3. WYWOŁANIE FUNKCJI - To tutaj Numba budzi się do życia!
    try:
        faster_loop(mock_df, mock_settings)
        print("✅ Sukces! Funkcja wykonała się bez błędów.")
    except Exception as e:
        print("❌ Wykryto błąd!")
        print(e)