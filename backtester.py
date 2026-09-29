import pandas as pd

class Backtester:
    def __init__(self, df_candles, settings:dict):
        self.trade_history = []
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
        
        self.global_trade_id = 0
        self.main_trade_id = None
        self.second_trade_id = None

        self.entry_bar_index = None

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
            "open_price":open_price,
            "close_price":close_price,
            "high_price":high_price,
            "low_price":low_price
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
            time_limit = self.channel_duration//5
        elif self.settings["timeframe"] == "10m":
            time_limit = self.channel_duration//10
        elif self.settings["timeframe"] == "15m":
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

        if self.use_days_limit:
            self.limit_time = self.df.index.max() - pd.Timedelta(days=self.days_back)
        else:
            self.limit_time = self.df.index.min()

        # Dodatkowa zmienna do śledzenia wejść w kanał po weekendach (zgodnie z TV)
        self.was_in_channel_previous_bar = False
        self.entry_channel_date = None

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
            # 1. ZARZĄDZANIE DNIEM KANAŁU (Idealna kopia warunków TV z poprawką weekendową)
            # ==================================
            actual_minutes = actual_id.hour * 60 + actual_id.minute
            start_minutes = self.start_hour * 60 + self.start_minute
            
            # Tworzymy unikalną datę dla tego kanału (niezależną od północy)
            # Tworzymy unikalną datę dla tego kanału (niezależną od północy)
            start_of_channel = actual_id.replace(hour=self.start_hour, minute=self.start_minute, second=0, microsecond=0)
            if actual_minutes < start_minutes:
                start_of_channel -= pd.Timedelta(days=1)
            
            end_of_channel = start_of_channel + pd.Timedelta(minutes=self.channel_duration)
            is_in_channel_now = start_of_channel <= actual_id < end_of_channel
            
            # Definicja isNewChannelStart = isInChannelTime(time) and not isInChannelTime(time[1])
            is_new_channel_start = is_in_channel_now and not getattr(self, 'was_in_channel_previous_bar', False)
            self.was_in_channel_previous_bar = is_in_channel_now
            
            current_channel_date = start_of_channel.date()

            if is_new_channel_start:
                self.already_opened_this_channel = False
                self.second_opened_this_channel = False
                # Domyślnie pozwalamy na wejścia w oba kierunki w nowym dniu
                self.allowed_direction = 0

            # ==================================
            # 2. ZAMKNIĘCIE: NOWY KANAŁ (Twój pseudokod: Dzisiaj != Wczoraj)
            # ==================================
            if self.transaction_status != 0 and is_new_channel_start:
                # Jeśli zlecenie pochodzi z innego "dnia kanału" (wczoraj != dzisiaj)
                if getattr(self, 'entry_channel_date', None) is not None and self.entry_channel_date != current_channel_date:
                    
                    # WŁAŚCIWA BLOKADA: TV kasuje przeciwny kierunek, jeśli rano masz otwartą pozycję!
                    if self.transaction_status in [1, 2]:
                        self.allowed_direction = 1   # Mieliśmy Longa, skasowano Shorty - wolno zagrać tylko Longa
                    elif self.transaction_status in [-1, -2]:
                        self.allowed_direction = -1  # Mieliśmy Shorta, skasowano Longi - wolno zagrać tylko Shorta

                    won_amount = 0.0
                    close_reason = "Zamknięcie pozycji - nowy kanał"
                    
                    if self.transaction_status in [1, 2]:
                        won_amount = (open_price - self.actual_entry) * self.actual_qty
                        self.net_profit += won_amount
                        self.eod_wins += 1 if won_amount > 0 else 0
                        self.eod_loses += 1 if won_amount < 0 else 0
                        self._log_trade(t_id=self.main_trade_id, t_type="Zamknięcie pozycji długiej", signal=close_reason, date_obj=actual_id, price=open_price, qty=self.actual_qty, profit=won_amount, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                        
                        if self.transaction_status == 2:
                            won_amount_2 = (open_price - self.actual_entry_2) * self.actual_qty_2
                            self.net_profit += won_amount_2
                            self._log_trade(t_id=self.second_trade_id, t_type="Zamknięcie pozycji długiej", signal=close_reason, date_obj=actual_id, price=open_price, qty=self.actual_qty_2, profit=won_amount_2, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                            
                    elif self.transaction_status in [-1, -2]:
                        won_amount = (self.actual_entry - open_price) * self.actual_qty
                        self.net_profit += won_amount
                        self.eod_wins += 1 if won_amount > 0 else 0
                        self.eod_loses += 1 if won_amount < 0 else 0
                        self._log_trade(t_id=self.main_trade_id, t_type="Zamknięcie pozycji krótkiej", signal=close_reason, date_obj=actual_id, price=open_price, qty=self.actual_qty, profit=won_amount, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                        
                        if self.transaction_status == -2:
                            won_amount_2 = (self.actual_entry_2 - open_price) * self.actual_qty_2
                            self.net_profit += won_amount_2
                            self._log_trade(t_id=self.second_trade_id, t_type="Zamknięcie pozycji krótkiej", signal=close_reason, date_obj=actual_id, price=open_price, qty=self.actual_qty_2, profit=won_amount_2, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                    
                    self.white_candles += 1
                    self.transaction_status = 0
                    self.trade_was_shredded = False
                    self.actual_sl = None; self.actual_tp = None; self.actual_entry = None; self.actual_entry_2 = None
                    self.entry_channel_date = None

            # 3. Konstrukcja ścieżki ceny
            dist_to_high = abs(high_price - open_price)
            dist_to_low = abs(open_price - low_price)
            
            if dist_to_high <= dist_to_low:
                price_path = [open_price, high_price, low_price, close_price]
            else:
                price_path = [open_price, low_price, high_price, close_price]

            # 4. Obliczenia progów (raz na świecę)
            channel_height = 0
            buyEntry = sellEntry = mainBuyTP = mainBuySL = mainSellTP = mainSellSL = 0
            current_bar_is_shredder = False

            if pd.notna(channel_bottom) and pd.notna(channel_top):
                channel_height = channel_top - channel_bottom
                if self.min_candle_height <= channel_height <= self.max_candle_height and in_time_range:
                    buyEntry = channel_top + channel_height * self.entry_height
                    sellEntry = channel_bottom - channel_height * self.entry_height
                    
                    mainBuyTP = channel_top + channel_height * self.tp
                    mainBuySL = channel_bottom - channel_height * self.sl
                    mainSellTP = channel_bottom - channel_height * self.tp
                    mainSellSL = channel_top + channel_height * self.sl
                    
                    if high_price >= buyEntry and low_price <= sellEntry:
                        current_bar_is_shredder = True

            # 5. POJEDYNCZA PĘTLA PO TICKACH W ŚWIECY
            for tick in price_path:
                
                # === WEJŚCIA GŁÓWNE ===
                if self.transaction_status == 0:
                    if channel_height > 0 and self.min_candle_height <= channel_height <= self.max_candle_height and in_time_range:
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
                        
                        if not self.already_opened_this_channel:
                            
                            # --- WEJŚCIE LONG ---
                            if tick >= buyEntry and getattr(self, 'allowed_direction', 0) in [0, 1]:
                                self.transaction_status = 1
                                self.entry_channel_date = current_channel_date
                                just_opened_long = True
                                self.actual_multiplier = multiplier
                                
                                # LOGIKA LUKI (GAP) NA WEJŚCIU
                                exec_entry = open_price if (tick == open_price and open_price > buyEntry) else buyEntry
                                
                                self.actual_entry = exec_entry
                                # TP i SL wyliczane od teoretycznego poziomu kanału (standard TV)
                                self.actual_tp = mainBuyTP
                                self.actual_sl = mainBuySL
                                
                                self.already_opened_this_channel = True
                                distance_tp = channel_height * self.tp
                                self.actual_qty = (self.entry_amount * multiplier) / distance_tp if distance_tp != 0 else 0
                                
                                self.global_trade_id += 1
                                self.main_trade_id = self.global_trade_id
                                
                                if current_bar_is_shredder:
                                    self.sussy_candles += 1
                                    self.trade_was_shredded = True
                                    
                                self._log_trade(t_id=self.main_trade_id,t_type="Otwarcie pozycji długiej",signal="Główne Kupno", date_obj=actual_id, price=exec_entry, qty=self.actual_qty,open_price=open_price,close_price=close_price,high_price=high_price,low_price=low_price)
                                
                                # UWAGA: USUNIĘTO `continue`! Bot po otwarciu może od razu sprawdzić zamknięcie.
                                
                            # --- WEJŚCIE SHORT ---
                            elif tick <= sellEntry and getattr(self, 'allowed_direction', 0) in [0, -1]:
                                self.transaction_status = -1
                                self.entry_channel_date = current_channel_date
                                just_opened_short = True
                                self.actual_multiplier = multiplier
                                
                                # LOGIKA LUKI (GAP) NA WEJŚCIU
                                exec_entry = open_price if (tick == open_price and open_price < sellEntry) else sellEntry
                                
                                self.actual_entry = exec_entry
                                self.actual_tp = mainSellTP
                                self.actual_sl = mainSellSL
                                
                                self.already_opened_this_channel = True
                                distance_tp = channel_height * self.tp
                                self.actual_qty = (self.entry_amount * multiplier) / distance_tp if distance_tp != 0 else 0
                                
                                self.global_trade_id += 1
                                self.main_trade_id = self.global_trade_id
                                
                                if current_bar_is_shredder:
                                    self.sussy_candles += 1
                                    self.trade_was_shredded = True
                                    
                                self._log_trade(t_id=self.main_trade_id, t_type="Otwarcie pozycji krótkiej", signal="Główne Sprzedaż",date_obj=actual_id, price=exec_entry,qty=self.actual_qty,open_price=open_price,close_price=close_price,high_price=high_price,low_price=low_price)
                                
                # === WYJŚCIA I DRUGIE WEJŚCIA ===
                if self.transaction_status != 0:
                    
                    # LOGIKA LONG
                    if self.transaction_status in [1, 2]:
                        if self.transaction_status == 1 and not self.second_opened_this_channel and self.second_trade_stake > 0 and not just_opened_long:
                            secondBuyEntry = channel_top - channel_height * self.second_trade_procent
                            if tick <= secondBuyEntry:
                                self.actual_entry_2 = secondBuyEntry
                                dist_to_second_tp = self.actual_tp - secondBuyEntry
                                stake_multiplier = self.second_trade_stake / 100.0 
                                self.actual_qty_2 = (self.entry_amount * self.actual_multiplier * stake_multiplier) / dist_to_second_tp if dist_to_second_tp != 0 else 0
                                self.second_opened_this_channel = True
                                self.transaction_status = 2
                                
                                self.global_trade_id += 1
                                self.second_trade_id = self.global_trade_id
                                self._log_trade(t_id=self.second_trade_id, t_type="Otwarcie pozycji długiej", signal="Drugie Kupno", date_obj=actual_id, price=secondBuyEntry, qty=self.actual_qty_2,open_price=open_price,close_price=close_price,high_price=high_price,low_price=low_price)

                        # TAKE PROFIT LONG
                        if tick >= self.actual_tp:
                            # --- LOGIKA LUKI (GAP) ---
                            exec_price = open_price if (tick == open_price and open_price > self.actual_tp) else self.actual_tp
                            
                            won_amount_1 = (exec_price - self.actual_entry) * self.actual_qty
                            is_fake_win = self.trade_was_shredded and won_amount_1 > 0
                            
                            if is_fake_win:
                                estimated_loss_dist = channel_height * (1.0 + self.entry_height + self.sl)
                                won_amount_1 = -1 * estimated_loss_dist * self.actual_qty
                                self.main_loses += 1
                            else:
                                self.main_wins += 1
                                
                            self.net_profit += won_amount_1
                            self._log_trade(t_id=self.main_trade_id, t_type="Zamknięcie pozycji długiej", signal="Zamknij Kupno", date_obj=actual_id, price=exec_price, qty=self.actual_qty, profit=won_amount_1,open_price=open_price,close_price=close_price,high_price=high_price,low_price=low_price)
                            
                            if self.transaction_status == 2:
                                won_amount_2 = (exec_price - self.actual_entry_2) * self.actual_qty_2
                                if is_fake_win:
                                    won_amount_2 = -abs(won_amount_2) 
                                    self.double_loses += 1
                                else:
                                    self.double_wins += 1
                                    
                                self.net_profit += won_amount_2
                                self._log_trade(t_id=self.second_trade_id, t_type="Zamknięcie pozycji długiej", signal="Zamknij Kupno", date_obj=actual_id, price=exec_price, qty=self.actual_qty_2, profit=won_amount_2,open_price=open_price,close_price=close_price,high_price=high_price,low_price=low_price)
                                
                            if is_fake_win:
                                self.actual_losestreak += 1
                            else:
                                self.lose_dictionary[self.actual_losestreak] = self.lose_dictionary.get(self.actual_losestreak, 0) + 1
                                self.actual_losestreak = 0
                                
                            self.trade_was_shredded = False
                            self.actual_sl = None; self.actual_tp = None; self.actual_entry = None; self.actual_entry_2 = None
                            self.transaction_status = 0
                            self.entry_channel_date = None
                            break 

                        # STOP LOSS LONG
                        elif tick <= self.actual_sl:
                            # --- LOGIKA LUKI (GAP) ---
                            exec_price = open_price if (tick == open_price and open_price < self.actual_sl) else self.actual_sl
                            
                            won_amount_1 = (exec_price - self.actual_entry) * self.actual_qty
                            self.net_profit += won_amount_1
                            self.main_loses += 1
                            self._log_trade(t_id=self.main_trade_id, t_type="Zamknięcie pozycji długiej", signal="Zamknij Kupno", date_obj=actual_id, price=exec_price, qty=self.actual_qty, profit=won_amount_1,open_price=open_price,close_price=close_price,high_price=high_price,low_price=low_price)
                            
                            if self.transaction_status == 2:
                                won_amount_2 = (exec_price - self.actual_entry_2) * self.actual_qty_2
                                self.net_profit += won_amount_2
                                self.double_loses += 1
                                self._log_trade(t_id=self.second_trade_id, t_type="Zamknięcie pozycji długiej", signal="Zamknij Kupno", date_obj=actual_id, price=exec_price, qty=self.actual_qty_2, profit=won_amount_2,open_price=open_price,close_price=close_price,high_price=high_price,low_price=low_price)
                                
                            self.actual_losestreak += 1
                            self.trade_was_shredded = False
                            self.actual_sl = None; self.actual_tp = None; self.actual_entry = None; self.actual_entry_2 = None
                            self.transaction_status = 0
                            self.entry_channel_date = None
                            break 

                    # LOGIKA SHORT
                    elif self.transaction_status in [-1, -2]:
                        if self.transaction_status == -1 and not self.second_opened_this_channel and self.second_trade_stake > 0 and not just_opened_short:
                            secondSellEntry = channel_bottom + channel_height * self.second_trade_procent
                            if tick >= secondSellEntry:
                                self.actual_entry_2 = secondSellEntry
                                dist_to_second_tp = secondSellEntry - self.actual_tp
                                stake_multiplier = self.second_trade_stake / 100.0 
                                self.actual_qty_2 = (self.entry_amount * self.actual_multiplier * stake_multiplier) / dist_to_second_tp if dist_to_second_tp != 0 else 0
                                self.second_opened_this_channel = True
                                self.transaction_status = -2
                                
                                self.global_trade_id += 1
                                self.second_trade_id = self.global_trade_id
                                self._log_trade(t_id=self.second_trade_id, t_type="Otwarcie pozycji krótkiej", signal="Druga Sprzedaż", date_obj=actual_id, price=secondSellEntry, qty=self.actual_qty_2,open_price=open_price,close_price=close_price,high_price=high_price,low_price=low_price)

                        # TAKE PROFIT SHORT
                        if tick <= self.actual_tp:
                            # --- LOGIKA LUKI (GAP) ---
                            exec_price = open_price if (tick == open_price and open_price < self.actual_tp) else self.actual_tp
                            
                            won_amount_1 = (self.actual_entry - exec_price) * self.actual_qty
                            is_fake_win = self.trade_was_shredded and won_amount_1 > 0
                            
                            if is_fake_win:
                                estimated_loss_dist = channel_height * (1.0 + self.entry_height + self.sl)
                                won_amount_1 = -1 * estimated_loss_dist * self.actual_qty
                                self.main_loses += 1
                            else:
                                self.main_wins += 1
                                
                            self.net_profit += won_amount_1
                            self._log_trade(t_id=self.main_trade_id, t_type="Zamknięcie pozycji krótkiej", signal="Zamknij Sprzedaż", date_obj=actual_id, price=exec_price, qty=self.actual_qty, profit=won_amount_1,open_price=open_price,close_price=close_price,high_price=high_price,low_price=low_price)
                            
                            if self.transaction_status == -2:
                                won_amount_2 = (self.actual_entry_2 - exec_price) * self.actual_qty_2
                                if is_fake_win:
                                    won_amount_2 = -abs(won_amount_2)
                                    self.double_loses += 1
                                else:
                                    self.double_wins += 1
                                    
                                self.net_profit += won_amount_2
                                self._log_trade(t_id=self.second_trade_id, t_type="Zamknięcie pozycji krótkiej", signal="Zamknij Sprzedaż", date_obj=actual_id, price=exec_price, qty=self.actual_qty_2, profit=won_amount_2,open_price=open_price,close_price=close_price,high_price=high_price,low_price=low_price)
                                
                            if is_fake_win:
                                self.actual_losestreak += 1
                            else:
                                self.lose_dictionary[self.actual_losestreak] = self.lose_dictionary.get(self.actual_losestreak, 0) + 1
                                self.actual_losestreak = 0
                                
                            self.trade_was_shredded = False
                            self.actual_sl = None; self.actual_tp = None; self.actual_entry = None; self.actual_entry_2 = None
                            self.transaction_status = 0
                            self.entry_channel_date = None
                            break

                        # STOP LOSS SHORT
                        elif tick >= self.actual_sl:
                            # --- LOGIKA LUKI (GAP) ---
                            exec_price = open_price if (tick == open_price and open_price > self.actual_sl) else self.actual_sl
                            
                            won_amount_1 = (self.actual_entry - exec_price) * self.actual_qty
                            self.net_profit += won_amount_1
                            self.main_loses += 1
                            self._log_trade(t_id=self.main_trade_id, t_type="Zamknięcie pozycji krótkiej", signal="Zamknij Sprzedaż", date_obj=actual_id, price=exec_price, qty=self.actual_qty, profit=won_amount_1,open_price=open_price,close_price=close_price,high_price=high_price,low_price=low_price)
                            
                            if self.transaction_status == -2:
                                won_amount_2 = (self.actual_entry_2 - exec_price) * self.actual_qty_2
                                self.net_profit += won_amount_2
                                self.double_loses += 1
                                self._log_trade(t_id=self.second_trade_id, t_type="Zamknięcie pozycji krótkiej", signal="Zamknij Sprzedaż", date_obj=actual_id, price=exec_price, qty=self.actual_qty_2, profit=won_amount_2,open_price=open_price,close_price=close_price,high_price=high_price,low_price=low_price)
                                
                            self.actual_losestreak += 1
                            self.trade_was_shredded = False
                            self.actual_sl = None; self.actual_tp = None; self.actual_entry = None; self.actual_entry_2 = None
                            self.transaction_status = 0
                            self.entry_channel_date = None
                            break

            # ==================================
            # 6. ZAMKNIĘCIE SESJI (EOD) NA KONIEC ŚWIECY
            # ==================================
            if self.transaction_status != 0:
                is_friday = actual_id.weekday() == 4
                time_to_close_eod = False
                
                if is_friday and self.close_friday:
                    if actual_id.hour == self.friday_close_hour:
                        time_to_close_eod = True
                elif self.close_eod:
                    if actual_id.hour == self.close_hour:
                        time_to_close_eod = True
                        
                if time_to_close_eod:
                    won_amount = 0.0
                    close_reason = "Zamknięcie pozycji - koniec dnia(biała świeca)"
                    
                    if self.transaction_status in [1, 2]:
                        won_amount = (close_price - self.actual_entry) * self.actual_qty
                        self.net_profit += won_amount
                        self._log_trade(t_id=self.main_trade_id, t_type="Zamknięcie pozycji długiej", signal=close_reason, date_obj=actual_id, price=close_price, qty=self.actual_qty, profit=won_amount,open_price=open_price,close_price=close_price,high_price=high_price,low_price=low_price)
                        
                        if self.transaction_status == 2:
                            won_amount_2 = (close_price - self.actual_entry_2) * self.actual_qty_2
                            self.net_profit += won_amount_2
                            self._log_trade(t_id=self.second_trade_id, t_type="Zamknięcie pozycji długiej", signal=close_reason, date_obj=actual_id, price=close_price, qty=self.actual_qty_2, profit=won_amount_2,open_price=open_price,close_price=close_price,high_price=high_price,low_price=low_price)
                            
                    elif self.transaction_status in [-1, -2]:
                        won_amount = (self.actual_entry - close_price) * self.actual_qty
                        self.net_profit += won_amount
                        self._log_trade(t_id=self.main_trade_id, t_type="Zamknięcie pozycji krótkiej", signal=close_reason, date_obj=actual_id, price=close_price, qty=self.actual_qty, profit=won_amount,open_price=open_price,close_price=close_price,high_price=high_price,low_price=low_price)
                        
                        if self.transaction_status == -2:
                            won_amount_2 = (self.actual_entry_2 - close_price) * self.actual_qty_2
                            self.net_profit += won_amount_2
                            self._log_trade(t_id=self.second_trade_id, t_type="Zamknięcie pozycji krótkiej", signal=close_reason, date_obj=actual_id, price=close_price, qty=self.actual_qty_2, profit=won_amount_2,open_price=open_price,close_price=close_price,high_price=high_price,low_price=low_price)
                            
                    if won_amount > 0:
                        self.eod_wins += 1
                    elif won_amount < 0:
                        self.eod_loses += 1
                    self.white_candles += 1

                    self.transaction_status = 0
                    self.trade_was_shredded = False
                    self.actual_sl = None; self.actual_tp = None; self.actual_entry = None; self.actual_entry_2 = None
                    self.entry_channel_date = None

    def get_summary_table(self):
        total_wins = self.main_wins + self.double_wins
        total_trades = total_wins + self.main_loses + self.double_loses
        win_rate = (total_wins / max(1, total_trades)) * 100

        stats = {
            "Główne Wygrane": self.main_wins,
            "Główne Straty": self.main_loses,
            "Drugie Wygrane": self.double_wins,
            "Drugie Straty": self.double_loses,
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