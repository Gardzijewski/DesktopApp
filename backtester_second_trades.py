import pandas as pd

class BacktesterSecond:
    def __init__(self, df_candles, settings:dict):
        self.trade_history = []
        self.df = df_candles.copy()       
        self.settings = settings.copy()
        
        self.transaction_status = 0
        self.theoretical_status = 0 # 0 = Brak aktywacji, 1 = Wirtualny Long, -1 = Wirtualny Short
        self.actual_sl = None
        self.actual_tp = None
        self.actual_entry = None
        self.actual_qty = 0.0
        
        self.main_loses = 0
        self.main_wins = 0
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

        # Punkt aktywacji wirtualnej 1. pozycji
        self.entry_height = float(settings['first_trade_percent']) / 100.0
        # Punkt fizycznego otwarcia 2. pozycji
        self.second_trade_percent = float(settings['second_trade_percent']) / 100.0
        
        self.tp = float(settings['take_profit']) / 100.0
        self.sl = float(settings['stop_loss']) / 100.0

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
        self.multiplier_6 = float(settings.get('multiplier_6', self.multiplier_1))

        self.use_days_limit = settings.get('use_days_limit', settings.get('limit_period', True)) 
        self.days_back = int(settings['days_back'])
        
        self.in_channel = False
        self.channel_top = None
        self.channel_bottom = None
        self.already_opened_this_channel = False
        self.second_opened_this_channel = False
        
        self.global_trade_id = 0
        self.main_trade_id = None

    def _log_trade(self, t_id, t_type, signal, date_obj, price, qty, open_price, close_price, high_price, low_price, profit=None):
        is_shredded = getattr(self, 'trade_was_shredded', False)
        
        self.trade_history.append({
            "id": t_id,
            "type": t_type,
            "signal": signal,
            "date": date_obj.strftime("%Y-%m-%d %H:%M"),
            "price": price,
            "qty": qty,
            "profit": profit,
            "is_yellow": is_shredded,
            "open_price": open_price,
            "close_price": close_price,
            "high_price": high_price,
            "low_price": low_price
        })

    def backtest(self):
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
    
        if self.settings["timeframe"] == "5m":
            time_limit = self.channel_duration // 5
        elif self.settings["timeframe"] == "10m":
            time_limit = self.channel_duration // 10
        elif self.settings["timeframe"] == "15m":
            time_limit = self.channel_duration // 15
        elif self.settings["timeframe"] == "30m":
            time_limit = self.channel_duration // 30
        elif self.settings["timeframe"] == "1H":
            time_limit = self.channel_duration // 60
        elif self.settings["timeframe"] == "4H":
            time_limit = self.channel_duration // 240
        else:
            time_limit = 1
            
        self.df["Channel_Top"] = self.df["Channel_Top"].ffill(limit=time_limit)
        self.df["Channel_Bottom"] = self.df["Channel_Bottom"].ffill(limit=time_limit) 

        if self.use_days_limit:
            self.limit_time = self.df.index.max() - pd.Timedelta(days=self.days_back)
        else:
            self.limit_time = self.df.index.min()

        self.was_in_channel_previous_bar = False
        self.entry_channel_date = None
        self.virtual_tp = None
        self.virtual_sl = None

        self.second_limit_active = False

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
            in_time_range = actual_id >= self.limit_time

            # ==================================
            # 1. ZARZĄDZANIE CZASEM KANAŁU (Zgodnie z oryginalnym backtester_8.py)
            # ==================================
            actual_minutes = actual_id.hour * 60 + actual_id.minute
            start_minutes = self.start_hour * 60 + self.start_minute
            
            start_of_channel = actual_id.replace(hour=self.start_hour, minute=self.start_minute, second=0, microsecond=0)
            if actual_minutes < start_minutes:
                start_of_channel -= pd.Timedelta(days=1)
            
            end_of_channel = start_of_channel + pd.Timedelta(minutes=self.channel_duration)
            is_in_channel_now = start_of_channel <= actual_id < end_of_channel
            
            is_new_channel_start = is_in_channel_now and not getattr(self, 'was_in_channel_previous_bar', False)
            self.was_in_channel_previous_bar = is_in_channel_now
            
            current_channel_date = start_of_channel.date()

            if is_new_channel_start:
                self.already_opened_this_channel = False
                self.second_opened_this_channel = False
                self.second_limit_active = False
                self.allowed_direction = 0

            # ==================================
            # 2. ZAMKNIĘCIE PRZY NOWYM KANALE (Dzisiaj != Wczoraj)
            # ==================================
            if self.transaction_status != 0 and is_new_channel_start:
                if getattr(self, 'entry_channel_date', None) is not None and self.entry_channel_date != current_channel_date:
                    
                    if self.transaction_status == 1:
                        self.allowed_direction = 1   
                    elif self.transaction_status == -1:
                        self.allowed_direction = -1  

                    won_amount = 0.0
                    close_reason = "Zamknięcie pozycji - nowy kanał"
                    
                    if self.transaction_status == 1:
                        won_amount = (open_price - self.actual_entry) * self.actual_qty
                        self.net_profit += won_amount
                        self.eod_wins += 1 if won_amount > 0 else 0
                        self.eod_loses += 1 if won_amount < 0 else 0
                        self._log_trade(t_id=self.main_trade_id, t_type="Zamknięcie pozycji długiej", signal=close_reason, date_obj=actual_id, price=open_price, qty=self.actual_qty, profit=won_amount, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                            
                    elif self.transaction_status == -1:
                        won_amount = (self.actual_entry - open_price) * self.actual_qty
                        self.net_profit += won_amount
                        self.eod_wins += 1 if won_amount > 0 else 0
                        self.eod_loses += 1 if won_amount < 0 else 0
                        self._log_trade(t_id=self.main_trade_id, t_type="Zamknięcie pozycji krótkiej", signal=close_reason, date_obj=actual_id, price=open_price, qty=self.actual_qty, profit=won_amount, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                    
                    self.white_candles += 1
                    self.transaction_status = 0
                    self.theoretical_status = 0
                    self.second_limit_active = False
                    self.trade_was_shredded = False
                    self.actual_sl = None; self.actual_tp = None; self.actual_entry = None
                    self.virtual_tp = None; self.virtual_sl = None
                    self.entry_channel_date = None

            elif self.theoretical_status != 0 and is_new_channel_start:
                if getattr(self, 'entry_channel_date', None) is not None and self.entry_channel_date != current_channel_date:
                    if self.theoretical_status == 1:
                        self.allowed_direction = 1
                    elif self.theoretical_status == -1:
                        self.allowed_direction = -1
                    self.theoretical_status = 0
                    self.second_limit_active = False
                    self.trade_was_shredded = False
                    self.virtual_tp = None; self.virtual_sl = None
                    self.entry_channel_date = None

            # ==================================
            # 3. KONSTRUKCJA ŚCIEŻKI CENY I PROGÓW
            # ==================================
            dist_to_high = abs(high_price - open_price)
            dist_to_low = abs(open_price - low_price)
            
            if dist_to_high <= dist_to_low:
                price_path = [open_price, high_price, low_price, close_price]
            else:
                price_path = [open_price, low_price, high_price, close_price]

            channel_height = 0
            buyEntry = sellEntry = secondBuyEntry = secondSellEntry = mainBuyTP = mainBuySL = mainSellTP = mainSellSL = 0
            current_bar_is_shredder = False

            if pd.notna(channel_bottom) and pd.notna(channel_top):
                channel_height = channel_top - channel_bottom
                if self.min_candle_height <= channel_height <= self.max_candle_height and in_time_range:
                    buyEntry = channel_top + channel_height * self.entry_height
                    sellEntry = channel_bottom - channel_height * self.entry_height
                    
                    secondBuyEntry = channel_top - channel_height * self.second_trade_percent
                    secondSellEntry = channel_bottom + channel_height * self.second_trade_percent
                    
                    mainBuyTP = channel_top + channel_height * self.tp
                    mainBuySL = channel_bottom - channel_height * self.sl
                    mainSellTP = channel_bottom - channel_height * self.tp
                    mainSellSL = channel_top + channel_height * self.sl
                    
                    if high_price >= buyEntry and low_price <= sellEntry:
                        current_bar_is_shredder = True
            else:
                # Gdy kanał wygasł (koniec ffill), TV kasuje oczekujące zlecenia Limit!
                self.second_limit_active = False

            # ==================================
            # 4. PĘTLA PO TICKACH W ŚWIECY
            # ==================================
            for tick in price_path:
                
                # --- A. WIRTUALNE WYJŚCIE (Najpierw sprawdzamy uderzenie w TP/SL na rozgrzanej pozycji 1) ---
                if self.theoretical_status != 0 and self.transaction_status == 0:
                    if self.theoretical_status == 1:
                        if tick >= self.virtual_tp:
                            is_fake_win = self.trade_was_shredded
                            if is_fake_win:
                                self.actual_losestreak += 1
                            else:
                                self.lose_dictionary[self.actual_losestreak] = self.lose_dictionary.get(self.actual_losestreak, 0) + 1
                                self.actual_losestreak = 0
                            self.theoretical_status = 0
                            self.second_limit_active = False
                            self.trade_was_shredded = False
                            self.virtual_tp = None; self.virtual_sl = None
                            self.entry_channel_date = None
                            continue
                            
                        elif tick <= self.virtual_sl:
                            self.actual_losestreak += 1
                            self.theoretical_status = 0
                            self.second_limit_active = False
                            self.trade_was_shredded = False
                            self.virtual_tp = None; self.virtual_sl = None
                            self.entry_channel_date = None
                            continue

                    elif self.theoretical_status == -1:
                        if tick <= self.virtual_tp:
                            is_fake_win = self.trade_was_shredded
                            if is_fake_win:
                                self.actual_losestreak += 1
                            else:
                                self.lose_dictionary[self.actual_losestreak] = self.lose_dictionary.get(self.actual_losestreak, 0) + 1
                                self.actual_losestreak = 0
                            self.theoretical_status = 0
                            self.second_limit_active = False
                            self.trade_was_shredded = False
                            self.virtual_tp = None; self.virtual_sl = None
                            self.entry_channel_date = None
                            continue
                            
                        elif tick >= self.virtual_sl:
                            self.actual_losestreak += 1
                            self.theoretical_status = 0
                            self.second_limit_active = False
                            self.trade_was_shredded = False
                            self.virtual_tp = None; self.virtual_sl = None
                            self.entry_channel_date = None
                            continue


                # --- B. FAZA 1: AKTYWACJA WIRTUALNEJ 1. POZYCJI ---
                if self.transaction_status == 0 and self.theoretical_status == 0:
                    if channel_height > 0 and self.min_candle_height <= channel_height <= self.max_candle_height and in_time_range:
                        if not self.already_opened_this_channel:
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
                            elif self.actual_losestreak == 6:
                                multiplier = self.multiplier_6
                            else:
                                multiplier = self.multiplier_1
                            
                            if tick >= buyEntry and getattr(self, 'allowed_direction', 0) in [0, 1]:
                                self.theoretical_status = 1
                                self.entry_channel_date = current_channel_date
                                just_opened_long = True
                                self.actual_multiplier = multiplier
                                self.virtual_tp = mainBuyTP
                                self.virtual_sl = mainBuySL
                                self.already_opened_this_channel = True
                                if current_bar_is_shredder:
                                    self.trade_was_shredded = True
                                    
                            elif tick <= sellEntry and getattr(self, 'allowed_direction', 0) in [0, -1]:
                                self.theoretical_status = -1
                                self.entry_channel_date = current_channel_date
                                just_opened_short = True
                                self.actual_multiplier = multiplier
                                self.virtual_tp = mainSellTP
                                self.virtual_sl = mainSellSL
                                self.already_opened_this_channel = True
                                if current_bar_is_shredder:
                                    self.trade_was_shredded = True


                # --- C. FAZA 2: FIZYCZNE WEJŚCIE W DRUGĄ POZYCJĘ ---
                if self.theoretical_status != 0 and self.transaction_status == 0:
                    
                    if self.theoretical_status == 1:
                        if self.second_limit_active and not self.second_opened_this_channel and not just_opened_long and channel_height > 0:
                            if tick <= secondBuyEntry:
                                self.transaction_status = 1
                                self.theoretical_status = 0
                                self.second_limit_active = False
                                self.second_opened_this_channel = True
                                
                                exec_entry = open_price if (tick == open_price and open_price < secondBuyEntry) else secondBuyEntry
                                self.actual_entry = exec_entry
                                
                                self.actual_tp = self.virtual_tp
                                self.actual_sl = secondBuyEntry - (channel_height * self.sl)
                                
                                dist_to_second_tp = self.actual_tp - exec_entry
                                self.actual_qty = (self.entry_amount * self.actual_multiplier) / dist_to_second_tp if dist_to_second_tp > 0 else 0
                                
                                self.global_trade_id += 1
                                self.main_trade_id = self.global_trade_id
                                
                                if current_bar_is_shredder:
                                    self.sussy_candles += 1
                                    self.trade_was_shredded = True
                                    
                                self._log_trade(t_id=self.main_trade_id, t_type="Otwarcie pozycji długiej", signal="Drugie Kupno", date_obj=actual_id, price=exec_entry, qty=self.actual_qty, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                                continue

                    elif self.theoretical_status == -1:
                        if self.second_limit_active and not self.second_opened_this_channel and not just_opened_short and channel_height > 0:
                            if tick >= secondSellEntry:
                                self.transaction_status = -1
                                self.theoretical_status = 0
                                self.second_limit_active = False
                                self.second_opened_this_channel = True
                                
                                exec_entry = open_price if (tick == open_price and open_price > secondSellEntry) else secondSellEntry
                                self.actual_entry = exec_entry
                                
                                self.actual_tp = self.virtual_tp
                                self.actual_sl = secondSellEntry + (channel_height * self.sl)
                                
                                dist_to_second_tp = exec_entry - self.actual_tp
                                self.actual_qty = (self.entry_amount * self.actual_multiplier) / dist_to_second_tp if dist_to_second_tp > 0 else 0
                                
                                self.global_trade_id += 1
                                self.main_trade_id = self.global_trade_id
                                
                                if current_bar_is_shredder:
                                    self.sussy_candles += 1
                                    self.trade_was_shredded = True
                                    
                                self._log_trade(t_id=self.main_trade_id, t_type="Otwarcie pozycji krótkiej", signal="Druga Sprzedaż", date_obj=actual_id, price=exec_entry, qty=self.actual_qty, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                                continue


                # --- D. ZAMYKANIE FIZYCZNEJ 2. POZYCJI PO TP/SL ---
                if self.transaction_status != 0:
                    if self.transaction_status == 1:
                        if tick >= self.actual_tp:
                            exec_price = open_price if (tick == open_price and open_price > self.actual_tp) else self.actual_tp
                            won_amount = (exec_price - self.actual_entry) * self.actual_qty
                            is_fake_win = self.trade_was_shredded and won_amount > 0
                            
                            if is_fake_win:
                                estimated_loss_dist = self.actual_entry - self.actual_sl
                                won_amount = -1 * estimated_loss_dist * self.actual_qty
                                self.main_loses += 1
                            else:
                                self.main_wins += 1
                                
                            self.net_profit += won_amount
                            self._log_trade(t_id=self.main_trade_id, t_type="Zamknięcie pozycji długiej", signal="Zamknij Kupno", date_obj=actual_id, price=exec_price, qty=self.actual_qty, profit=won_amount, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                            
                            if is_fake_win:
                                self.actual_losestreak += 1
                            else:
                                self.lose_dictionary[self.actual_losestreak] = self.lose_dictionary.get(self.actual_losestreak, 0) + 1
                                self.actual_losestreak = 0
                                
                            self.trade_was_shredded = False
                            self.actual_sl = None; self.actual_tp = None; self.actual_entry = None
                            self.virtual_tp = None; self.virtual_sl = None
                            self.transaction_status = 0
                            self.entry_channel_date = None
                            break 

                        elif tick <= self.actual_sl:
                            exec_price = open_price if (tick == open_price and open_price < self.actual_sl) else self.actual_sl
                            won_amount = (exec_price - self.actual_entry) * self.actual_qty
                            self.net_profit += won_amount
                            self.main_loses += 1
                            self._log_trade(t_id=self.main_trade_id, t_type="Zamknięcie pozycji długiej", signal="Zamknij Kupno", date_obj=actual_id, price=exec_price, qty=self.actual_qty, profit=won_amount, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                            
                            self.actual_losestreak += 1
                            self.trade_was_shredded = False
                            self.actual_sl = None; self.actual_tp = None; self.actual_entry = None
                            self.virtual_tp = None; self.virtual_sl = None
                            self.transaction_status = 0
                            self.entry_channel_date = None
                            break 

                    elif self.transaction_status == -1:
                        if tick <= self.actual_tp:
                            exec_price = open_price if (tick == open_price and open_price < self.actual_tp) else self.actual_tp
                            won_amount = (self.actual_entry - exec_price) * self.actual_qty
                            is_fake_win = self.trade_was_shredded and won_amount > 0
                            
                            if is_fake_win:
                                estimated_loss_dist = self.actual_sl - self.actual_entry
                                won_amount = -1 * estimated_loss_dist * self.actual_qty
                                self.main_loses += 1
                            else:
                                self.main_wins += 1
                                
                            self.net_profit += won_amount
                            self._log_trade(t_id=self.main_trade_id, t_type="Zamknięcie pozycji krótkiej", signal="Zamknij Sprzedaż", date_obj=actual_id, price=exec_price, qty=self.actual_qty, profit=won_amount, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                            
                            if is_fake_win:
                                self.actual_losestreak += 1
                            else:
                                self.lose_dictionary[self.actual_losestreak] = self.lose_dictionary.get(self.actual_losestreak, 0) + 1
                                self.actual_losestreak = 0
                                
                            self.trade_was_shredded = False
                            self.actual_sl = None; self.actual_tp = None; self.actual_entry = None
                            self.virtual_tp = None; self.virtual_sl = None
                            self.transaction_status = 0
                            self.entry_channel_date = None
                            break

                        elif tick >= self.actual_sl:
                            exec_price = open_price if (tick == open_price and open_price > self.actual_sl) else self.actual_sl
                            won_amount = (self.actual_entry - exec_price) * self.actual_qty
                            self.net_profit += won_amount
                            self.main_loses += 1
                            self._log_trade(t_id=self.main_trade_id, t_type="Zamknięcie pozycji krótkiej", signal="Zamknij Sprzedaż", date_obj=actual_id, price=exec_price, qty=self.actual_qty, profit=won_amount, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                            
                            self.actual_losestreak += 1
                            self.trade_was_shredded = False
                            self.actual_sl = None; self.actual_tp = None; self.actual_entry = None
                            self.virtual_tp = None; self.virtual_sl = None
                            self.transaction_status = 0
                            self.entry_channel_date = None
                            break

            # ==================================
            # 5. WYSTAWIENIE ZLECENIA LIMIT NA ZAMKNIĘCIU ŚWIECY (Zgodnie z PineScript!)
            # ==================================
            # Gdy wirtualna 1. pozycja jest otwarta, na zamknięciu świecy sprawdzamy warunek z TV:
            # close > secondBuyEntry (dla Longa) lub close < secondSellEntry (dla Shorta).
            # Jeśli jest spełniony, na kolejną świecę wystawiamy zlecenie Limit (i blokujemy kolejne wystawienia flagą second_opened_this_channel w TV).
            if self.theoretical_status == 1 and self.transaction_status == 0 and not self.second_opened_this_channel:
                if channel_height > 0 and close_price > secondBuyEntry:
                    self.second_limit_active = True
            elif self.theoretical_status == -1 and self.transaction_status == 0 and not self.second_opened_this_channel:
                if channel_height > 0 and close_price < secondSellEntry:
                    self.second_limit_active = True

            # ==================================
            # 6. ZAMKNIĘCIE SESJI (EOD) NA KONIEC ŚWIECY
            # ==================================
            is_friday = actual_id.weekday() == 4
            time_to_close_eod = False
            
            if is_friday and self.close_friday:
                if actual_id.hour == self.friday_close_hour:
                    time_to_close_eod = True
            elif self.close_eod:
                if actual_id.hour == self.close_hour:
                    time_to_close_eod = True

            if time_to_close_eod:
                if self.theoretical_status != 0:
                    self.theoretical_status = 0
                    self.second_limit_active = False
                    self.trade_was_shredded = False
                    self.virtual_tp = None; self.virtual_sl = None
                    self.entry_channel_date = None

                if self.transaction_status != 0:
                    won_amount = 0.0
                    close_reason = "Zamknięcie pozycji - koniec dnia(biała świeca)"
                    
                    if self.transaction_status == 1:
                        won_amount = (close_price - self.actual_entry) * self.actual_qty
                        self.net_profit += won_amount
                        self._log_trade(t_id=self.main_trade_id, t_type="Zamknięcie pozycji długiej", signal=close_reason, date_obj=actual_id, price=close_price, qty=self.actual_qty, profit=won_amount, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                            
                    elif self.transaction_status == -1:
                        won_amount = (self.actual_entry - close_price) * self.actual_qty
                        self.net_profit += won_amount
                        self._log_trade(t_id=self.main_trade_id, t_type="Zamknięcie pozycji krótkiej", signal=close_reason, date_obj=actual_id, price=close_price, qty=self.actual_qty, profit=won_amount, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                            
                    if won_amount > 0:
                        self.eod_wins += 1
                    elif won_amount < 0:
                        self.eod_loses += 1
                    self.white_candles += 1

                    self.transaction_status = 0
                    self.second_limit_active = False
                    self.trade_was_shredded = False
                    self.actual_sl = None; self.actual_tp = None; self.actual_entry = None
                    self.virtual_tp = None; self.virtual_sl = None
                    self.entry_channel_date = None


    def get_summary_table(self):
        win_rate = (self.main_wins / max(1, self.main_wins + self.main_loses)) * 100

        stats = {
            "Główne Wygrane": self.main_wins,
            "Główne Straty": self.main_loses,
            "Wygrane (EOD)": self.eod_wins,
            "Straty (EOD)": self.eod_loses,
            "Procent Wygranych": f"{win_rate:.2f}%",
            "Zysk Netto": f"{self.net_profit:.2f}", 
            "Podejrzane świeczki": self.sussy_candles,
            "Białe świece (Suma EOD)": self.white_candles,
            "Aktualna Seria Strat": self.actual_losestreak
        }

        if self.lose_dictionary:
            max_streak = max(self.lose_dictionary.keys())
            for i in range(1, max_streak + 1):
                count = self.lose_dictionary.get(i, 0)
                stats[f"Serie po {i} straty"] = count
        else:
            stats["Serie po 1 straty"] = 0

        return stats