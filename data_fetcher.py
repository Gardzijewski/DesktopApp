import pandas as pd
from datetime import datetime, timedelta

class BaseInterface:
    def fetch_candles(self,symbol:str,timeframe:str,days_back:int) -> pd.DataFrame:
        raise NotImplementedError("Wymagane")
    
class CapitalConnector(BaseInterface):
    def __init__(self, api_key=None, password=None):
        self.api_key = api_key
        self.password = password
        self.base_url = "https://api-capital.backend-capital.com"

    def fetch_candles(self,symbol:str,timeframe:str,days_back:int) -> pd.DataFrame:
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days_back)

        date_range = pd.date_range(start=start_date, end=end_date, freq='1h')