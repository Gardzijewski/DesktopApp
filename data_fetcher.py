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
import requests
from urllib.parse import urlparse, parse_qs
from http.server import BaseHTTPRequestHandler, HTTPServer

class BaseInterface(ABC):
    @abstractmethod
    def fetch_candles(self,symbol:str,timeframe:str,days_back:int) -> pd.DataFrame:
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

    def fetch_candles(self,symbol:str,timeframe:str,days_back:int) -> pd.DataFrame:
        intervals = {
            "5m": {"api":"MINUTE_5", "per_hour": 12},
            "10m": {"api":"MINUTE_10", "per_hour": 6},
            "15m": {"api":"MINUTE_15", "per_hour": 4},
            "30m": {"api":"MINUTE_30", "per_hour": 2},
            "1H": {"api":"HOUR", "per_hour": 1},
            "4H": {"api":"HOUR_4", "per_hour": 0.25},
            "1D": {"api":"DAY", "per_hour": 1/24.0}
        }
        
        interval_info = intervals.get(timeframe, intervals["1H"])
        interval_api = interval_info["api"]
        candles_per_hour = interval_info["per_hour"]

        total_required = math.ceil(days_back * 24 * candles_per_hour)
        
        # --- PANCERNA ZMIANA ŚCIEŻKI DO PLIKU CSV ---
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
                
                # Różnica czasu w minutach
                minutes_diff = (now - last_date).total_seconds() / 60.0
                
                # Wyciągamy czas trwania interwału z Twojego stringa (np. "15m" -> 15)
                tf_minutes = {"5m": 5, "10m": 10,"15m": 15, "30m": 30, "1H": 60, "4H": 240, "1D": 1440}.get(timeframe, 60)

                # ==========================================
                # TARCZA: Jeśli od ostatniej świeczki minęło mniej minut 
                # niż trwa interwał, kategorycznie zabraniamy pobierania.
                # ==========================================
                if minutes_diff < tf_minutes:
                    print(f"✅ Dane w buforze są świeże (ostatnia świeca: {last_date.strftime('%H:%M')}). Nie pytam API.")
                    return df_local.tail(total_required)
                
                # Jeśli plik jest przestarzały (np. odpalasz bota następnego dnia)
                if len(df_local) < (total_required * 0.9): # Zostawiamy 10% marginesu na weekendy/braki danych
                    print(f"⚠️ Brakuje głębokości historii ({len(df_local)}). Pobieram pełną paczkę z API.")
                    candles_to_fetch = total_required
                else:
                    # Dociągamy tylko brakujące świeczki
                    hours_diff = minutes_diff / 60.0
                    missing_candles = int(hours_diff * candles_per_hour) + 2
                    print(f"⚠️ Bufor zdezaktualizowany. Dociągam ostatnie ~{missing_candles} świeczek.")
                    candles_to_fetch = missing_candles
        else:
            print(f"brakuje siwec")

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
            "CST" : cst,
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
                print("❌ Błąd pobierania cen:", response.text)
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
            df_final = pd.concat([df_local,new_df])       
        else:
            df_final = new_df

        df_final = df_final[~df_final.index.duplicated(keep='last')]
        df_final.sort_index(inplace=True)
        try:
            df_final.sort_index(ascending=False).to_csv(file_name, sep=";")
            print(f"💾 Zapisano historię na dysku: {file_name} (Od najnowszych do najstarszych)")
        except PermissionError:
            print(f"🚨 OSTRZEŻENIE: Plik {file_name} jest otwarty w innym programie (np. Excel)!")
        except Exception as e:
            print(f"🚨 OSTRZEŻENIE: Nieoczekiwany błąd zapisu: {e}")
        
        return df_final.tail(total_required)



from ctrader_open_api.messages.OpenApiCommonMessages_pb2 import ProtoMessage
from ctrader_open_api.messages.OpenApiMessages_pb2 import (
    ProtoOAApplicationAuthReq, ProtoOAApplicationAuthRes,
    ProtoOAAccountAuthReq, ProtoOAAccountAuthRes,
    ProtoOASymbolsListReq, ProtoOASymbolsListRes,
    ProtoOAGetTrendbarsReq, ProtoOAGetTrendbarsRes,
    ProtoOAGetAccountListByAccessTokenReq, ProtoOAGetAccountListByAccessTokenRes
)

