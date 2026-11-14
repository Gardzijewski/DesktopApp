import numpy as np
from numba import njit

@njit(nogil=True)
def faster_second_loop(
    data,
    start_hour,
    start_minute,
    channel_duration,
    entry_amount,
    sl,
    tp,
    min_candle_height,
    max_candle_height,
    entry_height,
    second_trade_procent,
    second_trade_stake,
    multiplier_1,
    multiplier_2,
    multiplier_3,
    multiplier_4,
    multiplier_5,
    multiplier_6,
    close_friday,
    friday_close_hour,
    close_eod,
    close_hour,
    use_body,
    candle_count,
    time_limit
):
    # Statusy maszyny stanów:
    # 0  -> brak pozycji
    # 1  -> wirtualny LONG (1. pozycja aktywna w tle)
    # 2  -> fizyczny LONG (2. pozycja otwarta)
    # -1 -> wirtualny SHORT (1. pozycja aktywna w tle)
    # -2 -> fizyczny SHORT (2. pozycja otwarta)
    transaction_status = 0
    actual_losestreak = 0
    actual_tp = 0.0
    actual_sl = 0.0
    actual_entry_2 = 0.0
    actual_qty_2 = 0.0
    actual_multiplier = 1.0

    already_opened_this_channel = False
    second_opened_this_channel = False
    eod_closed_this_channel = False
    limit_order_active = False
    was_in_channel_previous_bar = False
    trade_was_shredded = False

    net_profit = 0.0
    max_peak = 0.0
    max_drawdown = 0.0
    double_loses = 0
    double_wins = 0
    eod_wins = 0
    eod_loses = 0
    white_candles = 0

    active_channel_top = np.nan
    active_channel_bot = np.nan
    channel_candles_left = 0

    entry_channel_day = -1
    entry_channel_month = -1
    entry_channel_year = -1

    for i in range(len(data)):
        minute = int(data[i, 0])
        hour = int(data[i, 1])
        day = int(data[i, 2])
        month = int(data[i, 3])
        year = int(data[i, 4])
        open_price = data[i, 5]
        close_price = data[i, 6]
        high_price = data[i, 7]
        low_price = data[i, 8]
        is_friday = int(data[i, 9])

        # --- SEKCJA 1: ZARZĄDZANIE DNIEM KANAŁU I TIMESTAMPEM EOD ---
        actual_minutes = hour * 60 + minute
        start_minutes = start_hour * 60 + start_minute

        ch_day = day
        ch_month = month
        ch_year = year
        if actual_minutes < start_minutes:
            ch_day -= 1
            if ch_day < 1:
                ch_month -= 1
                if ch_month < 1:
                    ch_month = 12
                    ch_year -= 1
                if ch_month in (1, 3, 5, 7, 8, 10, 12):
                    ch_day = 31
                elif ch_month in (4, 6, 9, 11):
                    ch_day = 30
                else:
                    ch_day = 29 if (ch_year % 4 == 0) else 28

        elapsed_from_start = actual_minutes - start_minutes
        if elapsed_from_start < 0:
            elapsed_from_start += 1440

        is_in_channel_raw = (0 <= elapsed_from_start < channel_duration)
        is_new_channel_start = is_in_channel_raw and not was_in_channel_previous_bar
        was_in_channel_previous_bar = is_in_channel_raw

        active_eod_hour = friday_close_hour if (is_friday == 1 and close_friday) else close_hour
        is_eod_enabled = True if (is_friday == 1 and close_friday) else close_eod

        hours_to_eod = (active_eod_hour - start_hour) if active_eod_hour >= start_hour else (24 - start_hour + active_eod_hour)
        minutes_to_eod = hours_to_eod * 60 - start_minute
        is_past_eod_today = is_eod_enabled and (elapsed_from_start >= minutes_to_eod)
        is_in_channel_now = is_in_channel_raw and not is_past_eod_today

        if is_new_channel_start:
            already_opened_this_channel = False
            second_opened_this_channel = False
            eod_closed_this_channel = False
            limit_order_active = False

            if i >= candle_count:
                c_top = -999999.0
                c_bot = 999999.0
                for j in range(1, candle_count + 1):
                    lookback_idx = i - j
                    if use_body:
                        c_max = max(data[lookback_idx, 5], data[lookback_idx, 6])
                        c_min = min(data[lookback_idx, 5], data[lookback_idx, 6])
                    else:
                        c_max = data[lookback_idx, 7]
                        c_min = data[lookback_idx, 8]

                    if c_max > c_top:
                        c_top = c_max
                    if c_min < c_bot:
                        c_bot = c_min

                active_channel_top = c_top
                active_channel_bot = c_bot
                channel_candles_left = time_limit + 1

            # Zamknięcie awaryjne na nowym kanale (tylko gdy EOD wyłączony i pozycja przetrwała noc)
            if transaction_status != 0 and entry_channel_day != -1:
                if entry_channel_day != ch_day or entry_channel_month != ch_month or entry_channel_year != ch_year:
                    if transaction_status == 2:
                        won_amount_2 = (open_price - actual_entry_2) * actual_qty_2
                        net_profit += won_amount_2
                        if won_amount_2 > 0:
                            eod_wins += 1
                        elif won_amount_2 < 0:
                            eod_loses += 1
                        white_candles += 1
                    elif transaction_status == -2:
                        won_amount_2 = (actual_entry_2 - open_price) * actual_qty_2
                        net_profit += won_amount_2
                        if won_amount_2 > 0:
                            eod_wins += 1
                        elif won_amount_2 < 0:
                            eod_loses += 1
                        white_candles += 1

                    transaction_status = 0
                    trade_was_shredded = False
                    actual_sl = 0.0
                    actual_tp = 0.0
                    actual_entry_2 = 0.0
                    actual_qty_2 = 0.0
                    limit_order_active = False
                    entry_channel_day = -1
                    entry_channel_month = -1
                    entry_channel_year = -1

        # Propagacja ram kanału (odpowiednik ffill(limit=time_limit))
        if channel_candles_left > 0:
            channel_top = active_channel_top
            channel_bot = active_channel_bot
            channel_candles_left -= 1
        else:
            channel_top = np.nan
            channel_bot = np.nan
            active_channel_top = np.nan
            active_channel_bot = np.nan

        # --- SEKCJA 2: KONSTRUKCJA ŚCIEŻKI CENY (OHLC) ---
        dist_to_high = abs(high_price - open_price)
        dist_to_low = abs(open_price - low_price)

        t1 = open_price
        if dist_to_high <= dist_to_low:
            t2 = high_price
            t3 = low_price
        else:
            t2 = low_price
            t3 = high_price
        t4 = close_price
        ticks = (t1, t2, t3, t4)

        # --- SEKCJA 3: OBLICZENIE POZIOMÓW CENOWYCH ---
        channel_height = 0.0
        buyEntry = 0.0
        sellEntry = 0.0
        mainBuyTP = 0.0
        mainBuySL = 0.0
        mainSellTP = 0.0
        mainSellSL = 0.0
        secondBuyEntry = 0.0
        secondSellEntry = 0.0
        current_bar_is_shredder = False

        if not eod_closed_this_channel and channel_bot == channel_bot and channel_top == channel_top:
            channel_height = channel_top - channel_bot
            if min_candle_height <= channel_height <= max_candle_height:
                buyEntry = channel_top + channel_height * entry_height
                sellEntry = channel_bottom - channel_height * entry_height

                mainBuyTP = channel_top + channel_height * tp
                mainBuySL = channel_bottom - channel_height * sl
                mainSellTP = channel_bottom - channel_height * tp
                mainSellSL = channel_top + channel_height * sl

                secondBuyEntry = channel_top - channel_height * second_trade_procent
                secondSellEntry = channel_bottom + channel_height * second_trade_procent

                if high_price >= buyEntry and low_price <= sellEntry:
                    current_bar_is_shredder = True

        # --- SEKCJA 4: PĘTLA PO TICKACH W ŚWIECY ---
        opened_virtual_this_bar = False

        for tick_idx in range(4):
            tick = ticks[tick_idx]
            is_bar_open_tick = (tick_idx == 0)

            # KROK A: Wirtualne otwarcie 1-szej pozycji (wyzwalacz dla 2-giej)
            if transaction_status == 0 and not eod_closed_this_channel:
                if channel_height > 0.0 and min_candle_height <= channel_height <= max_candle_height:
                    if not already_opened_this_channel:
                        if actual_losestreak == 0:
                            mult = 1.0
                        elif actual_losestreak == 1:
                            mult = multiplier_1
                        elif actual_losestreak == 2:
                            mult = multiplier_2
                        elif actual_losestreak == 3:
                            mult = multiplier_3
                        elif actual_losestreak == 4:
                            mult = multiplier_4
                        elif actual_losestreak == 5:
                            mult = multiplier_5
                        elif actual_losestreak >= 6:
                            mult = multiplier_6
                        else:
                            mult = multiplier_1

                        if tick >= buyEntry:
                            transaction_status = 1
                            entry_channel_day = ch_day
                            entry_channel_month = ch_month
                            entry_channel_year = ch_year
                            actual_multiplier = mult
                            actual_tp = mainBuyTP
                            actual_sl = mainBuySL
                            already_opened_this_channel = True
                            opened_virtual_this_bar = True
                            if current_bar_is_shredder:
                                trade_was_shredded = True

                        elif tick <= sellEntry:
                            transaction_status = -1
                            entry_channel_day = ch_day
                            entry_channel_month = ch_month
                            entry_channel_year = ch_year
                            actual_multiplier = mult
                            actual_tp = mainSellTP
                            actual_sl = mainSellSL
                            already_opened_this_channel = True
                            opened_virtual_this_bar = True
                            if current_bar_is_shredder:
                                trade_was_shredded = True

            # KROK B: Egzekucja zlecenia Limit 2-giej pozycji oraz wyjścia TP/SL
            if transaction_status != 0:
                # --- ŚCIEŻKA LONG ---
                if transaction_status == 1 or transaction_status == 2:
                    if (
                        transaction_status == 1
                        and not eod_closed_this_channel
                        and not opened_virtual_this_bar
                        and not is_new_channel_start
                        and not second_opened_this_channel
                        and channel_height > 0.0
                        and second_trade_stake > 0.0
                    ):
                        if limit_order_active and tick <= secondBuyEntry:
                            actual_entry_2 = secondBuyEntry
                            dist_to_second_tp = actual_tp - secondBuyEntry
                            stake_multiplier = second_trade_stake / 100.0
                            actual_qty_2 = (
                                (entry_amount * actual_multiplier * stake_multiplier) / dist_to_second_tp
                                if dist_to_second_tp != 0.0
                                else 0.0
                            )
                            second_opened_this_channel = True
                            limit_order_active = False
                            transaction_status = 2

                    # Take Profit LONG
                    if tick >= actual_tp:
                        exec_price = open_price if (is_bar_open_tick and open_price > actual_tp) else actual_tp
                        if transaction_status == 2:
                            won_amount_2 = (exec_price - actual_entry_2) * actual_qty_2
                            is_fake_win = trade_was_shredded and won_amount_2 > 0.0
                            if is_fake_win:
                                estimated_loss_dist = (
                                    channel_height * (1.0 + entry_height + sl)
                                    if channel_height > 0.0
                                    else abs(actual_entry_2 - actual_sl)
                                )
                                won_amount_2 = -1.0 * estimated_loss_dist * actual_qty_2
                                double_loses += 1
                                actual_losestreak += 1
                            else:
                                double_wins += 1
                                actual_losestreak = 0
                            net_profit += won_amount_2
                        else:
                            if trade_was_shredded:
                                actual_losestreak += 1
                            else:
                                actual_losestreak = 0

                        transaction_status = 0
                        trade_was_shredded = False
                        actual_sl = 0.0
                        actual_tp = 0.0
                        actual_entry_2 = 0.0
                        actual_qty_2 = 0.0
                        limit_order_active = False
                        entry_channel_day = -1
                        entry_channel_month = -1
                        entry_channel_year = -1
                        break

                    # Stop Loss LONG
                    elif tick <= actual_sl:
                        exec_price = open_price if (is_bar_open_tick and open_price < actual_sl) else actual_sl
                        if transaction_status == 2:
                            won_amount_2 = (exec_price - actual_entry_2) * actual_qty_2
                            net_profit += won_amount_2
                            double_loses += 1
                        actual_losestreak += 1

                        transaction_status = 0
                        trade_was_shredded = False
                        actual_sl = 0.0
                        actual_tp = 0.0
                        actual_entry_2 = 0.0
                        actual_qty_2 = 0.0
                        limit_order_active = False
                        entry_channel_day = -1
                        entry_channel_month = -1
                        entry_channel_year = -1
                        break

                # --- ŚCIEŻKA SHORT ---
                elif transaction_status == -1 or transaction_status == -2:
                    if (
                        transaction_status == -1
                        and not eod_closed_this_channel
                        and not opened_virtual_this_bar
                        and not is_new_channel_start
                        and not second_opened_this_channel
                        and channel_height > 0.0
                        and second_trade_stake > 0.0
                    ):
                        if limit_order_active and tick >= secondSellEntry:
                            actual_entry_2 = secondSellEntry
                            dist_to_second_tp = secondSellEntry - actual_tp
                            stake_multiplier = second_trade_stake / 100.0
                            actual_qty_2 = (
                                (entry_amount * actual_multiplier * stake_multiplier) / dist_to_second_tp
                                if dist_to_second_tp != 0.0
                                else 0.0
                            )
                            second_opened_this_channel = True
                            limit_order_active = False
                            transaction_status = -2

                    # Take Profit SHORT
                    if tick <= actual_tp:
                        exec_price = open_price if (is_bar_open_tick and open_price < actual_tp) else actual_tp
                        if transaction_status == -2:
                            won_amount_2 = (actual_entry_2 - exec_price) * actual_qty_2
                            is_fake_win = trade_was_shredded and won_amount_2 > 0.0
                            if is_fake_win:
                                estimated_loss_dist = (
                                    channel_height * (1.0 + entry_height + sl)
                                    if channel_height > 0.0
                                    else abs(actual_sl - actual_entry_2)
                                )
                                won_amount_2 = -1.0 * estimated_loss_dist * actual_qty_2
                                double_loses += 1
                                actual_losestreak += 1
                            else:
                                double_wins += 1
                                actual_losestreak = 0
                            net_profit += won_amount_2
                        else:
                            if trade_was_shredded:
                                actual_losestreak += 1
                            else:
                                actual_losestreak = 0

                        transaction_status = 0
                        trade_was_shredded = False
                        actual_sl = 0.0
                        actual_tp = 0.0
                        actual_entry_2 = 0.0
                        actual_qty_2 = 0.0
                        limit_order_active = False
                        entry_channel_day = -1
                        entry_channel_month = -1
                        entry_channel_year = -1
                        break

                    # Stop Loss SHORT
                    elif tick >= actual_sl:
                        exec_price = open_price if (is_bar_open_tick and open_price > actual_sl) else actual_sl
                        if transaction_status == -2:
                            won_amount_2 = (actual_entry_2 - exec_price) * actual_qty_2
                            net_profit += won_amount_2
                            double_loses += 1
                        actual_losestreak += 1

                        transaction_status = 0
                        trade_was_shredded = False
                        actual_sl = 0.0
                        actual_tp = 0.0
                        actual_entry_2 = 0.0
                        actual_qty_2 = 0.0
                        limit_order_active = False
                        entry_channel_day = -1
                        entry_channel_month = -1
                        entry_channel_year = -1
                        break

        # --- SEKCJA 5: UZBRAJANIE LUB ANULOWANIE ZLECENIA LIMIT NA KONIEC ŚWIECY ---
        if is_in_channel_now:
            if not is_new_channel_start and not second_opened_this_channel and channel_height > 0.0:
                if transaction_status == 1 and (close_price > secondBuyEntry or opened_virtual_this_bar):
                    limit_order_active = True
                elif transaction_status == -1 and (close_price < secondSellEntry or opened_virtual_this_bar):
                    limit_order_active = True
        else:
            limit_order_active = False

        # --- SEKCJA 6: ZAMKNIĘCIE EOD NA KONIEC ŚWIECY (1:1 z isPastEodToday) ---
        if is_past_eod_today:
            already_opened_this_channel = True
            limit_order_active = False
            if not eod_closed_this_channel:
                eod_closed_this_channel = True
                if transaction_status != 0:
                    if transaction_status == 2:
                        won_amount_2 = (close_price - actual_entry_2) * actual_qty_2
                        net_profit += won_amount_2
                        if won_amount_2 > 0.0:
                            eod_wins += 1
                        elif won_amount_2 < 0.0:
                            eod_loses += 1
                        white_candles += 1
                    elif transaction_status == -2:
                        won_amount_2 = (actual_entry_2 - close_price) * actual_qty_2
                        net_profit += won_amount_2
                        if won_amount_2 > 0.0:
                            eod_wins += 1
                        elif won_amount_2 < 0.0:
                            eod_loses += 1
                        white_candles += 1

                    transaction_status = 0
                    trade_was_shredded = False
                    actual_sl = 0.0
                    actual_tp = 0.0
                    actual_entry_2 = 0.0
                    actual_qty_2 = 0.0
                    entry_channel_day = -1
                    entry_channel_month = -1
                    entry_channel_year = -1

        # Aktualizacja metryk obsunięcia kapitału (Drawdown)
        if net_profit > max_peak:
            max_peak = net_profit
        current_dd = max_peak - net_profit
        if current_dd > max_drawdown:
            max_drawdown = current_dd

    total_trades = double_wins + double_loses + eod_wins + eod_loses
    win_rate = 0.0
    if (double_wins + double_loses) != 0:
        win_rate = (double_wins / (double_wins + double_loses)) * 100.0

    return net_profit, total_trades, win_rate, max_drawdown


