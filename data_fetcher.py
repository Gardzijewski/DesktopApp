import pandas as pd
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
import requests
import os
import math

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