class CTraderConnector(BaseInterface):
    def __init__(self, client_id: str, client_secret: str, account_id: str, access_token: str, is_live: bool = False):
        self.client_id = client_id
        self.client_secret = client_secret
        self.account_id = int(account_id)
        self.access_token = access_token
        self.is_live = is_live
        
        self.trendbar_periods = {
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
            # Prawidłowe zapytanie do serwera po tokenie (Payload 2149)
            req = ProtoOAGetAccountListByAccessTokenReq(accessToken=self.access_token)
            await self._send_msg(writer, 2149, req)
            
            # Odpowiedź od serwera (Payload 2150)
            res = await self._read_msg(reader, 2150, ProtoOAGetAccountListByAccessTokenRes)
            
            # Przeszukujemy konta przypisane do tokena
            for acc in res.ctidTraderAccount:
                # acc.traderLogin to właśnie numer z panelu IC Trading (np. 10112672)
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
                raise ValueError(f"Odmowa dostępu! Sprawdź poprawność kluczy cTrader API.")
                
            if proto_msg.payloadType == expected_payload_type:
                res = response_class()
                res.ParseFromString(proto_msg.payload)
                return res

    def fetch_candles(self, symbol: str, timeframe: str, days_back: int) -> pd.DataFrame:
        """Synchroniczna funkcja spinająca to dla naszego bota"""
        return asyncio.run(self._fetch_async(symbol, timeframe, days_back))

    async def _fetch_async(self, symbol: str, timeframe: str, days_back: int) -> pd.DataFrame:
        print(f"🔄 [cTrader] Inicjalizacja pobierania danych dla {symbol} ({timeframe})...")
        
        # ==========================================
        # 1. PARAMETRY BUFORA I CZASU
        # ==========================================
        intervals_info = {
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
        # Prefix ctrader_ żeby pliki giełd nie kłóciły się ze sobą
        file_name = os.path.join(data_dir, f"dane_ctrader_{symbol}_{timeframe}.csv")

        df_local = pd.DataFrame()
        
        # Daty docelowe (w milisekundach dla cTradera)
        now_ts = int(datetime.now().timestamp() * 1000)
        start_ts = int((datetime.now() - timedelta(days=days_back)).timestamp() * 1000)

        fetch_from_ts = start_ts
        fetch_to_ts = now_ts

        # ==========================================
        # 2. LOGIKA INTELIGENTNEGO BUFORA CSV
        # ==========================================
        if os.path.exists(file_name):
            print(f"📂 [cTrader] Znalazłem plik {file_name}. Analizuję dane w buforze...")
            df_local = pd.read_csv(file_name, sep=';', index_col="Date", parse_dates=True)
            df_local.sort_index(inplace=True)
            
            if not df_local.empty:
                last_date = df_local.index[-1]
                now_dt = pd.Timestamp.now(tz=last_date.tzinfo)
                minutes_diff = (now_dt - last_date).total_seconds() / 60.0
                
                # Jeśli ostatnia świeca jest młodsza niż czas trwania interwału
                if minutes_diff < tf_minutes:
                    print(f"✅ [cTrader] Dane w buforze są w 100% świeże. Nie pytam API.")
                    return df_local.tail(total_required)
                
                if len(df_local) < (total_required * 0.9):
                    print(f"⚠️ [cTrader] Brakuje głębokości historii (Zmieniono okres?). Pobieram pełną paczkę z API.")
                else:
                    print(f"⚠️ [cTrader] Bufor zdezaktualizowany. Dociągam brakujące świeczki API...")
                    # Zakładka bezpieczeństwa: dociągamy od 2 interwałów wstecz, potem usuniemy duplikaty
                    fetch_from_ts = int((last_date - timedelta(minutes=tf_minutes * 2)).timestamp() * 1000)

        candles_data = []

        # ==========================================
        # 3. POŁĄCZENIE I AUTORYZACJA
        # ==========================================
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

            period = self.trendbar_periods.get(timeframe, 9) 
            
            # ==========================================
            # 4. PAGINACJA (BEZPIECZNA PĘTLA POBIERANIA)
            # ==========================================
            current_to_ts = fetch_to_ts
            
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
                    break # Dotarliśmy do końca danych u brokera dla tego przedziału
                
                batch_data = []
                for bar in bars_res.trendbar:
                    # Zamieniamy czas cTradera na standardowego Pandy-owego UTC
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
                
                # Zabezpieczenie paginacji: bierzemy NAJSTARSZĄ świeczkę z tej paczki jako nowy limit górny
                oldest_bar_ts = bars_res.trendbar[0].utcTimestampInMinutes * 60 * 1000
                if oldest_bar_ts >= current_to_ts:
                    break # Zabezpieczenie przed nieskończoną pętlą
                    
                current_to_ts = oldest_bar_ts - 1 # Przesuwamy okienko w tył
                await asyncio.sleep(0.1) # Lekki oddech dla serwera API (anty-ban)
                
        finally:
            writer.close()
            await writer.wait_closed()

        # ==========================================
        # 5. ŁĄCZENIE I ZAPISYWANIE
        # ==========================================
        if not candles_data and df_local.empty:
            print("⚠️ [cTrader] Brak danych (Giełda mogła być zamknięta w tym okresie).")
            return pd.DataFrame()
            
        new_df = pd.DataFrame(candles_data) if candles_data else pd.DataFrame()
        
        if not new_df.empty:
            new_df.set_index("Date", inplace=True)
            
            # Sklejamy bufor z nowymi danymi
            if not df_local.empty:
                df_final = pd.concat([df_local, new_df])
            else:
                df_final = new_df
                
            # Wyrzucamy duplikaty z miejsca "sklejenia" i sortujemy chronologicznie
            df_final = df_final[~df_final.index.duplicated(keep='last')]
            df_final.sort_index(inplace=True)
            
            try:
                df_final.sort_index(ascending=False).to_csv(file_name, sep=";")
                print(f"💾 [cTrader] Pomyślnie nadpisano bufor na dysku: {file_name}")
            except Exception as e:
                print(f"🚨 OSTRZEŻENIE: Nieoczekiwany błąd zapisu do pliku: {e}")
                
            return df_final.tail(total_required)
        else:
            return df_local.tail(total_required)

    def get_all_symbols(self) -> list:
        """Pobiera pełną listę symboli z serwera dla Autocomplete"""
        return asyncio.run(self._get_symbols_async())

    async def _get_symbols_async(self) -> list:
        print("🔄 [cTrader] Pobieranie listy symboli dla podpowiedzi...")
        import ssl
        context = ssl.create_default_context()
        host = 'live.ctraderapi.com' if self.is_live else 'demo.ctraderapi.com'
        reader, writer = await asyncio.open_connection('demo.ctraderapi.com', 5035, ssl=context)
        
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

class OAuthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        query = parse_qs(urlparse(self.path).query)
        if 'code' in query:
            self.server.auth_code = query['code'][0]
            # Wysyłamy ładny komunikat do przeglądarki szefa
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
            # 1. Startujemy ukryty mini-serwer na porcie 8080
            server = HTTPServer(('localhost', 8080), OAuthHandler)
            
            # 2. Otwieramy szefowi przeglądarkę
            auth_url = f"https://openapi.ctrader.com/apps/auth?client_id={self.client_id}&redirect_uri=http://localhost:8080/&scope=trading"
            webbrowser.open(auth_url)
            
            # 3. Czekamy na DOKŁADNIE JEDNĄ odpowiedź od przeglądarki
            server.handle_request()
            code = getattr(server, 'auth_code', None)
            server.server_close() # Zamykamy serwer od razu
            
            if not code:
                raise ValueError("Nie otrzymano kodu autoryzacji.")
                
            # 4. Wymieniamy kod na Token (w tle)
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