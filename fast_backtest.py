import numpy as np
from numba import njit
import time 

@njit(nogil=True)
def faster_loop(data, start_hour, start_minute, entry_amount, sl, tp, min_candle_height, max_candle_height, entry_height, multiplier_1, multiplier_2, multiplier_3, multiplier_4, multiplier_5, close_friday, friday_close_hour, close_eod, close_hour, second_trade_procent, second_trade_stake, use_body, candle_count, time_limit):
    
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

    net_profit = 0.0
    max_peak = 0.0
    max_drawdown = 0.0
    main_loses = 0
    main_wins = 0
    double_loses = 0
    double_wins = 0
    eod_wins = 0
    eod_loses = 0
    white_candles = 0

    active_channel_top = np.nan
    active_channel_bot = np.nan
    channel_candles_left = 0
    
    # Przechowywanie dnia startu kanału, by kasować wczorajsze EOD
    entry_channel_day = -1
    entry_channel_month = -1
    allowed_direction = 0

    for i in range(len(data)):
        minute = data[i, 0]
        hour = data[i, 1]
        day = data[i, 2]
        month = data[i, 3]
        year = data[i, 4]
        open_price = data[i, 5]
        close_price = data[i, 6]
        high_price = data[i, 7]
        low_price = data[i, 8]
        is_friday = data[i, 9]

        just_opened_long = False
        just_opened_short = False

        # --- ZARZĄDZANIE KANAŁEM (Start) ---
        is_channel_start = (hour == start_hour and minute == start_minute)
        
        if is_channel_start:
            already_opened_this_channel = False
            second_opened_this_channel = False
            allowed_direction = 0
            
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
                    
                    if c_max > c_top: c_top = c_max
                    if c_min < c_bot: c_bot = c_min
                
                active_channel_top = c_top
                active_channel_bot = c_bot
                channel_candles_left = time_limit + 1 

        # Wygaśnięcie kanału (limity)
        if channel_candles_left > 0:
            channel_top = active_channel_top
            channel_bot = active_channel_bot
            channel_candles_left -= 1
        else:
            channel_top = np.nan
            channel_bot = np.nan
            active_channel_top = np.nan
            active_channel_bot = np.nan

        # --- ZAMKNIĘCIE: NOWY KANAŁ (Wczoraj vs Dzisiaj) ---
        if transaction_status != 0 and is_channel_start:
            if entry_channel_day != -1 and (entry_channel_day != day or entry_channel_month != month):
                
                if transaction_status in [1, 2]: allowed_direction = 1
                elif transaction_status in [-1, -2]: allowed_direction = -1

                won_amount = 0.0
                if transaction_status in [1, 2]:
                    won_amount = (open_price - actual_entry) * actual_qty
                    net_profit += won_amount
                    if won_amount > 0: eod_wins += 1
                    else: eod_loses += 1
                    if transaction_status == 2:
                        won_amount_2 = (open_price - actual_entry_2) * actual_qty_2
                        net_profit += won_amount_2
                        
                elif transaction_status in [-1, -2]:
                    won_amount = (actual_entry - open_price) * actual_qty
                    net_profit += won_amount
                    if won_amount > 0: eod_wins += 1
                    else: eod_loses += 1
                    if transaction_status == -2:
                        won_amount_2 = (actual_entry_2 - open_price) * actual_qty_2
                        net_profit += won_amount_2
                
                white_candles += 1
                transaction_status = 0
                trade_was_shredded = False
                actual_sl = 0.0; actual_tp = 0.0; actual_entry = 0.0; actual_entry_2 = 0.0
                entry_channel_day = -1; entry_channel_month = -1

        # --- KONSTRUKCJA TRAJEKTORII ŚWIECY ---
        # Ustalenie kolejności iteracji ticków
        dist_to_high = abs(high_price - open_price)
        dist_to_low = abs(open_price - low_price)
        
        # Numba nie potrafi dynamicznie robić `for tick in list`, więc symulujemy to manualnie.
        # Definiujemy 4 ticki
        t1 = open_price
        if dist_to_high <= dist_to_low:
            t2 = high_price; t3 = low_price
        else:
            t2 = low_price; t3 = high_price
        t4 = close_price
        
        ticks = (t1, t2, t3, t4)

        # Progi
        channel_height = 0.0
        buyEntry = sellEntry = mainBuyTP = mainBuySL = mainSellTP = mainSellSL = 0.0
        current_bar_is_shredder = False

        if channel_bot == channel_bot and channel_top == channel_top: # Check if not NaN
            channel_height = channel_top - channel_bot
            if min_candle_height <= channel_height <= max_candle_height:
                buyEntry = channel_top + channel_height * entry_height
                sellEntry = channel_bot - channel_height * entry_height
                
                mainBuyTP = channel_top + channel_height * tp
                mainBuySL = channel_bot - channel_height * sl
                mainSellTP = channel_bot - channel_height * tp
                mainSellSL = channel_top + channel_height * sl
                
                if high_price >= buyEntry and low_price <= sellEntry:
                    current_bar_is_shredder = True

        # --- PĘTLA TICKÓW ---
        for tick in ticks:
            
            # === WEJŚCIA ===
            if transaction_status == 0:
                if channel_height > 0.0 and min_candle_height <= channel_height <= max_candle_height:
                    
                    if actual_losestreak == 0: multiplier = 1.0
                    elif actual_losestreak == 1: multiplier = multiplier_1
                    elif actual_losestreak == 2: multiplier = multiplier_2
                    elif actual_losestreak == 3: multiplier = multiplier_3
                    elif actual_losestreak == 4: multiplier = multiplier_4
                    elif actual_losestreak == 5: multiplier = multiplier_5
                    else: multiplier = multiplier_1

                    if not already_opened_this_channel:
                        # LONG
                        if tick >= buyEntry and allowed_direction in [0, 1]:
                            transaction_status = 1
                            entry_channel_day = day
                            entry_channel_month = month
                            just_opened_long = True
                            actual_multiplier = multiplier
                            
                            # Gaps
                            if tick == open_price and open_price > buyEntry: exec_entry = open_price
                            else: exec_entry = buyEntry
                            
                            actual_entry = exec_entry
                            actual_tp = mainBuyTP
                            actual_sl = mainBuySL
                            already_opened_this_channel = True
                            distance_tp = channel_height * tp
                            actual_qty = (entry_amount * multiplier) / distance_tp if distance_tp != 0 else 0
                            
                            if current_bar_is_shredder:
                                trade_was_shredded = True
                                
                        # SHORT
                        elif tick <= sellEntry and allowed_direction in [0, -1]:
                            transaction_status = -1
                            entry_channel_day = day
                            entry_channel_month = month
                            just_opened_short = True
                            actual_multiplier = multiplier
                            
                            # Gaps
                            if tick == open_price and open_price < sellEntry: exec_entry = open_price
                            else: exec_entry = sellEntry
                            
                            actual_entry = exec_entry
                            actual_tp = mainSellTP
                            actual_sl = mainSellSL
                            already_opened_this_channel = True
                            distance_tp = channel_height * tp
                            actual_qty = (entry_amount * multiplier) / distance_tp if distance_tp != 0 else 0
                            
                            if current_bar_is_shredder:
                                trade_was_shredded = True
            
            # === WYJŚCIA LUB DRUGIE WEJŚCIA ===
            if transaction_status != 0:
                
                # LOGIKA LONG
                if transaction_status in [1, 2]:
                    # Drugie Wejście
                    if transaction_status == 1 and not second_opened_this_channel and second_trade_stake > 0 and not just_opened_long:
                        secondBuyEntry = channel_top - channel_height * second_trade_procent
                        if tick <= secondBuyEntry:
                            actual_entry_2 = secondBuyEntry
                            dist_to_second_tp = actual_tp - secondBuyEntry
                            stake_multiplier = second_trade_stake / 100.0 
                            actual_qty_2 = (entry_amount * actual_multiplier * stake_multiplier) / dist_to_second_tp if dist_to_second_tp != 0 else 0
                            second_opened_this_channel = True
                            transaction_status = 2
                                    
                    # Take Profit
                    if tick >= actual_tp:
                        exec_price = open_price if (tick == open_price and open_price > actual_tp) else actual_tp
                        won_amount_1 = (exec_price - actual_entry) * actual_qty
                        is_fake_win = trade_was_shredded and won_amount_1 > 0
                        
                        if is_fake_win:
                            estimated_loss_dist = channel_height * (1.0 + entry_height + sl)
                            won_amount_1 = -1 * estimated_loss_dist * actual_qty
                            main_loses += 1
                        else:
                            main_wins += 1
                            
                        net_profit += won_amount_1
                        
                        if transaction_status == 2:
                            won_amount_2 = (exec_price - actual_entry_2) * actual_qty_2
                            if is_fake_win:
                                won_amount_2 = -abs(won_amount_2) 
                                double_loses += 1
                            else:
                                double_wins += 1
                            net_profit += won_amount_2
                            
                        if is_fake_win: actual_losestreak += 1
                        else: actual_losestreak = 0
                            
                        trade_was_shredded = False
                        actual_sl = 0.0; actual_tp = 0.0; actual_entry = 0.0; actual_entry_2 = 0.0
                        transaction_status = 0
                        entry_channel_day = -1; entry_channel_month = -1

                    # Stop Loss
                    elif tick <= actual_sl:
                        exec_price = open_price if (tick == open_price and open_price < actual_sl) else actual_sl
                        won_amount_1 = (exec_price - actual_entry) * actual_qty
                        net_profit += won_amount_1
                        main_loses += 1
                        
                        if transaction_status == 2:
                            won_amount_2 = (exec_price - actual_entry_2) * actual_qty_2
                            net_profit += won_amount_2
                            double_loses += 1
                            
                        actual_losestreak += 1
                        trade_was_shredded = False
                        actual_sl = 0.0; actual_tp = 0.0; actual_entry = 0.0; actual_entry_2 = 0.0
                        transaction_status = 0
                        entry_channel_day = -1; entry_channel_month = -1

                # LOGIKA SHORT
                elif transaction_status in [-1, -2]:
                    # Drugie Wejście
                    if transaction_status == -1 and not second_opened_this_channel and second_trade_stake > 0 and not just_opened_short:
                        secondSellEntry = channel_bot + channel_height * second_trade_procent
                        if tick >= secondSellEntry:
                            actual_entry_2 = secondSellEntry
                            dist_to_second_tp = secondSellEntry - actual_tp
                            stake_multiplier = second_trade_stake / 100.0 
                            actual_qty_2 = (entry_amount * actual_multiplier * stake_multiplier) / dist_to_second_tp if dist_to_second_tp != 0 else 0
                            second_opened_this_channel = True
                            transaction_status = -2
                        
                    # Take Profit
                    if tick <= actual_tp:
                        exec_price = open_price if (tick == open_price and open_price < actual_tp) else actual_tp
                        won_amount_1 = (actual_entry - exec_price) * actual_qty
                        is_fake_win = trade_was_shredded and won_amount_1 > 0
                        
                        if is_fake_win:
                            estimated_loss_dist = channel_height * (1.0 + entry_height + sl)
                            won_amount_1 = -1 * estimated_loss_dist * actual_qty
                            main_loses += 1
                        else:
                            main_wins += 1
                            
                        net_profit += won_amount_1
                        
                        if transaction_status == -2:
                            won_amount_2 = (actual_entry_2 - exec_price) * actual_qty_2
                            if is_fake_win:
                                won_amount_2 = -abs(won_amount_2)
                                double_loses += 1
                            else:
                                double_wins += 1
                            net_profit += won_amount_2
                            
                        if is_fake_win: actual_losestreak += 1
                        else: actual_losestreak = 0
                            
                        trade_was_shredded = False
                        actual_sl = 0.0; actual_tp = 0.0; actual_entry = 0.0; actual_entry_2 = 0.0
                        transaction_status = 0
                        entry_channel_day = -1; entry_channel_month = -1
                        
                    # Stop Loss
                    elif tick >= actual_sl:
                        exec_price = open_price if (tick == open_price and open_price > actual_sl) else actual_sl
                        won_amount_1 = (actual_entry - exec_price) * actual_qty
                        net_profit += won_amount_1
                        main_loses += 1
                        
                        if transaction_status == -2:
                            won_amount_2 = (actual_entry_2 - exec_price) * actual_qty_2
                            net_profit += won_amount_2
                            double_loses += 1
                            
                        actual_losestreak += 1
                        trade_was_shredded = False
                        actual_sl = 0.0; actual_tp = 0.0; actual_entry = 0.0; actual_entry_2 = 0.0
                        transaction_status = 0
                        entry_channel_day = -1; entry_channel_month = -1

        # === ZAMYKANIE EOD (KONIEC DNIA) - NA ZAMKNIĘCIU ŚWIECY ===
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
                    if transaction_status == 2:
                        won_amount_2 = (close_price - actual_entry_2) * actual_qty_2
                        net_profit += won_amount_2
                elif transaction_status in [-1, -2]:
                    won_amount = (actual_entry - close_price) * actual_qty
                    net_profit += won_amount
                    if transaction_status == -2:
                        won_amount_2 = (actual_entry_2 - close_price) * actual_qty_2
                        net_profit += won_amount_2
                        
                if won_amount > 0: eod_wins += 1
                elif won_amount < 0: eod_loses += 1
                white_candles += 1
                
                transaction_status = 0
                trade_was_shredded = False
                actual_sl = 0.0; actual_tp = 0.0; actual_entry = 0.0; actual_entry_2 = 0.0
                entry_channel_day = -1; entry_channel_month = -1

        # Aktualizacja metryk kapitału
        if net_profit > max_peak:
            max_peak = net_profit
        current_dd = max_peak - net_profit
        if current_dd > max_drawdown:
            max_drawdown = current_dd

    total_trades = main_wins + double_wins + main_loses + double_loses
    win_rate = 0.0
    if total_trades != 0:        
        win_rate = ((main_wins + double_wins) / total_trades) * 100.0 

    return net_profit, total_trades, win_rate, max_drawdown

