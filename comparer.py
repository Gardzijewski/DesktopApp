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
            best_match_py_trade = None
            
            tv_date_str = str(tv_trade["Data i godzina"]).strip()
            # Wyciągamy samą datę (dzień) z pełnego stringa
            tv_day = tv_date_str.split(" ")[0] if " " in tv_date_str else tv_date_str
            tv_signal = str(tv_trade.get("Sygnał", "")).strip()
            tv_type = str(tv_trade.get("Typ", "")).strip()
            
            for py_trade in trade_history:
                py_date_str = str(py_trade["date"]).strip()
                py_day = py_date_str.split(" ")[0] if " " in py_date_str else py_date_str
                py_signal = str(py_trade["signal"]).strip()
                
                is_exact_time = (py_date_str == tv_date_str)
                is_same_day = (py_day == tv_day)
                is_same_signal = (py_signal == tv_signal)
                
                price_match = False
                try:
                    if pd.notna(tv_trade["Cena"]) and py_trade["price"] is not None:
                        roznica = abs(float(py_trade["price"]) - float(tv_trade["Cena"]))
                        if roznica <= 10.0:
                            price_match = True
                except:
                    pass

                # PRIORYTET 1: Idealne dopasowanie (Czas co do minuty + Tolerancja Ceny)
                if is_exact_time and price_match:
                    found_exact_match = True
                    best_match_py_trade = py_trade
                    break 
                
                # PRIORYTET 2: Ten sam dzień i ten sam SYGNAŁ (np. "Zamknij Kupno")
                # Bot wykonał akcję, ale ze względu na SL/TP stało się to o innej godzinie lub cenie.
                # Nie zmieniamy 'found_exact_match' na True (to wciąż błąd), ale zapisujemy bota do wyświetlenia.
                elif is_same_day and is_same_signal and not found_exact_match:
                    best_match_py_trade = py_trade
                    
                # PRIORYTET 3: Fallback dla wciąż otwartych pozycji z TV (gdzie czas podmieniono przy eksporcie)
                elif is_same_day and price_match and ("Otwarta" in tv_signal or "Otwarta" in tv_type):
                    found_exact_match = True
                    best_match_py_trade = py_trade
                    break

            if found_exact_match:
                matched_trades += 1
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
                    # Jeśli nie znalazł nawet po dniu/sygnale, wrzuci None ("BRAK AKCJI BOTA")
                    "bot": best_match_py_trade 
                })

        whole_percentage = (matched_trades / trades_quantity) * 100 if trades_quantity > 0 else 0
        
        return whole_percentage, odd_trades_list

    def PrepareFile(self, file_name):
        file = pd.read_csv(file_name, sep=',', encoding="UTF-8")
        
        # 1. Pancerne szukanie nagłówków kolumn niezależnie od waluty i języka z TV
        # Używamy .lower(), aby ignorować wielkość liter. 
        # Szukamy "zysk", "profit" lub "pnl netto" (celowo unikając kolumny "Skumulowany PnL")
        zysk_col = next((col for col in file.columns if any(keyword in col.lower() for keyword in ["zysk", "profit", "pnl netto"])), None)
        cena_col = next((col for col in file.columns if "cena" in col.lower() or "price" in col.lower()), "Cena USD")
        wielkosc_col = next((col for col in file.columns if any(k in col.lower() for k in ["wielkość (ilość)", "contracts", "qty"])), "Wielkość (ilość)")
        
        # 2. Czyszczenie wartości zysku (zamiana przecinków na kropki, usuwanie spacji i liter walut)
        zysk_series = pd.Series([None]*len(file))
        if zysk_col:
            clean_zysk = file[zysk_col].astype(str)
            clean_zysk = clean_zysk.str.replace(',', '.')  # Zabezpieczenie przed polskim formatem liczbowym
            clean_zysk = clean_zysk.str.replace(r'[^\d.-]', '', regex=True) # Zostawiamy tylko cyfry, minus i kropkę
            zysk_series = pd.to_numeric(clean_zysk, errors='coerce')
        
        # Formatujemy na czysty tekst YYYY-MM-DD HH:MM
        formatted_dates = pd.to_datetime(file["Data i godzina"]).dt.strftime("%Y-%m-%d %H:%M")
        
        df = pd.DataFrame(
            {
                "Numer transakcji" : file["Numer transakcji"],
                "Typ": file["Typ"],
                "Data i godzina" : formatted_dates,
                "Sygnał" : file["Sygnał"],
                "Cena" : file[cena_col],
                "Wielkosc ilosc" : file[wielkosc_col],
                "Zysk USD": zysk_series # Nazwa wewnętrzna klucza zostaje, reszta logiki jest na niej oparta
            }
        )
        
        # Sortowanie od najnowszej do najstarszej
        df = df.sort_values(by=["Data i godzina", "Typ"], ascending=[False, False])
        df = df.reset_index(drop=True)
        
        return df