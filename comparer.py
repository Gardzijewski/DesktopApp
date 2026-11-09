import pandas as pd
from datetime import datetime

class Comparer:
    def __init__(self):
        pass

    def Compare(self, trade_history, tradingview_file_name):
        tradingview = self.PrepareFile(tradingview_file_name)
        return self._run_comparison_logic(trade_history, tradingview)

    def SecondCompare(self, trade_history, tradingview_file_name):
        tradingview = self.PrepareSecondFile(tradingview_file_name)
        return self._run_comparison_logic(trade_history, tradingview)

    def _run_comparison_logic(self, trade_history, tradingview):
        matched_trades = 0
        odd_trades_list = []
        used_bot_ids = set()

        for index, tv_trade in tradingview.iterrows():
            found_exact_match = False
            best_match_py_trade = None
            best_match_py_index = None
            best_score = -1
            
            tv_date_str = str(tv_trade["Data i godzina"]).strip()
            tv_day = tv_date_str.split(" ")[0] if " " in tv_date_str else tv_date_str
            tv_signal = str(tv_trade.get("Sygnał", "")).strip()
            
            is_tv_open = "główne" in tv_signal.lower() or "drugi" in tv_signal.lower() or "druga" in tv_signal.lower() or "otwarcie" in tv_signal.lower()
            is_tv_close = "zamknij" in tv_signal.lower() or "zamknięcie" in tv_signal.lower()
            
            for py_index, py_trade in enumerate(trade_history):
                if py_index in used_bot_ids:
                    continue
                    
                py_date_str = str(py_trade["date"]).strip()
                py_day = py_date_str.split(" ")[0] if " " in py_date_str else py_date_str
                py_signal = str(py_trade["signal"]).strip()
                
                is_exact_time = (py_date_str == tv_date_str)
                is_same_day = (py_day == tv_day)
                
                # Uelastycznienie dopasowania nazwy sygnału, żeby łapało "Drugie Kupno" vs to co wypluje TV
                is_bot_open = "główne" in py_signal.lower() or "drugi" in py_signal.lower() or "druga" in py_signal.lower()
                is_bot_close = "zamknij" in py_signal.lower() or "zamknięcie" in py_signal.lower()
                
                is_same_action = (is_tv_open and is_bot_open) or (is_tv_close and is_bot_close)
                
                price_match = False
                try:
                    if pd.notna(tv_trade["Cena"]) and py_trade["price"] is not None:
                        deriviation = abs(float(py_trade["price"]) - float(tv_trade["Cena"]))
                        if deriviation <= 10.0:
                            price_match = True
                except:
                    pass

                current_match_score = -1

                if is_exact_time and is_same_action and price_match:
                    found_exact_match = True
                    best_match_py_trade = py_trade
                    best_match_py_index = py_index
                    break 
                
                elif is_same_day and is_same_action:
                    current_match_score = 1
                
                if current_match_score > best_score:
                    best_score = current_match_score
                    best_match_py_trade = py_trade
                    best_match_py_index = py_index

            if found_exact_match:
                matched_trades += 1
                used_bot_ids.add(best_match_py_index)
            else:
                profit_val = tv_trade["Zysk USD"] if pd.notna(tv_trade["Zysk USD"]) else None
                
                odd_trades_list.append({
                    "tv": {
                        "id": tv_trade["Numer transakcji"],
                        "type": tv_trade["Typ"],
                        "signal": tv_trade["Sygnał"],
                        "date": tv_trade["Data i godzina"],
                        "price": tv_trade["Cena"],
                        "qty": tv_trade["Wielkosc ilosc"],
                        "profit": profit_val
                    },
                    "bot": best_match_py_trade 
                })
                if best_match_py_index is not None:
                    used_bot_ids.add(best_match_py_index)
        
        for py_index,py_trade in enumerate(trade_history):
            if  py_index not in used_bot_ids:
                dummy_tv = {
                    "id": "-", "type": "-", "signal": "BRAK W TV",
                    "date": "-", "price": None, "qty": None, "profit": None
                }
                odd_trades_list.append({
                    "tv": dummy_tv,
                    "bot": py_trade
                })
                
        total_unique = len(tradingview) + len(trade_history) - matched_trades
        whole_percentage = (matched_trades / total_unique) * 100 if total_unique > 0 else 0
        
        def get_sort_date(item):
            bot_date = item["bot"]["date"] if item["bot"] else ""
            tv_date = item["tv"]["date"] if item["tv"] and item["tv"]["date"] != "-" else ""
            return tv_date if tv_date else bot_date

        odd_trades_list.sort(key=get_sort_date, reverse=True)

        return whole_percentage, odd_trades_list

    def PrepareFile(self, file_name):
        file = pd.read_csv(file_name, sep=',', encoding="UTF-8")
        file = file[~file['Data i godzina'].astype(str).str.contains('Otwarta', case=False, na=False)]
        
        zysk_col = next((col for col in file.columns if any(keyword in col.lower() for keyword in ["zysk", "profit", "pnl netto"])), None)
        cena_col = next((col for col in file.columns if "cena" in col.lower() or "price" in col.lower()), "Cena USD")
        wielkosc_col = next((col for col in file.columns if any(k in col.lower() for k in ["wielkość (ilość)", "contracts", "qty"])), "Wielkość (ilość)")
        
        zysk_series = pd.Series([None]*len(file))
        if zysk_col:
            clean_zysk = file[zysk_col].astype(str)
            clean_zysk = clean_zysk.str.replace(',', '.') 
            clean_zysk = clean_zysk.str.replace(r'[^\d.-]', '', regex=True) 
            zysk_series = pd.to_numeric(clean_zysk, errors='coerce')
        
        formatted_dates = pd.to_datetime(file["Data i godzina"]).dt.strftime("%Y-%m-%d %H:%M")
        
        df = pd.DataFrame(
            {
                "Numer transakcji" : file["Numer transakcji"],
                "Typ": file["Typ"],
                "Data i godzina" : formatted_dates,
                "Sygnał" : file["Sygnał"],
                "Cena" : file[cena_col],
                "Wielkosc ilosc" : file[wielkosc_col],
                "Zysk USD": zysk_series
            }
        )
        
        df = df.sort_values(by=["Data i godzina", "Typ"], ascending=[False, False])
        df = df.reset_index(drop=True)
        return df

    def PrepareSecondFile(self, file_name):
        """
        Wczytuje CSV z TV i sprytnie odrzuca pierwsze pozycje.
        Szuka pierwszej transakcji otwarcia w danym dniu i ją wyrzuca (Główne Kupno/Sprzedaż).
        Zostawia kolejne transakcje tego samego dnia (Drugie) oraz ich powiązane wyjścia.
        """
        df = self.PrepareFile(file_name)
        if df.empty:
            return df
            
        df['Date_Obj'] = pd.to_datetime(df['Data i godzina'])
        df['Day'] = df['Date_Obj'].dt.date
        
        # Słownik do śledzenia ID transakcji z TV, które zidentyfikowaliśmy jako "Główne"
        main_trade_ids = set()
        
        # Iterujemy po dniach i dla każdego dnia znajdujemy najwcześniejsze otwarcie
        for day in df['Day'].unique():
            day_trades = df[df['Day'] == day].sort_values(by="Date_Obj", ascending=True)
            
            first_open_found = False
            for idx, row in day_trades.iterrows():
                signal_lower = str(row['Sygnał']).lower()
                
                # Warunek na "Otwarcie" z TV (zwykle w TV to np. "Główne Kupno", ale jeśli nie ma nazwy, szukamy otwarcia)
                if not ("zamknij" in signal_lower or "zamknięcie" in signal_lower):
                    if not first_open_found:
                        main_trade_ids.add(row['Numer transakcji'])
                        first_open_found = True
                    else:
                        # Każde kolejne otwarcie w tym samym dniu to dla nas Druga Pozycja
                        pass
        
        # Filtrujemy oryginalny DataFrame: zostawiamy tylko te wiersze, 
        # których "Numer transakcji" NIE znajduje się na liście głównych (odrzuconych) ID
        filtered_df = df[~df['Numer transakcji'].isin(main_trade_ids)].copy()
        
        # Sprzątamy
        filtered_df.drop(columns=['Date_Obj', 'Day'], inplace=True)
        filtered_df = filtered_df.reset_index(drop=True)
        
        return filtered_df