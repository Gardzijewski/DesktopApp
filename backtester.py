import pandas as pd
class Backtester:
    def __init__(self, df_candles, settings:dict):
        self.df = df_candles.copy() #zbior naszych swieczek         
        self.settings = settings.copy()
        self.transaction_status = 0
        self.actual_sl = None
        self.actual_tp = None
        self.actual_entry = None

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
            actual_id = row.Index
            open_price = row.Open
            close_price = row.Close
            high_price = row.High
            low_price = row.Low

            channel_top = row.Channel_Top
            channel_bottom = row.Channel_Bottom
            
            if self.transaction_status == 0:
                if pd.notna(channel_bottom) and pd.notna(channel_top):
                    channel_height = channel_top - channel_bottom
                    
                    buyEntry = channel_top + channel_height * self.entry_height
                    sellEntry = channel_bottom - channel_height * self.entry_height
                    
                    mainBuyTP = channel_top + channel_height * self.tp
                    mainBuySL = channel_bottom - channel_height * self.sl
                    
                    mainSellTP = channel_bottom - channel_height * self.tp
                    mainSellSL = channel_top + channel_height * self.sl
                    
                    #otwieranie longa
                    if high_price >= buyEntry:
                        print(f"🔥 [{actual_id}] Otwieram LONGA po {buyEntry}")
                        self.transaction_status = 1
                        self.actual_tp = mainBuyTP
                        self.actual_sl = mainBuySL
                        self.actual_entry = buyEntry
                    
                    #otwierania shorta
                    elif low_price <= sellEntry:
                        print(f"🩸 [{actual_id}] Otwieram SHORTA po {sellEntry}")
                        self.transaction_status = -1
                        self.actual_tp = mainSellTP
                        self.actual_sl = mainSellSL
                        self.actual_entry = sellEntry
            #logika long
            elif self.transaction_status == 1:
                
                if high_price >= self.actual_tp:
                    print(f"✅ [{actual_id}] Zamknięto LONGA na TP!")
                    self.actual_sl = None
                    self.actual_tp = None
                    self.actual_entry = None
                    
                elif low_price <= self.active_sl:
                    print(f"❌ [{actual_id}] Zamknięto LONGA na SL!")
                    self.actual_sl = None
                    self.actual_tp = None
                    self.actual_entry = None
                    
            #logika short
            elif self.transaction_status == -1:
                
                if low_price <= self.actual_tp:
                    print(f"✅ [{actual_id}] Zamknięto SHORTA na TP!")
                    self.actual_sl = None
                    self.actual_tp = None
                    self.actual_entry = None
                    
                elif high_price >= self.actual_sl:
                    print(f"❌ [{actual_id}] Zamknięto SHORTA na SL!")
                    self.actual_sl = None
                    self.actual_tp = None
                    self.actual_entry = None