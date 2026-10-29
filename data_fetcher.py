import asyncio
import struct
import ssl
import pandas as pd
import os
import math
import requests
from datetime import datetime, timedelta
from abc import ABC, abstractmethod
from PySide6.QtCore import QThread, Signal
import webbrowser
from urllib.parse import urlparse, parse_qs
from http.server import BaseHTTPRequestHandler, HTTPServer
from ctrader_open_api.messages.OpenApiCommonMessages_pb2 import ProtoMessage
from ctrader_open_api.messages.OpenApiMessages_pb2 import (
    ProtoOAApplicationAuthReq, ProtoOAApplicationAuthRes,
    ProtoOAAccountAuthReq, ProtoOAAccountAuthRes,
    ProtoOASymbolsListReq, ProtoOASymbolsListRes,
    ProtoOASymbolByIdReq, ProtoOASymbolByIdRes,
    ProtoOAGetTrendbarsReq, ProtoOAGetTrendbarsRes,
    ProtoOAGetAccountListByAccessTokenReq, ProtoOAGetAccountListByAccessTokenRes
)


# Mapowanie Bar Magnifier zgodnie z dokumentacją TradingView
MAGNIFIER_MAP = {
    "5m": "1m",    # TV używa 30S, w API brokera najniższy interwał świecowy to 1m
    "10m": "1m",   # TV: 10 -> 1
    "15m": "2m",   # TV: 15 -> 2
    "30m": "5m",   # TV: 30 -> 5
    "1H": "10m",   # TV: 60 -> 10
    "4H": "30m",   # TV: 240 -> 30
    "1D": "1H"     # TV: 1D -> 60
}

TF_MINUTES = {
    "1m": 1, "2m": 2, "5m": 5, "10m": 10, "15m": 15,
    "30m": 30, "1H": 60, "4H": 240, "1D": 1440
}

def detect_market_close_hours(df: pd.DataFrame, timeframe: str = "1H") -> tuple[int, int]:
    """
    Wylicza bezpośrednio ze świeczek z API:
    - eod_hour: godzinę ostatniej świecy przed codzienną przerwą sesyjną (Pon-Czw),
    - fri_hour: godzinę ostatniej świecy w piątek przed przerwą weekendową.
    """
    if df is None or df.empty or len(df) < 5:
        return 21, 21

    tf_min = TF_MINUTES.get(timeframe, 60)
    idx = df.index.sort_values()
    time_diffs = (idx[1:] - idx[:-1]).total_seconds() / 60.0

    # 1. Piątek: szukamy świecy piątkowej (weekday == 4), po której następuje przerwa weekendowa (>= 6h = 360 min)
    friday_gap_mask = (idx[:-1].weekday == 4) & (time_diffs >= 360)
    friday_last_bars = idx[:-1][friday_gap_mask]
    if len(friday_last_bars) > 0:
        fri_hour = int(pd.Series(friday_last_bars.hour).mode().iloc[0])
    else:
        fri_idx = idx[idx.weekday == 4]
        if len(fri_idx) > 0:
            daily_max_fri = pd.Series(fri_idx).groupby(fri_idx.date).max()
            fri_hour = int(daily_max_fri.dt.hour.mode().iloc[0])
        else:
            fri_hour = 21

    # 2. Dni powszednie (Pon-Czw): szukamy świecy przed codzienną przerwą techniczną (przerwa > 1.5x interwał, min. 45 min)
    min_break = max(tf_min * 1.5, 45)
    weekday_break_mask = (idx[:-1].weekday < 4) & (time_diffs >= min_break) & (time_diffs <= 720)
    weekday_break_bars = idx[:-1][weekday_break_mask]

    if len(weekday_break_bars) > 0:
        eod_hour = int(pd.Series(weekday_break_bars.hour).mode().iloc[0])
    else:
        # Jeśli rynek działa 24h na dobę bez przerwy w ciągu dnia, bierzemy ostatnią świecę doby
        weekday_idx = idx[idx.weekday < 4]
        if len(weekday_idx) > 0:
            daily_max_wd = pd.Series(weekday_idx).groupby(weekday_idx.date).max()
            eod_hour = int(daily_max_wd.dt.hour.mode().iloc[0])
        else:
            eod_hour = fri_hour

    return eod_hour, fri_hour