class FastBacktester:
    def __init__(self, core_matrix, settings:dict):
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
        self.tp = float(settings['take_profit']) / 100
        self.sl = float(settings['stop_loss']) / 100
        self.second_trade_procent = float(settings['second_trade_percent']) / 100.0
        self.second_trade_stake = float(settings['second_trade_stake'])

        self.close_eod = bool(settings['close_eod'])
        self.close_hour = int(settings['close_hour'])
        self.close_friday = bool(settings['close_friday'])
        self.friday_close_hour = int(settings['friday_close_hour'])

        self.multiplier_1 = float(settings['multiplier_1'])
        self.multiplier_2 = float(settings['multiplier_2'])
        self.multiplier_3 = float(settings['multiplier_3'])
        self.multiplier_4 = float(settings['multiplier_4'])
        self.multiplier_5 = float(settings['multiplier_5'])
        
        if self.settings["timeframe"] == "5m": self.time_limit = max(1, self.channel_duration // 5)
        elif self.settings["timeframe"] == "10m": self.time_limit = max(1, self.channel_duration // 10)
        elif self.settings["timeframe"] == "15m": self.time_limit = max(1, self.channel_duration // 15)
        elif self.settings["timeframe"] == "30m": self.time_limit = max(1, self.channel_duration // 30)
        elif self.settings["timeframe"] == "1H": self.time_limit = max(1, self.channel_duration // 60)
        elif self.settings["timeframe"] == "4H": self.time_limit = max(1, self.channel_duration // 240)
        else: self.time_limit = 1

    def backtest(self):
        self.net_profit, self.total_trades, self.win_rate,self.max_drawdown = faster_loop(
            self.core,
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
            self.second_trade_stake,
            self.use_body,
            self.candle_count,
            self.time_limit
        )

    def get_results(self):
        return self.win_rate, self.net_profit, self.total_trades, self.max_drawdown