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

    # Zmienne do trzymania kanału w pamięci bota
    active_channel_top = np.nan
    active_channel_bot = np.nan
    channel_candles_left = 0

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

        # === DYNAMICZNE BUDOWANIE KANAŁU (Zamiast Pandas) ===
        if hour == start_hour and minute == start_minute:
            already_opened_this_channel = False
            second_opened_this_channel = False
            
            if i >= candle_count:
                c_top = -999999.0
                c_bot = 999999.0
                # Cofamy się o 'candle_count' świec
                for j in range(1, candle_count + 1):
                    lookback_idx = i - j
                    if use_body:
                        c_max = max(data[lookback_idx, 5], data[lookback_idx, 6]) # Max Open/Close
                        c_min = min(data[lookback_idx, 5], data[lookback_idx, 6]) # Min Open/Close
                    else:
                        c_max = data[lookback_idx, 7] # High
                        c_min = data[lookback_idx, 8] # Low
                    
                    if c_max > c_top: c_top = c_max
                    if c_min < c_bot: c_bot = c_min
                
                active_channel_top = c_top
                active_channel_bot = c_bot
                channel_candles_left = time_limit + 1 # Utrzymujemy kanał przez X świec

        # Wygaśnięcie kanału
        if channel_candles_left > 0:
            channel_top = active_channel_top
            channel_bot = active_channel_bot
            channel_candles_left -= 1
        else:
            channel_top = np.nan
            channel_bot = np.nan
            active_channel_top = np.nan
            active_channel_bot = np.nan
                
        # === OTWIERANIE GŁÓWNYCH POZYCJI ===
        if transaction_status == 0:
            if channel_bot == channel_bot and channel_top == channel_top:
                channel_height = channel_top - channel_bot
                        
                if min_candle_height <= channel_height <= max_candle_height:
                    buyEntry = channel_top + channel_height * entry_height
                    sellEntry = channel_bot - channel_height * entry_height
                    
                    mainBuyTP = channel_top + channel_height * tp
                    mainBuySL = channel_bot - channel_height * sl
                    mainSellTP = channel_bot - channel_height * tp
                    mainSellSL = channel_top + channel_height * sl

                    if actual_losestreak == 0: multiplier = 1.0
                    elif actual_losestreak == 1: multiplier = multiplier_1
                    elif actual_losestreak == 2: multiplier = multiplier_2
                    elif actual_losestreak == 3: multiplier = multiplier_3
                    elif actual_losestreak == 4: multiplier = multiplier_4
                    elif actual_losestreak == 5: multiplier = multiplier_5
                    else: multiplier = multiplier_1
                    
                    lot_size = entry_amount * multiplier

                    if not already_opened_this_channel:
                        if high_price >= buyEntry and low_price <= sellEntry:
                            trade_was_shredded = True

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
                    
                if won_amount > 0: eod_wins += 1
                elif won_amount < 0: eod_loses += 1
                white_candles += 1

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
            
            if transaction_status == 1 and not second_opened_this_channel and second_trade_stake > 0 and not just_opened_long:
                secondBuyEntry = channel_top - channel_height * second_trade_procent
                if low_price <= secondBuyEntry:
                    actual_entry_2 = secondBuyEntry
                    dist_to_second_tp = actual_tp - secondBuyEntry
                    stake_multiplier = second_trade_stake / 100.0 
                    actual_qty_2 = (entry_amount * actual_multiplier * stake_multiplier) / dist_to_second_tp if dist_to_second_tp != 0 else 0
                    second_opened_this_channel = True
                    transaction_status = 2
                                    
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
                    
                if is_fake_win: actual_losestreak += 1
                else: actual_losestreak = 0
                    
                trade_was_shredded = False
                actual_sl = 0.0
                actual_tp = 0.0
                actual_entry = 0.0 
                actual_entry_2 = 0.0
                transaction_status = 0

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
            
            if transaction_status == -1 and not second_opened_this_channel and second_trade_stake > 0 and not just_opened_short:
                secondSellEntry = channel_bot + channel_height * second_trade_procent
                if high_price >= secondSellEntry:
                    actual_entry_2 = secondSellEntry
                    dist_to_second_tp = secondSellEntry - actual_tp
                    stake_multiplier = second_trade_stake / 100.0 
                    actual_qty_2 = (entry_amount * actual_multiplier * stake_multiplier) / dist_to_second_tp if dist_to_second_tp != 0 else 0
                    second_opened_this_channel = True
                    transaction_status = -2
                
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
                    
                if is_fake_win: actual_losestreak += 1
                else: actual_losestreak = 0
                    
                trade_was_shredded = False
                actual_sl = 0.0 
                actual_tp = 0.0 
                actual_entry = 0.0 
                actual_entry_2 = 0.0
                transaction_status = 0
                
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

        # =======================================================
        # === AKTUALIZACJA DRAWDOWNU (SAM DÓŁ PĘTLI FOR) ========
        # =======================================================
        if net_profit > max_peak:
            max_peak = net_profit
        
        current_dd = max_peak - net_profit
        if current_dd > max_drawdown:
            max_drawdown = current_dd

    # === PODSUMOWANIE PO PĘTLI ===
    total_trades = main_wins + double_wins + main_loses + double_loses
    win_rate = 0.0
    if total_trades != 0:        
        win_rate = ((main_wins + double_wins) / total_trades) * 100.0 

    # ZWRACAMY 4 PARAMETRY, DODANO MAX_DRAWDOWN
    return net_profit, total_trades, win_rate, max_drawdown

class FastBacktester:
    # Pobieramy CZYSTĄ macierz NumPy od razu z Optuny, zero operacji na Pandas!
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

        # Obliczanie czasu wygasania kanału
        if self.settings["timeframe"] == "5m": self.time_limit = self.channel_duration//5
        elif self.settings["timeframe"] == "10m": self.time_limit = self.channel_duration//10
        elif self.settings["timeframe"] == "15m": self.time_limit = self.channel_duration//15
        elif self.settings["timeframe"] == "30m": self.time_limit = self.channel_duration//30
        elif self.settings["timeframe"] == "1H": self.time_limit = self.channel_duration//60
        elif self.settings["timeframe"] == "4H": self.time_limit = self.channel_duration//240
        else: self.time_limit = 1

    def backtest(self):
        # Odpalenie samej Numby, żadnego Pandas w pętli!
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