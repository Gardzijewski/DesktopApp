import pandas as pd
import numpy as np

class SecondBacktester:
    def __init__(self, df_candles, settings: dict):
        self.trade_history = []
        self.df = df_candles.copy()
        self.settings = settings.copy()

        # Statusy maszyny stanów:
        # 0  -> brak pozycji
        # 1  -> wirtualny LONG (1. pozycja aktywna w tle)
        # 2  -> fizyczny LONG (2. pozycja otwarta, 1. pozycja również aktywna w tle)
        # -1 -> wirtualny SHORT (1. pozycja aktywna w tle)
        # -2 -> fizyczny SHORT (2. pozycja otwarta, 1. pozycja również aktywna w tle)
        self.transaction_status = 0
        self.actual_sl = None
        self.actual_tp = None
        self.actual_entry_1 = None

        self.actual_entry_2 = None
        self.actual_qty_2 = 0.0
        self.second_opened_this_channel = False
        self.limit_order_active = False

        self.double_loses = 0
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
        self.candle_count = int(str(settings['candle_count']).split()[0])
        self.min_candle_height = float(settings['min_candle_height'])
        self.max_candle_height = float(settings['max_candle_height'])

        self.entry_amount = float(settings['entry_amount'])
        self.spread = float(settings['spread'])

        self.entry_height = float(settings['first_trade_percent']) / 100.0
        self.tp = float(settings['take_profit']) / 100.0
        self.sl = float(settings['stop_loss']) / 100.0

        self.second_trade_procent = float(settings.get('second_trade_percent', 0.0)) / 100.0
        self.second_trade_stake = float(settings.get('second_trade_stake', 100.0))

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
        self.multiplier_6 = float(settings.get('multiplier_6', 1.0))

        self.use_days_limit = settings.get('use_days_limit', True)
        self.days_back = int(settings['days_back'])

        self.already_opened_this_channel = False
        self.eod_closed_this_channel = False
        self.global_trade_id = 0
        self.second_trade_id = None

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

    def _get_current_multiplier(self) -> float:
        if self.actual_losestreak == 0: return 1.0
        elif self.actual_losestreak == 1: return self.multiplier_1
        elif self.actual_losestreak == 2: return self.multiplier_2
        elif self.actual_losestreak == 3: return self.multiplier_3
        elif self.actual_losestreak == 4: return self.multiplier_4
        elif self.actual_losestreak == 5: return self.multiplier_5
        elif self.actual_losestreak == 6: return self.multiplier_6
        return self.multiplier_1

    def _register_win_in_streak(self):
        if self.actual_losestreak > 0:
            self.lose_dictionary[self.actual_losestreak] = self.lose_dictionary.get(self.actual_losestreak, 0) + 1
        self.actual_losestreak = 0

    def _reset_state(self):
        self.transaction_status = 0
        self.trade_was_shredded = False
        self.actual_sl = None
        self.actual_tp = None
        self.actual_entry_1 = None
        self.actual_entry_2 = None
        self.actual_qty_2 = 0.0
        self.limit_order_active = False
        self.entry_channel_date = None

    def backtest(self):
        self.df['Channel_Top'] = np.nan
        self.df['Channel_Bottom'] = np.nan

        is_filtered = (self.df.index.hour == self.start_hour) & (self.df.index.minute == self.start_minute)

        if self.use_body:
            choosing_top = self.df[["Open", "Close"]].max(axis=1)
            channel_top_s = choosing_top.rolling(window=self.candle_count).max().shift(1)
            choosing_bot = self.df[["Open", "Close"]].min(axis=1)
            channel_bottom_s = choosing_bot.rolling(window=self.candle_count).min().shift(1)
        else:
            channel_top_s = self.df["High"].rolling(window=self.candle_count).max().shift(1)
            channel_bottom_s = self.df["Low"].rolling(window=self.candle_count).min().shift(1)

        self.df.loc[is_filtered, 'Channel_Top'] = channel_top_s
        self.df.loc[is_filtered, 'Channel_Bottom'] = channel_bottom_s

        tf_map = {"5m": 5, "10m": 10, "15m": 15, "30m": 30, "1H": 60, "4H": 240}
        tf_div = tf_map.get(self.settings["timeframe"], 60)
        time_limit = max(1, self.channel_duration // tf_div)

        self.df["Channel_Top"] = self.df["Channel_Top"].ffill(limit=time_limit)
        self.df["Channel_Bottom"] = self.df["Channel_Bottom"].ffill(limit=time_limit)

        if self.use_days_limit:
            self.limit_time = self.df.index.max() - pd.Timedelta(days=self.days_back)
        else:
            self.limit_time = self.df.index.min()

        self.was_in_channel_previous_bar = False
        self.entry_channel_date = None

        for row in self.df.itertuples():
            actual_id = row.Index
            open_price = row.Open
            close_price = row.Close
            high_price = row.High
            low_price = row.Low
            channel_top = row.Channel_Top
            channel_bottom = row.Channel_Bottom
            in_time_range = actual_id >= self.limit_time

            # 1. ZARZĄDZANIE DNIEM KANAŁU I TIMESTAMPEM EOD (1:1 Z PINE SCRIPT)
            current_hour = actual_id.hour
            actual_minutes = current_hour * 60 + actual_id.minute
            start_minutes = self.start_hour * 60 + self.start_minute
            start_of_channel = actual_id.replace(hour=self.start_hour, minute=self.start_minute, second=0, microsecond=0)
            if actual_minutes < start_minutes:
                start_of_channel -= pd.Timedelta(days=1)

            end_of_channel = start_of_channel + pd.Timedelta(minutes=self.channel_duration)
            is_in_channel_raw = start_of_channel <= actual_id < end_of_channel

            is_new_channel_start = is_in_channel_raw and not getattr(self, 'was_in_channel_previous_bar', False)
            self.was_in_channel_previous_bar = is_in_channel_raw
            current_channel_date = start_of_channel.date()

            is_friday = actual_id.weekday() == 4
            active_eod_hour = self.friday_close_hour if (is_friday and self.close_friday) else self.close_hour
            is_eod_enabled = True if (is_friday and self.close_friday) else self.close_eod

            hours_to_eod = (active_eod_hour - self.start_hour) if active_eod_hour >= self.start_hour else (24 - self.start_hour + active_eod_hour)
            eod_of_channel = start_of_channel + pd.Timedelta(hours=hours_to_eod) - pd.Timedelta(minutes=self.start_minute)
            is_past_eod_today = is_eod_enabled and (actual_id >= eod_of_channel)
            is_in_channel_now = is_in_channel_raw and not is_past_eod_today

            if is_new_channel_start:
                self.already_opened_this_channel = False
                self.second_opened_this_channel = False
                self.eod_closed_this_channel = False
                self.limit_order_active = False

                if self.transaction_status != 0 and getattr(self, 'entry_channel_date', None) is not None and self.entry_channel_date != current_channel_date:
                    close_reason = "Zamknięcie pozycji - nowy kanał"
                    if self.transaction_status == 2:
                        won_amount_2 = (open_price - self.actual_entry_2) * self.actual_qty_2
                        self.net_profit += won_amount_2
                        self.eod_wins += 1 if won_amount_2 > 0 else 0
                        self.eod_loses += 1 if won_amount_2 < 0 else 0
                        self.white_candles += 1
                        self._log_trade(t_id=self.second_trade_id, t_type="Zamknięcie pozycji długiej", signal=close_reason, date_obj=actual_id, price=open_price, qty=self.actual_qty_2, profit=won_amount_2, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                    elif self.transaction_status == -2:
                        won_amount_2 = (self.actual_entry_2 - open_price) * self.actual_qty_2
                        self.net_profit += won_amount_2
                        self.eod_wins += 1 if won_amount_2 > 0 else 0
                        self.eod_loses += 1 if won_amount_2 < 0 else 0
                        self.white_candles += 1
                        self._log_trade(t_id=self.second_trade_id, t_type="Zamknięcie pozycji krótkiej", signal=close_reason, date_obj=actual_id, price=open_price, qty=self.actual_qty_2, profit=won_amount_2, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                    self._reset_state()

            # 2. ŚCIEŻKA CENY
            intrabar_path = getattr(row, 'Intrabar_Path', None)
            has_real_intrabar = isinstance(intrabar_path, list) and len(intrabar_path) > 0
            if has_real_intrabar:
                price_path = intrabar_path
            else:
                dist_to_high = abs(high_price - open_price)
                dist_to_low = abs(open_price - low_price)
                if dist_to_high <= dist_to_low:
                    price_path = [open_price, high_price, low_price, close_price]
                else:
                    price_path = [open_price, low_price, high_price, close_price]

            # 3. OBLICZENIA PROGÓW
            channel_height = 0.0
            buyEntry = sellEntry = mainBuyTP = mainBuySL = mainSellTP = mainSellSL = 0.0
            secondBuyEntry = secondSellEntry = 0.0
            current_bar_is_shredder = False

            if not self.eod_closed_this_channel and pd.notna(channel_bottom) and pd.notna(channel_top):
                channel_height = channel_top - channel_bottom
                if self.min_candle_height <= channel_height <= self.max_candle_height and in_time_range:
                    buyEntry = channel_top + channel_height * self.entry_height
                    sellEntry = channel_bottom - channel_height * self.entry_height
                    mainBuyTP = channel_top + channel_height * self.tp
                    mainBuySL = channel_bottom - channel_height * self.sl
                    mainSellTP = channel_bottom - channel_height * self.tp
                    mainSellSL = channel_top + channel_height * self.sl

                    secondBuyEntry = channel_top - channel_height * self.second_trade_procent
                    secondSellEntry = channel_bottom + channel_height * self.second_trade_procent

                    if high_price >= buyEntry and low_price <= sellEntry:
                        current_bar_is_shredder = True

            # 4. PĘTLA PO TICKACH W ŚWIECY
            opened_virtual_in_current_subbar = False
            opened_virtual_this_bar = False

            for tick_idx, tick in enumerate(price_path):
                is_bar_open_tick = (tick_idx == 0)
                is_subbar_close_tick = (tick_idx % 4 == 3)

                # KROK A: Wirtualne otwarcie 1-szej pozycji
                if self.transaction_status == 0 and not self.eod_closed_this_channel:
                    if channel_height > 0 and self.min_candle_height <= channel_height <= self.max_candle_height and in_time_range:
                        if not self.already_opened_this_channel:
                            if tick >= buyEntry:
                                exec_entry_1 = open_price if (is_bar_open_tick and open_price > buyEntry) else buyEntry
                                self.transaction_status = 1
                                self.actual_entry_1 = exec_entry_1
                                self.entry_channel_date = current_channel_date
                                self.actual_multiplier = self._get_current_multiplier()
                                self.actual_tp = mainBuyTP
                                self.actual_sl = mainBuySL
                                self.already_opened_this_channel = True
                                opened_virtual_in_current_subbar = True
                                opened_virtual_this_bar = True
                                if current_bar_is_shredder:
                                    self.sussy_candles += 1
                                    self.trade_was_shredded = True

                            elif tick <= sellEntry:
                                exec_entry_1 = open_price if (is_bar_open_tick and open_price < sellEntry) else sellEntry
                                self.transaction_status = -1
                                self.actual_entry_1 = exec_entry_1
                                self.entry_channel_date = current_channel_date
                                self.actual_multiplier = self._get_current_multiplier()
                                self.actual_tp = mainSellTP
                                self.actual_sl = mainSellSL
                                self.already_opened_this_channel = True
                                opened_virtual_in_current_subbar = True
                                opened_virtual_this_bar = True
                                if current_bar_is_shredder:
                                    self.sussy_candles += 1
                                    self.trade_was_shredded = True

                # KROK B: Realizacja zlecenia Limit 2. pozycji oraz wyjścia TP/SL
                if self.transaction_status != 0:
                    # --- ŚCIEŻKA LONG ---
                    if self.transaction_status in [1, 2]:
                        if (self.transaction_status == 1 and not self.eod_closed_this_channel and not opened_virtual_in_current_subbar
                                and not is_new_channel_start and not self.second_opened_this_channel
                                and channel_height > 0 and self.second_trade_stake > 0):
                            if self.limit_order_active and tick <= secondBuyEntry:
                                self.actual_entry_2 = secondBuyEntry
                                dist_to_second_tp = self.actual_tp - secondBuyEntry
                                stake_multiplier = self.second_trade_stake / 100.0
                                self.actual_qty_2 = (self.entry_amount * self.actual_multiplier * stake_multiplier) / dist_to_second_tp if dist_to_second_tp != 0 else 0.0
                                self.second_opened_this_channel = True
                                self.limit_order_active = False
                                self.transaction_status = 2
                                self.global_trade_id += 1
                                self.second_trade_id = self.global_trade_id
                                self._log_trade(t_id=self.second_trade_id, t_type="Otwarcie pozycji długiej", signal="Drugie Kupno", date_obj=actual_id, price=secondBuyEntry, qty=self.actual_qty_2, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)

                        # Wyjście TP LONG
                        if tick >= self.actual_tp:
                            exec_price = open_price if (is_bar_open_tick and open_price > self.actual_tp) else self.actual_tp
                            if self.transaction_status == 2:
                                won_amount_2 = (exec_price - self.actual_entry_2) * self.actual_qty_2
                                is_fake_win = self.trade_was_shredded and won_amount_2 > 0
                                if is_fake_win:
                                    estimated_loss_dist = channel_height * (1.0 + self.entry_height + self.sl) if channel_height > 0 else abs(self.actual_entry_2 - self.actual_sl)
                                    won_amount_2 = -1.0 * estimated_loss_dist * self.actual_qty_2
                                    self.double_loses += 1
                                    self.actual_losestreak += 1
                                else:
                                    self.double_wins += 1
                                    self._register_win_in_streak()
                                self.net_profit += won_amount_2
                                self._log_trade(t_id=self.second_trade_id, t_type="Zamknięcie pozycji długiej", signal="Zamknij Kupno", date_obj=actual_id, price=exec_price, qty=self.actual_qty_2, profit=won_amount_2, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                            else:
                                if self.trade_was_shredded:
                                    self.actual_losestreak += 1
                                else:
                                    self._register_win_in_streak()
                            self._reset_state()
                            break

                        # Wyjście SL LONG
                        elif tick <= self.actual_sl:
                            exec_price = open_price if (is_bar_open_tick and open_price < self.actual_sl) else self.actual_sl
                            if self.transaction_status == 2:
                                won_amount_2 = (exec_price - self.actual_entry_2) * self.actual_qty_2
                                self.net_profit += won_amount_2
                                self.double_loses += 1
                                self.actual_losestreak += 1
                                self._log_trade(t_id=self.second_trade_id, t_type="Zamknięcie pozycji długiej", signal="Zamknij Kupno", date_obj=actual_id, price=exec_price, qty=self.actual_qty_2, profit=won_amount_2, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                            else:
                                self.actual_losestreak += 1
                            self._reset_state()
                            break

                    # --- ŚCIEŻKA SHORT ---
                    elif self.transaction_status in [-1, -2]:
                        if (self.transaction_status == -1 and not self.eod_closed_this_channel and not opened_virtual_in_current_subbar
                                and not is_new_channel_start and not self.second_opened_this_channel
                                and channel_height > 0 and self.second_trade_stake > 0):
                            if self.limit_order_active and tick >= secondSellEntry:
                                self.actual_entry_2 = secondSellEntry
                                dist_to_second_tp = secondSellEntry - self.actual_tp
                                stake_multiplier = self.second_trade_stake / 100.0
                                self.actual_qty_2 = (self.entry_amount * self.actual_multiplier * stake_multiplier) / dist_to_second_tp if dist_to_second_tp != 0 else 0.0
                                self.second_opened_this_channel = True
                                self.limit_order_active = False
                                self.transaction_status = -2
                                self.global_trade_id += 1
                                self.second_trade_id = self.global_trade_id
                                self._log_trade(t_id=self.second_trade_id, t_type="Otwarcie pozycji krótkiej", signal="Druga Sprzedaż", date_obj=actual_id, price=secondSellEntry, qty=self.actual_qty_2, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)

                        # Wyjście TP SHORT
                        if tick <= self.actual_tp:
                            exec_price = open_price if (is_bar_open_tick and open_price < self.actual_tp) else self.actual_tp
                            if self.transaction_status == -2:
                                won_amount_2 = (self.actual_entry_2 - exec_price) * self.actual_qty_2
                                is_fake_win = self.trade_was_shredded and won_amount_2 > 0
                                if is_fake_win:
                                    estimated_loss_dist = channel_height * (1.0 + self.entry_height + self.sl) if channel_height > 0 else abs(self.actual_sl - self.actual_entry_2)
                                    won_amount_2 = -1.0 * estimated_loss_dist * self.actual_qty_2
                                    self.double_loses += 1
                                    self.actual_losestreak += 1
                                else:
                                    self.double_wins += 1
                                    self._register_win_in_streak()
                                self.net_profit += won_amount_2
                                self._log_trade(t_id=self.second_trade_id, t_type="Zamknięcie pozycji krótkiej", signal="Zamknij Sprzedaż", date_obj=actual_id, price=exec_price, qty=self.actual_qty_2, profit=won_amount_2, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                            else:
                                if self.trade_was_shredded:
                                    self.actual_losestreak += 1
                                else:
                                    self._register_win_in_streak()
                            self._reset_state()
                            break

                        # Wyjście SL SHORT
                        elif tick >= self.actual_sl:
                            exec_price = open_price if (is_bar_open_tick and open_price > self.actual_sl) else self.actual_sl
                            if self.transaction_status == -2:
                                won_amount_2 = (self.actual_entry_2 - exec_price) * self.actual_qty_2
                                self.net_profit += won_amount_2
                                self.double_loses += 1
                                self.actual_losestreak += 1
                                self._log_trade(t_id=self.second_trade_id, t_type="Zamknięcie pozycji krótkiej", signal="Zamknij Sprzedaż", date_obj=actual_id, price=exec_price, qty=self.actual_qty_2, profit=won_amount_2, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                            else:
                                self.actual_losestreak += 1
                            self._reset_state()
                            break

                # KROK C: Wewnątrz świecy 19:00 (gdy 1. pozycja otworzyła się na tej samej świecy 19:00):
                # W TV druga pozycja wchodzi jeszcze na tej samej świecy 19:00 tylko wtedy, gdy po wybiciu 1. pozycji
                # cena cofa się i zamyka świecę 19:00 po drugiej stronie progu 2. pozycji (np. 2026-05-28, 2026-06-18, 2026-08-06).
                if is_subbar_close_tick and opened_virtual_in_current_subbar:
                    if has_real_intrabar and is_in_channel_now and not is_new_channel_start and not self.second_opened_this_channel and channel_height > 0:
                        if self.transaction_status == 1 and tick > secondBuyEntry and close_price <= secondBuyEntry:
                            self.limit_order_active = True
                        elif self.transaction_status == -1 and tick < secondSellEntry and close_price >= secondSellEntry:
                            self.limit_order_active = True
                    opened_virtual_in_current_subbar = False

            # 5. ZAMKNIĘCIE GŁÓWNEJ ŚWIECY H1: UZBRAJANIE LUB ANULOWANIE ZLECEŃ (1:1 Z PINE SCRIPT)
            if is_in_channel_now:
                if not is_new_channel_start and not self.second_opened_this_channel and channel_height > 0:
                    # Jeśli 1. pozycja otworzyła się na tej świecy (19:00), w TV podczas calc_on_order_fills
                    # cena wypełnienia (buyEntry / sellEntry) zawsze uzbraja Limit na kolejną świecę (20:00),
                    # o ile sama świeca 19:00 nie zamknęła się już za progiem 2. pozycji!
                    if self.transaction_status == 1 and (close_price > secondBuyEntry or opened_virtual_this_bar):
                        self.limit_order_active = True
                    elif self.transaction_status == -1 and (close_price < secondSellEntry or opened_virtual_this_bar):
                        self.limit_order_active = True
            else:
                self.limit_order_active = False

            # 6. ZAMKNIĘCIE EOD NA KONIEC ŚWIECY (1:1 z isPastEodToday w Pine Script)
            if is_past_eod_today:
                self.already_opened_this_channel = True
                self.limit_order_active = False
                if not self.eod_closed_this_channel:
                    self.eod_closed_this_channel = True
                    if self.transaction_status != 0:
                        close_reason = "Zamknięcie pozycji - koniec dnia(biała świeca)"

                        if self.transaction_status == 2:
                            won_amount_2 = (close_price - self.actual_entry_2) * self.actual_qty_2
                            self.net_profit += won_amount_2
                            self._log_trade(t_id=self.second_trade_id, t_type="Zamknięcie pozycji długiej", signal=close_reason, date_obj=actual_id, price=close_price, qty=self.actual_qty_2, profit=won_amount_2, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                            if won_amount_2 > 0: self.eod_wins += 1
                            elif won_amount_2 < 0: self.eod_loses += 1
                            self.white_candles += 1
                        elif self.transaction_status == -2:
                            won_amount_2 = (self.actual_entry_2 - close_price) * self.actual_qty_2
                            self.net_profit += won_amount_2
                            self._log_trade(t_id=self.second_trade_id, t_type="Zamknięcie pozycji krótkiej", signal=close_reason, date_obj=actual_id, price=close_price, qty=self.actual_qty_2, profit=won_amount_2, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                            if won_amount_2 > 0: self.eod_wins += 1
                            elif won_amount_2 < 0: self.eod_loses += 1
                            self.white_candles += 1

                        self._reset_state()

                # KROK C: Wewnątrz świecy (calc_on_order_fills), gdy 1. pozycja otworzyła się na tej świecy (np. 19:00):
                if is_subbar_close_tick and opened_virtual_in_current_subbar:
                    if has_real_intrabar and is_in_channel_now and not is_new_channel_start and not self.second_opened_this_channel and channel_height > 0:
                        if self.transaction_status == 1 and tick > secondBuyEntry:
                            self.limit_order_active = True
                        elif self.transaction_status == -1 and tick < secondSellEntry:
                            self.limit_order_active = True
                    opened_virtual_in_current_subbar = False

            # 5. ZAMKNIĘCIE GŁÓWNEJ ŚWIECY H1: UZBRAJANIE LUB ANULOWANIE ZLECEŃ (1:1 Z PINE SCRIPT)
            if is_in_channel_now:
                if not is_new_channel_start and not self.second_opened_this_channel and channel_height > 0:
                    if self.transaction_status == 1 and close_price > secondBuyEntry:
                        self.limit_order_active = True
                    elif self.transaction_status == -1 and close_price < secondSellEntry:
                        self.limit_order_active = True
            else:
                self.limit_order_active = False

            # 6. ZAMKNIĘCIE EOD NA KONIEC ŚWIECY (1:1 z isPastEodToday w Pine Script)
            if is_past_eod_today:
                self.already_opened_this_channel = True
                self.limit_order_active = False
                if not self.eod_closed_this_channel:
                    self.eod_closed_this_channel = True
                    if self.transaction_status != 0:
                        close_reason = "Zamknięcie pozycji - koniec dnia(biała świeca)"

                        if self.transaction_status == 2:
                            won_amount_2 = (close_price - self.actual_entry_2) * self.actual_qty_2
                            self.net_profit += won_amount_2
                            self._log_trade(t_id=self.second_trade_id, t_type="Zamknięcie pozycji długiej", signal=close_reason, date_obj=actual_id, price=close_price, qty=self.actual_qty_2, profit=won_amount_2, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                            if won_amount_2 > 0: self.eod_wins += 1
                            elif won_amount_2 < 0: self.eod_loses += 1
                            self.white_candles += 1
                        elif self.transaction_status == -2:
                            won_amount_2 = (self.actual_entry_2 - close_price) * self.actual_qty_2
                            self.net_profit += won_amount_2
                            self._log_trade(t_id=self.second_trade_id, t_type="Zamknięcie pozycji krótkiej", signal=close_reason, date_obj=actual_id, price=close_price, qty=self.actual_qty_2, profit=won_amount_2, open_price=open_price, close_price=close_price, high_price=high_price, low_price=low_price)
                            if won_amount_2 > 0: self.eod_wins += 1
                            elif won_amount_2 < 0: self.eod_loses += 1
                            self.white_candles += 1

                        self._reset_state()

    def get_summary_table(self):
        total_wins = self.double_wins
        total_trades = total_wins + self.double_loses
        win_rate = (total_wins / max(1, total_trades)) * 100

        stats = {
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
                if count > 0:
                    stats[f"Serie po {i} straty"] = count
        else:
            stats["Serie po 1 straty"] = 0

        return stats