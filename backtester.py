import pandas as pd
class Backtester:
    def __init__(self, df_candles, settings:dict):
        self.trade_history = []
        self.df = df_candles.copy() #zbior naszych swieczek         
        self.settings = settings.copy()
        self.transaction_status = 0
        self.actual_sl = None
        self.actual_tp = None
        self.actual_entry = None
        self.main_loses = 0
        self.double_loses = 0
        self.main_wins = 0
        self.double_wins = 0
        self.actual_losestreak = 0
        self.actual_qty = 0.0
        self.net_profit = 0.0
        self.lose_dictionary = dict()
        self.actual_qty_2 = 0.0
        self.actual_entry_2 = None
        self.second_opened_this_channel = False
        self.actual_multiplier = 1.0
        self.eod_wins = 0
        self.eod_loses = 0
        self.white_candles = 0
        self.sussy_candles = 0
        self.trade_was_shredded = False
        

        self.start_hour = int(settings['start_hour']) #godzina poczatku kanalu
        self.start_minute = int(settings['start_minute']) #minuta poczatku kanalu
        self.channel_duration = int(settings['channel_duration']) #czas trwania kanalu
        self.use_body = bool(settings['use_body']) #czy uzywac ciała świecy
        self.candle_count = int(settings['candle_count'].split()[0]) #liczba świec do analizy
        self.min_candle_height = float(settings['min_candle_height']) #minimalna wysokość świecy
        self.max_candle_height = float(settings['max_candle_height']) #maksymalna wysokość świecy

        self.entry_amount = float(settings['entry_amount']) #kwota wejścia
        self.spread = float(settings['spread']) #spread

        self.entry_height = float(settings['first_trade_percent']) / 100.0 #wysokość wejścia
        self.tp = float(settings['take_profit'])/100 #take profit
        self.sl = float(settings['stop_loss'])/100 #stop loss

        self.second_trade_procent = float(settings['second_trade_percent']) / 100.0 #procent drugiego wejścia
        self.second_trade_stake = float(settings['second_trade_stake']) #kwota drugiego wejścia

        self.allow_jump = bool(settings['allow_jump']) #czy pozwalać na skok
        self.close_eod = bool(settings['close_eod']) #czy zamykać pozycje na koniec dnia
        self.close_hour = int(settings['close_hour']) #godzina zamknięcia pozycji
        self.close_friday = bool(settings['close_friday']) #czy zamykać pozycje w piątek
        self.friday_close_hour = int(settings['friday_close_hour']) #godzina zamknięcia pozycji w piątek

        self.multiplier_1 = float(settings['multiplier_1']) #mnożnik 1
        self.multiplier_2 = float(settings['multiplier_2']) #mnożnik 2
        self.multiplier_3 = float(settings['multiplier_3']) #mnożnik 3
        self.multiplier_4 = float(settings['multiplier_4']) #mnożnik 4
        self.multiplier_5 = float(settings['multiplier_5']) #mnożnik 5
        
        self.in_channel = False
        self.channel_top = None
        self.channel_bottom = None
        self.already_opened_this_channel = False

    def backtest(self):
    
        #tworzenie kanalu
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
    
        #wyznaczanie calego kanalu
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

            if self.transaction_status == 0:
                if pd.notna(channel_bottom) and pd.notna(channel_top):
                    channel_height = channel_top - channel_bottom
                    
                    if self.min_candle_height <= channel_height <= self.max_candle_height:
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
                        # === DETEKCJA ŻÓŁTEJ ŚWIECY (SHREDDER BAR) ===
                        if not self.already_opened_this_channel:
                            if high_price >= buyEntry and low_price <= sellEntry:
                                self.sussy_candles += 1
                                self.trade_was_shredded = True
                                print(f"🟨 [{actual_id}] Wykryto żółtą świecę (Shredder Bar)!")

                        #otwieranie longa
                        if high_price >= buyEntry and not self.already_opened_this_channel:
                            print(f"🔥 [{actual_id}] Otwieram LONGA po {buyEntry}")
                            self.transaction_status = 1
                            just_opened_long = True
                            self.actual_multiplier = multiplier
                            self.actual_tp = mainBuyTP
                            self.actual_sl = mainBuySL
                            self.actual_entry = buyEntry
                            self.already_opened_this_channel = True
                            distance_tp = channel_height * self.tp
                            self.actual_qty = (self.entry_amount * multiplier) / distance_tp if distance_tp != 0 else 0
                        
                        #otwierania shorta
                        elif low_price <= sellEntry and not self.already_opened_this_channel:
                            print(f"🩸 [{actual_id}] Otwieram SHORTA po {sellEntry}")
                            self.transaction_status = -1
                            just_opened_short = True
                            self.actual_multiplier = multiplier
                            self.actual_tp = mainSellTP
                            self.actual_sl = mainSellSL
                            self.actual_entry = sellEntry
                            self.already_opened_this_channel = True
                            distance_tp = channel_height * self.tp
                            self.actual_qty = (self.entry_amount * multiplier) / distance_tp if distance_tp != 0 else 0
            #eod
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
                    trade_type = ""
                    
                    if self.transaction_status in [1, 2]:
                        won_amount = (close_price - self.actual_entry) * self.actual_qty
                        trade_type = "Long"
                    elif self.transaction_status in [-1, -2]:
                        won_amount = (self.actual_entry - close_price) * self.actual_qty
                        trade_type = "Short"
                        
                    self.net_profit += won_amount
                    if won_amount > 0:
                        self.eod_wins += 1
                    elif won_amount < 0:
                        self.eod_loses += 1
                    self.white_candles += 1
                    close_reason = "Piątek" if is_friday and self.close_friday else "EOD"
                    
                    self.trade_history.append({
                        "date": actual_id.strftime("%Y-%m-%d %H:%M"),
                        "type": trade_type,
                        "entry": self.actual_entry,
                        "exit": close_price,
                        "profit": won_amount,
                        "status": close_reason
                    })
                    print(f"⚪ [{actual_id}] Wymuszone zamknięcie główna {close_reason} ({trade_type}) po {close_price}! Wynik: {won_amount:.2f}")

                    # Dodatkowe zamknięcie Drugiej Pozycji, jeśli jest otwarta
                    if self.transaction_status in [2, -2]:
                        if self.transaction_status == 2:
                            won_amount_2 = (close_price - self.actual_entry_2) * self.actual_qty_2
                        else:
                            won_amount_2 = (self.actual_entry_2 - close_price) * self.actual_qty_2
                            
                        self.net_profit += won_amount_2
                        self.trade_history.append({
                            "date": actual_id.strftime("%Y-%m-%d %H:%M"),
                            "type": trade_type + " (2nd)",
                            "entry": self.actual_entry_2,
                            "exit": close_price,
                            "profit": won_amount_2,
                            "status": close_reason
                        })
                        print(f"⚪ [{actual_id}] Wymuszone zamknięcie 2nd {close_reason} ({trade_type}) po {close_price}! Wynik: {won_amount_2:.2f}")
                    
                    self.transaction_status = 0
                    self.actual_sl = None
                    self.actual_tp = None
                    self.actual_entry = None
                    self.actual_entry_2 = None
                    continue


            # === LOGIKA LONG  ===
            if self.transaction_status in [1, 2]:
                
                # 1. OTWIERANIE DRUGIEJ POZYCJI
                if self.transaction_status == 1 and not self.second_opened_this_channel and self.second_trade_stake > 0 and not just_opened_long:
                    secondBuyEntry = channel_top - channel_height * self.second_trade_procent
                    if low_price <= secondBuyEntry:
                        print(f"🔥 [{actual_id}] Uśredniam LONGA (Druga Pozycja) po {secondBuyEntry}")
                        self.actual_entry_2 = secondBuyEntry
                        
                        dist_to_second_tp = self.actual_tp - secondBuyEntry
                        stake_multiplier = self.second_trade_stake / 100.0 
                        
                        self.actual_qty_2 = (self.entry_amount * self.actual_multiplier * stake_multiplier) / dist_to_second_tp if dist_to_second_tp != 0 else 0
                        
                        self.second_opened_this_channel = True
                        self.transaction_status = 2
                
                # 2. ZAMYKANIE NA TAKE PROFIT (LONG)
                if high_price >= self.actual_tp:
                    won_amount_1 = (self.actual_tp - self.actual_entry) * self.actual_qty
                    
                    # Logika weryfikacji Fałszywej Wygranej (Fake Win)
                    is_fake_win = self.trade_was_shredded and won_amount_1 > 0
                    
                    if is_fake_win:
                        estimated_loss_dist = channel_height * (1.0 + self.entry_height + self.sl)
                        won_amount_1 = -1 * estimated_loss_dist * self.actual_qty
                        self.main_loses += 1
                        status_1 = "TP (Shredded)"
                    else:
                        self.main_wins += 1
                        status_1 = "TP"
                        
                    self.net_profit += won_amount_1
                    self.trade_history.append({
                        "date": actual_id.strftime("%Y-%m-%d %H:%M"),
                        "type": "Long",
                        "entry": self.actual_entry,
                        "exit": self.actual_tp,
                        "profit": won_amount_1,
                        "status": status_1
                    })
                    
                    # Druga pozycja (jeśli otwarta)
                    if self.transaction_status == 2:
                        won_amount_2 = (self.actual_tp - self.actual_entry_2) * self.actual_qty_2
                        if is_fake_win:
                            won_amount_2 = -abs(won_amount_2) # Zmuszamy drugą pozycję też do straty
                            self.double_loses += 1
                            status_2 = "TP (Shredded)"
                        else:
                            self.double_wins += 1
                            status_2 = "TP"
                            
                        self.net_profit += won_amount_2
                        self.trade_history.append({
                            "date": actual_id.strftime("%Y-%m-%d %H:%M"),
                            "type": "Long druga poz",
                            "entry": self.actual_entry_2,
                            "exit": self.actual_tp,
                            "profit": won_amount_2,
                            "status": status_2
                        })
                        
                    print(f"{'🟨 [SHREDDED STRATA]' if is_fake_win else '✅ [ZYSK]'} [{actual_id}] Zamknięto LONGA! Saldo: {self.net_profit:.2f}")
                    
                    # Obsługa serii strat
                    if is_fake_win:
                        self.actual_losestreak += 1
                    else:
                        if self.actual_losestreak in self.lose_dictionary:
                            self.lose_dictionary[self.actual_losestreak] += 1
                        else:
                            self.lose_dictionary[self.actual_losestreak] = 1
                        self.actual_losestreak = 0
                        
                    # Czyszczenie
                    self.trade_was_shredded = False
                    self.actual_sl = None
                    self.actual_tp = None
                    self.actual_entry = None
                    self.actual_entry_2 = None
                    self.transaction_status = 0

                # 3. ZAMYKANIE NA STOP LOSS
                elif low_price <= self.actual_sl:
                    won_amount_1 = (self.actual_sl - self.actual_entry) * self.actual_qty
                    self.net_profit += won_amount_1
                    self.main_loses += 1
                    self.trade_history.append({
                        "date": actual_id.strftime("%Y-%m-%d %H:%M"),
                        "type": "Long",
                        "entry": self.actual_entry,
                        "exit": self.actual_sl,
                        "profit": won_amount_1,
                        "status": "SL"
                    })
                    
                    if self.transaction_status == 2:
                        won_amount_2 = (self.actual_sl - self.actual_entry_2) * self.actual_qty_2
                        self.net_profit += won_amount_2
                        self.double_loses += 1
                        self.trade_history.append({
                            "date": actual_id.strftime("%Y-%m-%d %H:%M"),
                            "type": "Long druga poz",
                            "entry": self.actual_entry_2,
                            "exit": self.actual_sl,
                            "profit": won_amount_2,
                            "status": "SL"
                        })
                        
                    print(f"❌ [{actual_id}] Zamknięto LONGA (SL)! Saldo: {self.net_profit:.2f}")
                    
                    self.actual_losestreak += 1
                    self.actual_sl = None
                    self.actual_tp = None
                    self.actual_entry = None
                    self.actual_entry_2 = None
                    self.transaction_status = 0


            # === LOGIKA SHORT ===
            if self.transaction_status in [-1, -2]:
                
                # 1. OTWIERANIE DRUGIEJ POZYCJI
                if self.transaction_status == -1 and not self.second_opened_this_channel and self.second_trade_stake > 0 and not just_opened_short:
                    secondSellEntry = channel_bottom + channel_height * self.second_trade_procent
                    if high_price >= secondSellEntry:
                        print(f"🩸 [{actual_id}] Uśredniam SHORTA (Druga Pozycja) po {secondSellEntry}")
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
                        status_1 = "TP (Shredded)"
                    else:
                        self.main_wins += 1
                        status_1 = "TP"
                        
                    self.net_profit += won_amount_1
                    self.trade_history.append({
                        "date": actual_id.strftime("%Y-%m-%d %H:%M"),
                        "type": "Short",
                        "entry": self.actual_entry,
                        "exit": self.actual_tp,
                        "profit": won_amount_1,
                        "status": status_1
                    })
                    
                    if self.transaction_status == -2:
                        won_amount_2 = (self.actual_entry_2 - self.actual_tp) * self.actual_qty_2
                        if is_fake_win:
                            won_amount_2 = -abs(won_amount_2)
                            self.double_loses += 1
                            status_2 = "TP (Shredded)"
                        else:
                            self.double_wins += 1
                            status_2 = "TP"
                            
                        self.net_profit += won_amount_2
                        self.trade_history.append({
                            "date": actual_id.strftime("%Y-%m-%d %H:%M"),
                            "type": "Short druga poz",
                            "entry": self.actual_entry_2,
                            "exit": self.actual_tp,
                            "profit": won_amount_2,
                            "status": status_2
                        })
                        
                    print(f"{'🟨 [SHREDDED STRATA]' if is_fake_win else '✅ [ZYSK]'} [{actual_id}] Zamknięto SHORTA! Saldo: {self.net_profit:.2f}")
                    
                    if is_fake_win:
                        self.actual_losestreak += 1
                    else:
                        if self.actual_losestreak in self.lose_dictionary:
                            self.lose_dictionary[self.actual_losestreak] += 1
                        else:
                            self.lose_dictionary[self.actual_losestreak] = 1
                        self.actual_losestreak = 0
                        
                    self.trade_was_shredded = False
                    self.actual_sl = None
                    self.actual_tp = None
                    self.actual_entry = None
                    self.actual_entry_2 = None
                    self.transaction_status = 0
                    
                # 3. ZAMYKANIE NA STOP LOSS
                elif high_price >= self.actual_sl:
                    won_amount_1 = (self.actual_entry - self.actual_sl) * self.actual_qty
                    self.net_profit += won_amount_1
                    self.main_loses += 1
                    self.trade_history.append({
                        "date": actual_id.strftime("%Y-%m-%d %H:%M"),
                        "type": "Short",
                        "entry": self.actual_entry,
                        "exit": self.actual_sl,
                        "profit": won_amount_1,
                        "status": "SL"
                    })
                    
                    if self.transaction_status == -2:
                        won_amount_2 = (self.actual_entry_2 - self.actual_sl) * self.actual_qty_2
                        self.net_profit += won_amount_2
                        self.double_loses += 1
                        self.trade_history.append({
                            "date": actual_id.strftime("%Y-%m-%d %H:%M"),
                            "type": "Short druga poz",
                            "entry": self.actual_entry_2,
                            "exit": self.actual_sl,
                            "profit": won_amount_2,
                            "status": "SL"
                        })
                        
                    print(f"❌ [{actual_id}] Zamknięto SHORTA (SL)! Saldo: {self.net_profit:.2f}")
                    
                    self.actual_losestreak += 1
                    self.actual_sl = None
                    self.actual_tp = None
                    self.actual_entry = None
                    self.actual_entry_2 = None
                    self.transaction_status = 0

    def get_summary_table(self):
        """Zwraca słownik ze statystykami odwzorowującymi tabelę z TradingView"""
        
        # Obliczenia procentu wygranych
        total_wins = self.main_wins + self.double_wins
        total_trades = total_wins + self.main_loses + self.double_loses
        win_rate = (total_wins / max(1, total_trades)) * 100

        # Podstawowa struktura jak w TV
        stats = {
            "Główne Wygrane": self.main_wins,
            "Główne Straty": self.main_loses,
            "Drugie Wygrane": self.double_wins,
            "Drugie Straty": self.double_loses,
            "Wygrane (EOD)": self.eod_wins,
            "Straty (EOD)": self.eod_loses,
            "Procent Wygranych": f"{win_rate:.2f}%",
            "Zysk Netto": f"{self.net_profit:.2f}", 
            "Białe świece (Suma EOD)": self.white_candles,
            "Aktualna Seria Strat": self.actual_losestreak
        }

        # === DYNAMICZNE WSTRZYKIWANIE SERII STRAT ===
        # Iterujemy od 1 do największej zanotowanej serii strat
        if self.lose_dictionary:
            max_streak = max(self.lose_dictionary.keys())
            for i in range(1, max_streak + 1):
                # Jeśli w słowniku nie było serii np. 2 strat, wpisze 0
                count = self.lose_dictionary.get(i, 0)
                stats[f"Serie po {i} straty"] = count
        else:
            stats["Serie po 1 straty"] = 0 # Fallback, jeśli nie było żadnych strat

        return stats