import optuna
import pandas as pd
import logging
from fast_backtest import FastBacktester  # Używamy Twojego superszybkiego silnika

# Wyłączenie logów Optuny w konsoli (żeby nie śmiecić)
optuna.logging.set_verbosity(optuna.logging.WARNING)

class StrategyOptimizer:
    def __init__(self, df_candles, base_settings, opt_params, min_trades, n_trials):
        """
        df_candles: Pandas DataFrame z surowymi danymi
        base_settings: słownik ze stałymi ustawieniami
        opt_params: słownik z parametrami do optymalizacji, np. {'take_profit': {'min': 10, 'max': 200, 'step': 10}}
        min_trades: twardy limit (Anti-Overfitting)
        n_trials: liczba prób
        """
        self.df_candles = df_candles
        self.base_settings = base_settings
        self.opt_params = opt_params
        self.min_trades = min_trades
        self.n_trials = n_trials

    def objective(self, trial):
        # 1. Kopiujemy bazowe ustawienia
        current_settings = self.base_settings.copy()

        # 2. Optuna nadpisuje parametry, które użytkownik zaznaczył do optymalizacji
        for param_name, bounds in self.opt_params.items():
            if isinstance(bounds['min'], int) and isinstance(bounds['max'], int) and isinstance(bounds['step'], int):
                # Optymalizacja liczb całkowitych
                current_settings[param_name] = trial.suggest_int(param_name, bounds['min'], bounds['max'], step=bounds['step'])
            else:
                # Optymalizacja ułamków (float)
                current_settings[param_name] = trial.suggest_float(param_name, bounds['min'], bounds['max'], step=bounds['step'])

        # 3. Odpalamy ultraszybki JIT JEDYNIE jako obiekt (bez logów, bez GUI)
        try:
            tester = FastBacktester(self.df_candles, current_settings)
            tester.backtest()
            win_rate, net_profit, total_trades = tester.get_results()
        except Exception as e:
            # W razie krytycznego błędu (np. złe proporcje kanału) zwracamy potężną karę
            return 0

        # 4. TWARDY SYSTEM KAR (Anti-Overfitting)
        # Jeśli strategia dała zysk, ale zagrała za mało razy - odrzucamy ją całkowicie
        if total_trades < self.min_trades:
            return 0

        # 5. Zapamiętujemy dodatkowe statystyki dla wygranych prób
        trial.set_user_attr("total_trades", total_trades)
        trial.set_user_attr("win_rate", win_rate)
        
        # Cel: MAKSYMALIZACJA ZYSKU NETTO
        return net_profit

    def run_optimization(self, progress_callback=None):
        # Tworzymy badanie nastawione na maksymalizację zysku
        study = optuna.create_study(direction="maximize")
        
        # Callback do aktualizacji paska postępu w UI
        def _callback(study, trial):
            if progress_callback:
                progress_callback(len(study.trials))

        # ODPALAMY OPTYMALIZACJĘ
        study.optimize(
            self.objective, 
            n_trials=self.n_trials, 
            callbacks=[_callback], 
            n_jobs=-1,
            gc_after_trial=True 
        )

        # 1. Filtrujemy tylko udane próby i sortujemy od największego zysku
        completed_trials = [t for t in study.trials if t.state == optuna.trial.TrialState.COMPLETE and t.value != -999999.0]
        completed_trials.sort(key=lambda t: t.value, reverse=True)

        # 2. FILTRACJA PO UNIKALNYM WYNIKU FINANSOWYM (Zamiast po parametrach)
        top_10 = []
        seen_performances = set()

        for trial in completed_trials:
            # Pobieramy Zysk (zaokrąglony do 2 miejsc po przecinku) i liczbę transakcji
            profit_rounded = round(trial.value, 2)
            trades_count = trial.user_attrs.get("total_trades", 0)
            
            # Tworzymy sygnaturę opartą na WYNIKU (np. "998891.92_320")
            performance_signature = f"{profit_rounded}_{trades_count}"
            
            # Jeśli jeszcze nie mamy w Top 10 strategii o dokładnie takim samym zysku i liczbie transakcji:
            if performance_signature not in seen_performances:
                seen_performances.add(performance_signature)
                top_10.append(trial)
                
                # Zatrzymujemy się, gdy zbierzemy 10 różnych wyników rynkowych
                if len(top_10) == 20:
                    break

        # 3. Pakowanie wyników dla UI
        results = []
        for trial in top_10:
            results.append({
                "profit": trial.value,
                "win_rate": trial.user_attrs.get("win_rate", 0),
                "trades": trial.user_attrs.get("total_trades", 0),
                "params": trial.params
            })
            
        return results