def attach_intrabar_paths(df_main: pd.DataFrame, df_sub: pd.DataFrame, main_tf: str) -> pd.DataFrame:
    """
    Dokleja do każdej świecy głównej (np. 1H) dokładną ścieżkę ceny z niższego interwału (np. 10m).
    Jeśli dla starszych dat brakuje danych niższego interwału, zostawia None (automatyczny fallback na wyższy interwał).
    """
    df_main = df_main.copy()
    if df_main.empty or df_sub is None or df_sub.empty:
        df_main["Intrabar_Path"] = None
        return df_main

    main_minutes = TF_MINUTES.get(main_tf, 60)
    freq_str = f"{main_minutes}min" if main_minutes < 1440 else "1D"

    df_sub_clean = df_sub.sort_index()
    parent_dates = df_sub_clean.index.floor(freq_str)

    # Szybka wektoryzacja ścieżek OHLC dla każdej mikro-świecy
    opens = df_sub_clean["Open"].to_numpy()
    highs = df_sub_clean["High"].to_numpy()
    lows = df_sub_clean["Low"].to_numpy()
    closes = df_sub_clean["Close"].to_numpy()

    dist_high = abs(highs - opens)
    dist_low = abs(opens - lows)
    high_first = dist_high <= dist_low

    sub_paths = {}
    for i, p_date in enumerate(parent_dates):
        o, h, l, c = float(opens[i]), float(highs[i]), float(lows[i]), float(closes[i])
        pts = [o, h, l, c] if high_first[i] else [o, l, h, c]
        if p_date not in sub_paths:
            sub_paths[p_date] = pts
        else:
            sub_paths[p_date].extend(pts)

    df_main["Intrabar_Path"] = [sub_paths.get(idx, None) for idx in df_main.index]
    matched_count = df_main["Intrabar_Path"].notna().sum()
    print(f"🔍 [Bar Magnifier] Zmapowano precyzyjne mikro-świece dla {matched_count}/{len(df_main)} świec głównych ({main_tf}).")
    return df_main


class BaseInterface(ABC):
    @abstractmethod
    def fetch_candles(self, symbol: str, timeframe: str, days_back: int) -> pd.DataFrame:
        raise NotImplementedError("Wymagane")


