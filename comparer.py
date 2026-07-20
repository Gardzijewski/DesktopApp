import pandas as pd

class Comparer:
    def __init__(self):
        pass

    def Compare(self, trade_history, tradingview_file_name):
        tradingview = self.PrepareFile(tradingview_file_name)
        trades_quantity = len(tradingview)
        matched_trades = 0
        odd_trades_list = []

        for index, tv_trade in tradingview.iterrows():
            found_exact_match = False
            closest_py_trade = None
            
            # Pancerne czyszczenie daty
            tv_date = str(tv_trade["Data i godzina"]).strip()
            
            for py_trade in trade_history:
                py_date = str(py_trade["date"]).strip()
                date_match = (py_date == tv_date)
                
                # Zapisujemy transakcję z bota jako "podejrzanego", bo zgadza się data
                if date_match:
                    closest_py_trade = py_trade
                    
                    price_match = False
                    try:
                        if pd.notna(tv_trade["Cena"]) and py_trade["price"] is not None:
                            roznica = abs(float(py_trade["price"]) - float(tv_trade["Cena"]))
                            if roznica <= 10.0:
                                price_match = True
                    except:
                        pass

                    if price_match:
                        found_exact_match = True
                        break 

            if found_exact_match:
                matched_trades += 1
            else:
                profit_val = tv_trade["Zysk USD"] if pd.notna(tv_trade["Zysk USD"]) else None
                
                # Pakujemy obie strony do słownika
                tv_dict = {
                    "id": tv_trade["Numer transakcji"],
                    "type": tv_trade["Typ"],
                    "signal": tv_trade["Sygnał"],
                    "date": tv_trade["Data i godzina"],
                    "price": tv_trade["Cena"],
                    "qty": tv_trade["Wielkosc ilosc"],
                    "profit": profit_val
                }
                
                odd_trades_list.append({
                    "tv": tv_dict,
                    "bot": closest_py_trade # Jeśli bot nie wszedł, będzie tu None
                })

        whole_percentage = (matched_trades / trades_quantity) * 100 if trades_quantity > 0 else 0
        
        return whole_percentage, odd_trades_list

    def PrepareFile(self, file_name):
        file = pd.read_csv(file_name, sep=',', encoding="UTF-8")
        
        # Formatujemy na czysty tekst YYYY-MM-DD HH:MM
        formatted_dates = pd.to_datetime(file["Data i godzina"]).dt.strftime("%Y-%m-%d %H:%M")
        
        df = pd.DataFrame(
            {
                "Numer transakcji" : file["Numer transakcji"],
                "Typ": file["Typ"],
                "Data i godzina" : formatted_dates,
                "Sygnał" : file["Sygnał"],
                "Cena" : file["Cena USD"],
                "Wielkosc ilosc" : file["Wielkość (ilość)"],
                "Zysk USD": file.get("Zysk USD", pd.Series([None]*len(file)))
            }
        )
        
        # Sortowanie od najnowszej do najstarszej
        df = df.sort_values(by=["Data i godzina", "Typ"], ascending=[False, False])
        df = df.reset_index(drop=True)
        
        return df