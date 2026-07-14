import pandas as pd
class Comparer:
    def __init__(self):
        pass

    def Compare(self,trade_history,tradingview_file_name):
        pass

    def PrepareFile(self,file_name):
        file = pd.read_csv(file_name, sep=',')
        print(file)
        df = pd.DataFrame(
            {
                "Numer transakcji" : 1,
                "Typ": 2,
                "Data i godzina" : 3,
                "Sygnał" : 4,
                "Cena" : 5,
                "Wielkosc ilosc" : 6,
            }
        )
