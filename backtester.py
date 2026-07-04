class Backtester:
    def __init__(self, df_candles, settings:dict):
        self.df = df_candles.copy() #zbior naszych swieczek         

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
        self.tp = float(settings['take_profit']) #take profit
        self.sl = float(settings['stop_loss']) #stop loss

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
        self.df['Channel_Top'] = None
        self.df['Channel_Bottom'] = None

        is_filtered = (self.df.index.hour == self.start_hour) & (self.df.index.minute == self.start_minute)
        
        if self.use_body and float(self.df["Open"]) > float(self.df["Close"]):
            channel_top = self.df["Open"].rolling(window=self.candle_count).max().shift(1)
            channel_bottom = self.df["Close"].rolling(window=self.candle_count).min().shift(1)
        elif self.use_body and float(self.df["Open"]) < float(self.df["Close"]):
            channel_top = self.df["Close"].rolling(window=self.candle_count).max().shift(1)
            channel_bottom = self.df["Open"].rolling(window=self.candle_count).min().shift(1)
        else:
            channel_top = self.df["High"].rolling(window=self.candle_count).max().shift(1)
            channel_bottom = self.df["Low"].rolling(window=self.candle_count).min().shift(1)
        self.df.loc[is_filtered, 'Channel_Top'] = channel_top
        self.df.loc[is_filtered, 'Channel_Bottom'] = channel_bottom
    

        for row in self.df.itertuples():
            actual_id = row.Index
            open_price = row.Open
            close_price = row.Close
            high_price = row.High
            low_price = row.Low

            channel_top = row.Channel_Top
            channel_bottom = row.Channel_Bottom