class CapitalConnector(BaseInterface):
    def __init__(self, api_key=None, password=None, email=None):
        self.api_key = api_key
        self.email = email
        self.password = password
        self.base_url = "https://api-capital.backend-capital.com"

    def get_data_dir(self):
        """Tworzy ukryty folder dla danych świecowych CSV."""
        if os.name == 'nt':
            base_dir = os.getenv('APPDATA')
        else:
            base_dir = os.path.expanduser('~')
            
        data_dir = os.path.join(base_dir, 'AutorskiBacktester', 'MarketData')
        os.makedirs(data_dir, exist_ok=True)
        return data_dir

    def _fetch_single_tf(self, symbol: str, timeframe: str, days_back: int) -> pd.DataFrame:
        intervals = {
            "1m": {"api": "MINUTE", "per_hour": 60},
            "2m": {"api": "MINUTE", "per_hour": 60},  # Capital nie ma 2m, używamy 1m
            "5m": {"api": "MINUTE_5", "per_hour": 12},
            "10m": {"api": "MINUTE_10", "per_hour": 6},
            "15m": {"api": "MINUTE_15", "per_hour": 4},
            "30m": {"api": "MINUTE_30", "per_hour": 2},
            "1H": {"api": "HOUR", "per_hour": 1},
            "4H": {"api": "HOUR_4", "per_hour": 0.25},
            "1D": {"api": "DAY", "per_hour": 1/24.0}
        }
        
        interval_info = intervals.get(timeframe, intervals["1H"])
        interval_api = interval_info["api"]
        candles_per_hour = interval_info["per_hour"]

        total_required = math.ceil(days_back * 24 * candles_per_hour)
        
        data_dir = self.get_data_dir()
        file_name = os.path.join(data_dir, f"dane_{symbol}_{timeframe}.csv")

        df_local = pd.DataFrame()
        candles_to_fetch = total_required
        
        if os.path.exists(file_name):
            print(f"📂 Znalazłem plik {file_name}. Analizuję dane w buforze...")
            df_local = pd.read_csv(file_name, sep=';', index_col="Date", parse_dates=True)
            df_local.sort_index(inplace=True)
            if not df_local.empty:
                last_date = df_local.index[-1]
                now = pd.Timestamp.now(tz=last_date.tzinfo)
                minutes_diff = (now - last_date).total_seconds() / 60.0
                tf_minutes = TF_MINUTES.get(timeframe, 60)

                if minutes_diff < tf_minutes:
                    print(f"✅ Dane w buforze ({timeframe}) są świeże. Nie pytam API.")
                    return df_local.tail(total_required)
                
                if len(df_local) < (total_required * 0.9):
                    print(f"⚠️ Brakuje głębokości historii ({timeframe}). Pobieram pełną paczkę z API.")
                    candles_to_fetch = total_required
                else:
                    hours_diff = minutes_diff / 60.0
                    missing_candles = int(hours_diff * candles_per_hour) + 2
                    print(f"⚠️ Bufor ({timeframe}) zdezaktualizowany. Dociągam ~{missing_candles} świeczek.")
                    candles_to_fetch = missing_candles

        login_url = self.base_url + "/api/v1/session"
        login_headers = {"X-CAP-API-KEY": self.api_key}
        login_data = {"identifier": self.email, "password": self.password}

        login_response = requests.post(login_url, headers=login_headers, json=login_data)
        
        if login_response.status_code != 200:
            print("❌ Błąd logowania:", login_response.text)
            raise ValueError("Odmowa dostępu do Capital.com.\nSprawdź poprawność adresu Email, Hasła i Klucza API.")

        cst = login_response.headers.get('CST')
        x_sec = login_response.headers.get('X-SECURITY-TOKEN')
        
        prices_url = f"{self.base_url}/api/v1/prices/{symbol}"
        prices_headers = {
            "CST": cst,
            "X-SECURITY-TOKEN": x_sec
        }

        all_candles = []
        point_in_time = None
        
        while len(all_candles) < candles_to_fetch:
            candles_left = candles_to_fetch - len(all_candles)
            rn = min(candles_left, 1000)
            params = {
                "resolution": interval_api,
                "max": rn
            }
            
            if point_in_time:
                params["to"] = point_in_time
            response = requests.get(prices_url, headers=prices_headers, params=params)
                    
            if response.status_code != 200:
                print(f"⚠️ Koniec dostępnej historii API dla {timeframe}:", response.text)
                break
            
            package = response.json().get("prices", [])
            if not package:
                break
            
            all_candles = package + all_candles
            point_in_time = package[0].get("snapshotTime")
            
            if len(package) < rn:
                break
            
        if not all_candles:
            return df_local.tail(total_required) if not df_local.empty else pd.DataFrame()

        processed_data = []
        for c in all_candles:
            raw_date = pd.to_datetime(c["snapshotTime"])
            if raw_date.tzinfo is None:
                utc_date = raw_date.tz_localize("Europe/Warsaw").tz_convert("UTC").tz_localize(None)
            else:
                utc_date = raw_date.tz_convert("UTC").tz_localize(None)

            processed_data.append({
                "Date": utc_date,
                "Open": c["openPrice"]["bid"],
                "High": c["highPrice"]["bid"],
                "Low": c["lowPrice"]["bid"],
                "Close": c["closePrice"]["bid"],
                "Volume": c.get("lastTradedVolume", 0)
            })
                    
        new_df = pd.DataFrame(processed_data)
        new_df.set_index("Date", inplace=True)

        if not df_local.empty: 
            df_final = pd.concat([df_local, new_df])       
        else:
            df_final = new_df

        df_final = df_final[~df_final.index.duplicated(keep='last')]
        df_final.sort_index(inplace=True)
        try:
            df_final.sort_index(ascending=False).to_csv(file_name, sep=";")
        except Exception as e:
            print(f"🚨 OSTRZEŻENIE: Nieoczekiwany błąd zapisu: {e}")
        
        return df_final.tail(total_required)

    def fetch_candles(self, symbol: str, timeframe: str, days_back: int) -> pd.DataFrame:
        df_main = self._fetch_single_tf(symbol, timeframe, days_back)
        if df_main.empty:
            return df_main

        sub_tf = MAGNIFIER_MAP.get(timeframe)
        if sub_tf:
            try:
                print(f"🔍 [Bar Magnifier] Pobieranie precyzyjnego interwału {sub_tf} dla {timeframe}...")
                df_sub = self._fetch_single_tf(symbol, sub_tf, days_back)
                df_main = attach_intrabar_paths(df_main, df_sub, timeframe)
            except Exception as e:
                print(f"⚠️ [Bar Magnifier] Nie udało się pobrać {sub_tf}, używam standardowego {timeframe}: {e}")
                df_main["Intrabar_Path"] = None
        else:
            df_main["Intrabar_Path"] = None

        return df_main

    def get_all_symbols(self) -> list:
        """Pobiera pełną listę symboli z Capital.com za pomocą drzewa nawigacji (Market Navigation)."""
        print("🔄 [Capital] Start eksploracji drzewa marketnavigation...")
        login_url = self.base_url + "/api/v1/session"
        login_headers = {"X-CAP-API-KEY": self.api_key}
        login_data = {"identifier": self.email, "password": self.password}
        
        try:
            login_response = requests.post(login_url, headers=login_headers, json=login_data)
            if login_response.status_code != 200:
                print(f"❌ [Capital Debug] Błąd autoryzacji: {login_response.text}")
                return []
                
            headers = {
                "CST": login_response.headers.get('CST'),
                "X-SECURITY-TOKEN": login_response.headers.get('X-SECURITY-TOKEN')
            }
            
            all_symbols = set()
            nodes_to_visit = [""] # Pusty string pobiera "Główny katalog" z API
            
            # Pętla eksplorująca foldery
            while nodes_to_visit:
                current_node = nodes_to_visit.pop(0)
                url = f"{self.base_url}/api/v1/marketnavigation/{current_node}" if current_node else f"{self.base_url}/api/v1/marketnavigation"
                
                # ODKOMENTUJ tę linię, jeśli chcesz śledzić w konsoli każdy sprawdzany folder
                print(f"🔍 [Capital Debug] Pukam do węzła URL: {url}")
                
                res = requests.get(url, headers=headers)
                if res.status_code == 200:
                    data = res.json()
                    
                    # 1. Dorzucamy podfoldery do kolejki
                    for node in data.get("nodes", []):
                        if "id" in node:
                            nodes_to_visit.append(node["id"])
                            
                    # 2. Zbieramy instrumenty
                    for market in data.get("markets", []):
                        epic = market.get("epic")
                        if epic:
                            all_symbols.add(epic)
                else:
                    print(f"⚠️ [Capital Debug] Odrzucono dostęp do węzła '{current_node}'. Status: {res.status_code}")
                    
            symbols_list = sorted(list(all_symbols))
            print(f"✅ [Capital] Przeskanowano drzewo! Zebrano łącznie: {len(symbols_list)} rynków.")
            return symbols_list
            
        except Exception as e:
            print(f"❌ [Capital Debug] Wystąpił błąd podczas skanowania: {e}")
            return []
    
    def probe_close_hours(self, symbol: str, timeframe: str) -> tuple[int, int]:
        """Pobiera oficjalne godziny sesji bezpośrednio z metadanych rynku Capital.com."""
        import pytz

        # Czysty symbol wpisany przez użytkownika
        api_symbol = symbol.strip().upper()

        login_url = self.base_url + "/api/v1/session"
        login_headers = {"X-CAP-API-KEY": self.api_key}
        login_data = {"identifier": self.email, "password": self.password}
        login_response = requests.post(login_url, headers=login_headers, json=login_data)
        if login_response.status_code != 200:
            raise ValueError("Błąd autoryzacji Capital.com przy pobieraniu godzin.")

        headers = {
            "CST": login_response.headers.get('CST'),
            "X-SECURITY-TOKEN": login_response.headers.get('X-SECURITY-TOKEN')
        }

        # Krok 1: Próba pobrania bezpośrednio
        market_url = f"{self.base_url}/api/v1/markets/{api_symbol}"
        response = requests.get(market_url, headers=headers)

        # Krok 2: Jeśli to np. HK50 (a w Capitalu nazywa się HSI), używamy wyszukiwarki
        if response.status_code != 200:
            search_res = requests.get(f"{self.base_url}/api/v1/markets", headers=headers, params={"searchTerm": symbol.strip()})
            if search_res.status_code == 200:
                markets = search_res.json().get("markets", [])
                if markets:
                    found_epic = markets[0].get("epic")
                    if found_epic:
                        api_symbol = found_epic
                        response = requests.get(f"{self.base_url}/api/v1/markets/{api_symbol}", headers=headers)

        if response.status_code != 200:
            raise ValueError(f"Nie znaleziono danych rynku dla '{symbol}'.")

        instrument_data = response.json().get("instrument", {})
        opening_hours = instrument_data.get("openingHours", {})
        if not opening_hours:
            raise ValueError(f"Broker nie zwrócił tabeli openingHours dla '{symbol}'.")

        # Parsing strefy i interwałów
        zone_str = opening_hours.get("zone", "UTC") or "UTC"
        try:
            market_tz = pytz.timezone(zone_str)
        except Exception:
            market_tz = pytz.UTC

        now_base = datetime.now(market_tz)

        def slot_end_to_utc_hour(slot_str: str) -> tuple[int, int]:
            end_part = slot_str.split("-")[-1].strip()
            h, m = map(int, end_part.split(":")[:2])
            if h == 24: h, m = 0, 0
            dt_local = now_base.replace(hour=h, minute=m, second=0, microsecond=0)
            dt_utc = dt_local.astimezone(pytz.UTC)
            return dt_utc.hour, dt_utc.minute

        def parse_day_close(day_intervals: list, is_friday: bool) -> int:
            if not day_intervals: return 20 if is_friday else 0
            # Sprawdzamy końcówkę ostatniej sesji danego dnia
            eh, em = slot_end_to_utc_hour(day_intervals[-1])
            if eh == 0 and em == 0: return 0
            return eh if em > 0 else (eh - 1 if eh > 0 else 0)

        wd_slots = opening_hours.get("wed") or opening_hours.get("tue") or opening_hours.get("mon") or []
        fri_slots = opening_hours.get("fri") or []

        return parse_day_close(wd_slots, is_friday=False), parse_day_close(fri_slots, is_friday=True)




