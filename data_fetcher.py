import pandas as pd
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
import requests
import os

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
        

    def fetch_candles(self,symbol:str,timeframe:str,days_back:int) -> pd.DataFrame:
        intervals = {
            "15m": "MINUTE_15",
            "30m": "MINUTE_30",
            "1H": "HOUR",
            "4H": "HOUR_4",
            "1D": "DAY"
        }
        
        interval_timeframe = intervals.get(timeframe, "HOUR")
        
        one_day = 24
        
        if timeframe == "1H":
            candles_countity = days_back * one_day
        elif timeframe in ["15m","30m"]:
            multiplier = 4 if timeframe == "15m" else 2
            candles_countity = days_back * multiplier * one_day
        elif timeframe == "4H":
            candles_countity = days_back * 6
        else :
            candles_countity = days_back
        
        file_name = f"dane_{symbol}_{timeframe}.csv"
        
        if os.path.exists(file_name):
            print(f"📂 Znalazłem plik {file_name}. Sprawdzam, czy ma wystarczająco danych...")
            df_local = pd.read_csv(file_name, sep=';', index_col="Date", parse_dates=True)
            
            # Sprawdzamy czy mamy wystarczająco wierszy
            if len(df_local) >= candles_countity:
                print(f"✅ Plik ma {len(df_local)} świec. Potrzebujesz {candles_countity}. Odcinam odpowiedni kawałek i zwracam z dysku!")
                # Zwracamy tylko X najnowszych (ostatnich) świeczek używając funkcji .tail()
                return df_local.tail(candles_countity)
            else:
                print(f"⚠️ W pliku jest tylko {len(df_local)} świec, a chcesz {candles_countity}. Pobieram nowe dane z API...")
        else:
            print(f"🌐 Brak pliku {file_name}. Łączę się z Capital.com...")

        
        
        login_url = self.base_url + "/api/v1/session"
        login_headers = {"X-CAP-API-KEY": self.api_key}
        login_data = {"identifier": self.email, "password": self.password}

        login_response = requests.post(login_url, headers=login_headers, json=login_data)
        
        if login_response.status_code != 200:
            print("❌ Błąd logowania:", login_response.text)
            return pd.DataFrame()

        cst = login_response.headers.get('CST')
        x_sec = login_response.headers.get('X-SECURITY-TOKEN')
        
        


        prices_url = f"{self.base_url}/api/v1/prices/{symbol}"
        prices_headers = {
            "CST" : cst,
            "X-SECURITY-TOKEN": x_sec
        }

        all_candles = []
        point_in_time = None
        
        while len(all_candles) < candles_countity:
            candles_left= candles_countity - len(all_candles)
            rn = min(candles_left, 1000)
            params = {
                "resolution": interval_timeframe,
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
                return pd.DataFrame()

        processed_data = []
        for c in all_candles:
            processed_data.append({
                    "Date": pd.to_datetime(c["snapshotTime"]),
                    "Open": c["openPrice"]["bid"],
                    "High": c["highPrice"]["bid"],
                    "Low": c["lowPrice"]["bid"],
                    "Close": c["closePrice"]["bid"],
                    "Volume": c.get("lastTradedVolume", 0)
                })
                    
        df = pd.DataFrame(processed_data)
        df.set_index("Date", inplace=True)
        df.sort_index(inplace=True) 
        df.to_csv(file_name, sep=";")
        print(f"💾 Zapisano świeczki na dysku jako {file_name}")
        
        return df         