class FastSecondBacktester:
    def __init__(self, core_matrix, settings: dict):
        self.core = core_matrix
        self.settings = settings.copy()

        self.start_hour = int(settings['start_hour'])
        self.start_minute = int(settings['start_minute'])
        self.channel_duration = int(settings['channel_duration'])
        self.use_body = bool(settings['use_body'])
        self.candle_count = int(str(settings['candle_count']).split()[0])
        self.min_candle_height = float(settings['min_candle_height'])
        self.max_candle_height = float(settings['max_candle_height'])

        self.entry_amount = float(settings['entry_amount'])
        self.entry_height = float(settings['first_trade_percent']) / 100.0
        self.tp = float(settings['take_profit']) / 100.0
        self.sl = float(settings['stop_loss']) / 100.0

        self.second_trade_procent = float(settings.get('second_trade_percent', 0.0)) / 100.0
        self.second_trade_stake = float(settings.get('second_trade_stake', 100.0))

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

        tf_map = {"5m": 5, "10m": 10, "15m": 15, "30m": 30, "1H": 60, "4H": 240}
        tf_div = tf_map.get(self.settings["timeframe"], 60)
        self.time_limit = max(1, self.channel_duration // tf_div)

    def backtest(self):
        self.net_profit, self.total_trades, self.win_rate, self.max_drawdown = faster_second_loop(
            self.core,
            self.start_hour,
            self.start_minute,
            self.channel_duration,
            self.entry_amount,
            self.sl,
            self.tp,
            self.min_candle_height,
            self.max_candle_height,
            self.entry_height,
            self.second_trade_procent,
            self.second_trade_stake,
            self.multiplier_1,
            self.multiplier_2,
            self.multiplier_3,
            self.multiplier_4,
            self.multiplier_5,
            self.multiplier_6,
            self.close_friday,
            self.friday_close_hour,
            self.close_eod,
            self.close_hour,
            self.use_body,
            self.candle_count,
            self.time_limit
        )

    def get_results(self):
        return self.win_rate, self.net_profit, self.total_trades, self.max_drawdown