class CTraderConnector(BaseInterface):
    def __init__(self, client_id: str, client_secret: str, account_id: str, access_token: str, is_live: bool = False):
        self.client_id = client_id
        self.client_secret = client_secret
        self.account_id = int(account_id)
        self.access_token = access_token
        self.is_live = is_live
        
        # Pełna tabela interwałów ProtoOATrendbarPeriod w cTraderze
        self.trendbar_periods = {
            "1m": 1,
            "2m": 2,
            "3m": 3,
            "4m": 4,
            "5m": 5,    
            "10m": 6,   
            "15m": 7,   
            "30m": 8,   
            "1H": 9,    
            "4H": 10,   
            "1D": 12    
        }

    async def _resolve_account_id(self, writer, reader) -> int:
        """Pobiera listę kont powiązanych z tokenem i znajduje właściwe AccountId"""
        try:
            req = ProtoOAGetAccountListByAccessTokenReq(accessToken=self.access_token)
            await self._send_msg(writer, 2149, req)
            res = await self._read_msg(reader, 2150, ProtoOAGetAccountListByAccessTokenRes)
            
            for acc in res.ctidTraderAccount:
                if str(acc.ctidTraderAccountId) == str(self.account_id) or str(getattr(acc, 'traderLogin', '')) == str(self.account_id):
                    print(f"✅ [cTrader] Automatycznie zmapowano: Login {self.account_id} -> AccountId {acc.ctidTraderAccountId}")
                    return acc.ctidTraderAccountId
            
            return self.account_id
        except Exception as e:
            print(f"⚠️ Nie udało się automatycznie zmapować konta: {e}")
            return self.account_id

    def get_data_dir(self):
        if os.name == 'nt':
            base_dir = os.getenv('APPDATA')
        else:
            base_dir = os.path.expanduser('~')
        data_dir = os.path.join(base_dir, 'AutorskiBacktester', 'MarketData')
        os.makedirs(data_dir, exist_ok=True)
        return data_dir

    async def _send_msg(self, writer, payload_type, message):
        proto_msg = ProtoMessage()
        proto_msg.payloadType = payload_type
        proto_msg.payload = message.SerializeToString()
        data = proto_msg.SerializeToString()
        
        writer.write(struct.pack('>I', len(data)) + data)
        await writer.drain()

    async def _read_msg(self, reader, expected_payload_type, response_class):
        while True:
            length_bytes = await reader.readexactly(4)
            length = struct.unpack('>I', length_bytes)[0]
            data = await reader.readexactly(length)
            
            proto_msg = ProtoMessage()
            proto_msg.ParseFromString(data)
            
            if proto_msg.payloadType in (50, 2142): 
                raise ValueError("Odmowa dostępu! Sprawdź poprawność kluczy cTrader API.")
                
            if proto_msg.payloadType == expected_payload_type:
                res = response_class()
                res.ParseFromString(proto_msg.payload)
                return res

    def fetch_candles(self, symbol: str, timeframe: str, days_back: int) -> pd.DataFrame:
        """Synchroniczna funkcja spinająca pobieranie interwału głównego oraz Bar Magnifiera"""
        return asyncio.run(self._fetch_async(symbol, timeframe, days_back))

    def _prepare_buffer_plan(self, symbol: str, timeframe: str, days_back: int):
        """Sprawdza lokalny bufor CSV i ustala zakres brakujących danych do dociągnięcia z cTradera."""
        intervals_info = {
            "1m": {"per_hour": 60, "minutes": 1},
            "2m": {"per_hour": 30, "minutes": 2},
            "5m": {"per_hour": 12, "minutes": 5},
            "10m": {"per_hour": 6, "minutes": 10},
            "15m": {"per_hour": 4, "minutes": 15},
            "30m": {"per_hour": 2, "minutes": 30},
            "1H": {"per_hour": 1, "minutes": 60},
            "4H": {"per_hour": 0.25, "minutes": 240},
            "1D": {"per_hour": 1/24.0, "minutes": 1440}
        }
        interval_data = intervals_info.get(timeframe, intervals_info["1H"])
        tf_minutes = interval_data["minutes"]
        candles_per_hour = interval_data["per_hour"]
        total_required = math.ceil(days_back * 24 * candles_per_hour)

        data_dir = self.get_data_dir()
        file_name = os.path.join(data_dir, f"dane_ctrader_{symbol}_{timeframe}.csv")

        df_local = pd.DataFrame()
        now_ts = int(datetime.now().timestamp() * 1000)
        start_ts = int((datetime.now() - timedelta(days=days_back)).timestamp() * 1000)

        fetch_from_ts = start_ts
        fetch_to_ts = now_ts
        needs_api = True

        if os.path.exists(file_name):
            print(f"📂 [cTrader] Znalazłem plik {file_name}. Analizuję dane w buforze...")
            df_local = pd.read_csv(file_name, sep=';', index_col="Date", parse_dates=True)
            df_local.sort_index(inplace=True)
            
            if not df_local.empty:
                last_date = df_local.index[-1]
                first_date = df_local.index[0]
                now_dt = pd.Timestamp.now(tz=last_date.tzinfo)
                minutes_diff = (now_dt - last_date).total_seconds() / 60.0
                days_covered = (last_date - first_date).total_seconds() / 86400.0
                
                # Sprawdzamy czy bufor pokrywa żądaną liczbę dni (lub przynajmniej ~85% ze względu na weekendy/limity brokera)
                has_enough_history = (len(df_local) >= total_required * 0.85) or (days_covered >= days_back * 0.85)

                if minutes_diff < tf_minutes and has_enough_history:
                    print(f"✅ [cTrader] Dane w buforze ({timeframe}) są w 100% świeże. Nie pytam API.")
                    needs_api = False
                elif not has_enough_history:
                    print(f"⚠️ [cTrader] Brakuje głębokości historii ({timeframe}). Pobieram pełną dostępną paczkę z API.")
                else:
                    print(f"⚠️ [cTrader] Bufor ({timeframe}) zdezaktualizowany. Dociągam brakujące świeczki z API...")
                    fetch_from_ts = int((last_date - timedelta(minutes=tf_minutes * 2)).timestamp() * 1000)

        return {
            "timeframe": timeframe,
            "file_name": file_name,
            "df_local": df_local,
            "fetch_from_ts": fetch_from_ts,
            "fetch_to_ts": fetch_to_ts,
            "total_required": total_required,
            "needs_api": needs_api
        }

    async def _download_tf_over_socket(self, reader, writer, symbol_id: int, plan: dict) -> pd.DataFrame:
        """Pobiera brakujące świece dla danego interwału przez otwarte połączenie cTrader i aktualizuje plik CSV."""
        if not plan["needs_api"]:
            return plan["df_local"].tail(plan["total_required"])

        timeframe = plan["timeframe"]
        period = self.trendbar_periods.get(timeframe, 9)
        current_to_ts = plan["fetch_to_ts"]
        fetch_from_ts = plan["fetch_from_ts"]
        candles_data = []

        while current_to_ts > fetch_from_ts:
            bars_req = ProtoOAGetTrendbarsReq(
                ctidTraderAccountId=self.account_id,
                fromTimestamp=fetch_from_ts,
                toTimestamp=current_to_ts,
                period=period,
                symbolId=symbol_id
            )
            await self._send_msg(writer, 2137, bars_req)
            bars_res = await self._read_msg(reader, 2138, ProtoOAGetTrendbarsRes)
            
            if not bars_res.trendbar:
                print(f"ℹ️ [cTrader] Dotarto do końca historii u brokera dla interwału {timeframe}.")
                break
            
            batch_data = []
            for bar in bars_res.trendbar:
                bar_time = datetime.utcfromtimestamp(bar.utcTimestampInMinutes * 60)
                divisor = 100000.0 
                low = bar.low / divisor
                
                batch_data.append({
                    "Date": bar_time,
                    "Open": low + (bar.deltaOpen / divisor),
                    "High": low + (bar.deltaHigh / divisor),
                    "Low": low,
                    "Close": low + (bar.deltaClose / divisor),
                    "Volume": bar.volume
                })
            
            candles_data.extend(batch_data)
            
            oldest_bar_ts = bars_res.trendbar[0].utcTimestampInMinutes * 60 * 1000
            if oldest_bar_ts >= current_to_ts:
                break
                
            current_to_ts = oldest_bar_ts - 1
            await asyncio.sleep(0.08)

        df_local = plan["df_local"]
        if not candles_data and df_local.empty:
            return pd.DataFrame()
            
        new_df = pd.DataFrame(candles_data) if candles_data else pd.DataFrame()
        
        if not new_df.empty:
            new_df.set_index("Date", inplace=True)
            df_final = pd.concat([df_local, new_df]) if not df_local.empty else new_df
            df_final = df_final[~df_final.index.duplicated(keep='last')]
            df_final.sort_index(inplace=True)
            
            try:
                df_final.sort_index(ascending=False).to_csv(plan["file_name"], sep=";")
                print(f"💾 [cTrader] Zapisano bufor na dysku: {plan['file_name']} (wierszy: {len(df_final)})")
            except Exception as e:
                print(f"🚨 OSTRZEŻENIE: Nieoczekiwany błąd zapisu do pliku: {e}")
                
            return df_final.tail(plan["total_required"])
        else:
            return df_local.tail(plan["total_required"])

    async def _fetch_async(self, symbol: str, timeframe: str, days_back: int) -> pd.DataFrame:
        print(f"🔄 [cTrader] Inicjalizacja pobierania danych dla {symbol} ({timeframe} + Bar Magnifier)...")
        
        main_plan = self._prepare_buffer_plan(symbol, timeframe, days_back)
        sub_tf = MAGNIFIER_MAP.get(timeframe)
        sub_plan = self._prepare_buffer_plan(symbol, sub_tf, days_back) if sub_tf else None

        # Jeśli oba bufory (główny i podrzędny) są świeże na dysku, w ogóle nie łączymy się z API!
        if not main_plan["needs_api"] and (sub_plan is None or not sub_plan["needs_api"]):
            df_main = main_plan["df_local"].tail(main_plan["total_required"])
            df_sub = sub_plan["df_local"].tail(sub_plan["total_required"]) if sub_plan else None
            return attach_intrabar_paths(df_main, df_sub, timeframe)

        context = ssl.create_default_context()
        host = 'live.ctraderapi.com' if self.is_live else 'demo.ctraderapi.com'
        reader, writer = await asyncio.open_connection(host, 5035, ssl=context)
        
        try:
            app_req = ProtoOAApplicationAuthReq(clientId=self.client_id, clientSecret=self.client_secret)
            await self._send_msg(writer, 2100, app_req)
            await self._read_msg(reader, 2101, ProtoOAApplicationAuthRes)

            self.account_id = await self._resolve_account_id(writer, reader)
            
            acc_req = ProtoOAAccountAuthReq(ctidTraderAccountId=self.account_id, accessToken=self.access_token)
            await self._send_msg(writer, 2102, acc_req)
            await self._read_msg(reader, 2103, ProtoOAAccountAuthRes)
            
            sym_req = ProtoOASymbolsListReq(ctidTraderAccountId=self.account_id)
            await self._send_msg(writer, 2114, sym_req)
            sym_res = await self._read_msg(reader, 2115, ProtoOASymbolsListRes)
            
            symbol_id = None
            for sym in sym_res.symbol:
                if sym.symbolName.upper() == symbol.upper():
                    symbol_id = sym.symbolId
                    break
                    
            if symbol_id is None:
                raise ValueError(f"Nie znaleziono symbolu '{symbol}'. Zobacz czarne okno konsoli!")

            # 1. Pobieramy główny interwał (np. 1H)
            df_main = await self._download_tf_over_socket(reader, writer, symbol_id, main_plan)
            
            # 2. Niejawnie pobieramy niższy interwał dla Bar Magnifiera (np. 10m) na tym samym połączeniu
            df_sub = None
            if sub_plan is not None and not df_main.empty:
                try:
                    print(f"🔍 [Bar Magnifier] Pobieranie podrzędnego interwału {sub_tf} dla {timeframe}...")
                    df_sub = await self._download_tf_over_socket(reader, writer, symbol_id, sub_plan)
                except Exception as e:
                    print(f"⚠️ [Bar Magnifier] Błąd pobierania {sub_tf}, przechodzę na wyższy interwał {timeframe}: {e}")
                    df_sub = None
                
        finally:
            writer.close()
            await writer.wait_closed()

        if df_main.empty:
            print("⚠️ [cTrader] Brak danych (Giełda mogła być zamknięta w tym okresie).")
            return pd.DataFrame()

        return attach_intrabar_paths(df_main, df_sub, timeframe)

    def get_all_symbols(self) -> list:
        """Pobiera pełną listę symboli z serwera dla Autocomplete"""
        return asyncio.run(self._get_symbols_async())

    async def _get_symbols_async(self) -> list:
        print("🔄 [cTrader] Pobieranie listy symboli dla podpowiedzi...")
        context = ssl.create_default_context()
        host = 'live.ctraderapi.com' if self.is_live else 'demo.ctraderapi.com'
        reader, writer = await asyncio.open_connection(host, 5035, ssl=context)
        
        try:
            app_req = ProtoOAApplicationAuthReq(clientId=self.client_id, clientSecret=self.client_secret)
            await self._send_msg(writer, 2100, app_req)
            await self._read_msg(reader, 2101, ProtoOAApplicationAuthRes)

            self.account_id = await self._resolve_account_id(writer, reader)
            
            acc_req = ProtoOAAccountAuthReq(ctidTraderAccountId=self.account_id, accessToken=self.access_token)
            await self._send_msg(writer, 2102, acc_req)
            await self._read_msg(reader, 2103, ProtoOAAccountAuthRes)
            
            sym_req = ProtoOASymbolsListReq(ctidTraderAccountId=self.account_id)
            await self._send_msg(writer, 2114, sym_req)
            sym_res = await self._read_msg(reader, 2115, ProtoOASymbolsListRes)
            
            return sorted([sym.symbolName for sym in sym_res.symbol])
        except Exception as e:
            print(f"❌ Błąd pobierania symboli: {e}")
            return []
        finally:
            writer.close()
            await writer.wait_closed()

    def probe_close_hours(self, symbol: str, timeframe: str) -> tuple[int, int]:
        """Pobiera w jednym szybkim zapytaniu z cTradera ostatnie 7 dni (dni powszednie + piątek) i wylicza godziny zamknięcia."""
        return asyncio.run(self._probe_close_hours_async(symbol, timeframe))

    async def _probe_close_hours_async(self, symbol: str, timeframe: str) -> tuple[int, int]:
        """Pobiera twardy harmonogram sesji (schedule) z metadanych cTradera (ProtoOASymbolByIdReq)."""
        import pytz
        context = ssl.create_default_context()
        host = 'live.ctraderapi.com' if self.is_live else 'demo.ctraderapi.com'
        reader, writer = await asyncio.open_connection(host, 5035, ssl=context)

        try:
            app_req = ProtoOAApplicationAuthReq(clientId=self.client_id, clientSecret=self.client_secret)
            await self._send_msg(writer, 2100, app_req)
            await self._read_msg(reader, 2101, ProtoOAApplicationAuthRes)

            self.account_id = await self._resolve_account_id(writer, reader)

            acc_req = ProtoOAAccountAuthReq(ctidTraderAccountId=self.account_id, accessToken=self.access_token)
            await self._send_msg(writer, 2102, acc_req)
            await self._read_msg(reader, 2103, ProtoOAAccountAuthRes)

            sym_req = ProtoOASymbolsListReq(ctidTraderAccountId=self.account_id)
            await self._send_msg(writer, 2114, sym_req)
            sym_res = await self._read_msg(reader, 2115, ProtoOASymbolsListRes)

            symbol_id = None
            for sym in sym_res.symbol:
                if sym.symbolName.upper() == symbol.strip().upper():
                    symbol_id = sym.symbolId
                    break

            if symbol_id is None:
                raise ValueError(f"Nie znaleziono symbolu '{symbol}' u brokera cTrader.")

            # Strzał po pełną specyfikację symbolu i harmonogram sesji
            full_sym_req = ProtoOASymbolByIdReq(ctidTraderAccountId=self.account_id, symbolId=[symbol_id])
            await self._send_msg(writer, 2116, full_sym_req)
            full_sym_res = await self._read_msg(reader, 2117, ProtoOASymbolByIdRes)

            if full_sym_res.symbol and len(full_sym_res.symbol[0].schedule) > 0:
                sym_entity = full_sym_res.symbol[0]
                tz_name = getattr(sym_entity, "scheduleTimeZone", "UTC") or "UTC"
                try:
                    sched_tz = pytz.timezone(tz_name)
                except Exception:
                    sched_tz = pytz.UTC

                now_local = datetime.now(sched_tz)
                days_since_sunday = (now_local.weekday() + 1) % 7
                sunday_naive = (now_local - timedelta(days=days_since_sunday)).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
                sunday_00 = sched_tz.localize(sunday_naive)

                utc_intervals = []
                for iv in sym_entity.schedule:
                    s_local = sched_tz.normalize(sunday_00 + timedelta(seconds=iv.startSecond))
                    e_local = sched_tz.normalize(sunday_00 + timedelta(seconds=iv.endSecond))
                    utc_intervals.append((s_local.astimezone(pytz.UTC), e_local.astimezone(pytz.UTC)))

                # W piątek szukamy końca ostatniego interwału handlowego
                fri_ends = [e for (_, e) in utc_intervals if e.weekday() == 4]
                if fri_ends:
                    last_fri_end = max(fri_ends)
                    fri_h = last_fri_end.hour if last_fri_end.minute > 0 else (last_fri_end.hour - 1 if last_fri_end.hour > 0 else 0)
                else:
                    fri_h = 0

                # W dzień powszedni sprawdzamy, czy pokrywa północ (0)
                covers_midnight = any(
                    (s.weekday() < 4 and e.weekday() > s.weekday() and not (e.hour == 0 and e.minute == 0))
                    or (e.weekday() <= 4 and e.hour == 0 and e.minute == 0)
                    for (s, e) in utc_intervals
                )
                if covers_midnight:
                    eod_h = 0
                else:
                    wd_ends = [e for (_, e) in utc_intervals if e.weekday() < 4]
                    if wd_ends:
                        last_wd_end = max(wd_ends, key=lambda dt: (dt.hour, dt.minute))
                        eod_h = last_wd_end.hour if last_wd_end.minute > 0 else (last_wd_end.hour - 1 if last_wd_end.hour > 0 else 0)
                    else:
                        eod_h = 0

                return eod_h, fri_h

            raise ValueError(f"Brak przypisanego harmonogramu sesji dla '{symbol}'.")
        finally:
            writer.close()
            await writer.wait_closed()

class OAuthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        query = parse_qs(urlparse(self.path).query)
        if 'code' in query:
            self.server.auth_code = query['code'][0]
            self.send_response(200)
            self.send_header('Content-type', 'text/html')
            self.end_headers()
            html = """
            <html>
            <body style="background-color:#121215; color:#00e676; display:flex; justify-content:center; align-items:center; height:100vh; font-family:sans-serif;">
                <div style="text-align:center;">
                    <h1> Sukces! Autoryzacja zakonczona.</h1>
                </div>
            </body>
            </html>
            """
            self.wfile.write(html.encode('utf-8'))
        else:
            self.send_response(400)
            self.end_headers()

class OAuthWorker(QThread):
    token_received = Signal(str)
    error_occurred = Signal(str)

    def __init__(self, client_id, client_secret):
        super().__init__()
        self.client_id = client_id
        self.client_secret = client_secret

    def run(self):
        try:
            server = HTTPServer(('localhost', 8080), OAuthHandler)
            auth_url = f"https://openapi.ctrader.com/apps/auth?client_id={self.client_id}&redirect_uri=http://localhost:8080/&scope=trading"
            webbrowser.open(auth_url)
            
            server.handle_request()
            code = getattr(server, 'auth_code', None)
            server.server_close()
            
            if not code:
                raise ValueError("Nie otrzymano kodu autoryzacji.")
                
            token_url = "https://openapi.ctrader.com/oauth/v2/token"
            data = {
                "grant_type": "authorization_code",
                "code": code,
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "redirect_uri": "http://localhost:8080/"
            }
            resp = requests.post(token_url, data=data).json()
            
            if "accessToken" in resp:
                self.token_received.emit(resp["accessToken"])
            else:
                self.error_occurred.emit(str(resp))
                
        except Exception as e:
            self.error_occurred.emit(str(e))

class CloseHoursProbeWorker(QThread):
    hours_detected = Signal(int, int)
    probe_failed = Signal(str)

    def __init__(self, connector, symbol: str, timeframe: str):
        super().__init__()
        self.connector = connector
        self.symbol = symbol
        self.timeframe = timeframe

    def run(self):
        try:
            eod_h, fri_h = self.connector.probe_close_hours(self.symbol, self.timeframe)
            self.hours_detected.emit(eod_h, fri_h)
        except Exception as e:
            self.probe_failed.emit(str(e))