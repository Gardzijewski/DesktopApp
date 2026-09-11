import optuna
import pandas as pd
import logging
from fast_backtest import FastBacktester  # Używamy Twojego superszybkiego silnika

# Wyłączenie logów Optuny w konsoli (żeby nie śmiecić)
optuna.logging.set_verbosity(optuna.logging.WARNING)

import optuna

class StrategyOptimizer:
    def __init__(self, df_candles, base_settings, opt_params, min_trades, n_trials):
        self.df_candles = df_candles
        self.base_settings = base_settings
        self.opt_params = opt_params
        self.min_trades = min_trades
        self.n_trials = n_trials

    def objective(self, trial):
        current_settings = self.base_settings.copy()
        
        for param_name, bounds in self.opt_params.items():
            if isinstance(bounds["step"], float):
                val = trial.suggest_float(param_name, bounds["min"], bounds["max"], step=bounds["step"])
            else:
                val = trial.suggest_int(param_name, bounds["min"], bounds["max"], step=bounds["step"])
            current_settings[param_name] = val

        from fast_backtest import FastBacktester
        
        try:
            tester = FastBacktester(self.df_candles, current_settings)
            tester.backtest()
            win_rate, net_profit, total_trades, max_drawdown = tester.get_results()
        except Exception:
            return -999999.0

        # === TWARDY SYSTEM KAR ===
        # Zmieniono z 0 na -999999.0! Teraz AI wyrzuca je do śmieci, a nie traktuje jako remis
        if total_trades < self.min_trades:
            return -999999.0 

        # === ZAPISYWANIE DANYCH DLA TABELI ===
        avg_profit = net_profit / total_trades if total_trades > 0 else 0
        
        trial.set_user_attr("total_trades", total_trades)
        trial.set_user_attr("win_rate", win_rate)
        trial.set_user_attr("max_drawdown", max_drawdown)
        trial.set_user_attr("net_profit", net_profit)
        trial.set_user_attr("avg_profit", avg_profit)
        
        # === CEL SZEFA ===
        # Algorytm będzie szukał strategii z największym zyskiem na 1 transakcję
        return avg_profit 

    def run_optimization(self, progress_callback=None):
        study = optuna.create_study(direction="maximize")
        
        def _callback(study, trial):
            if progress_callback:
                progress_callback(len(study.trials))

        study.optimize(
            self.objective, 
            n_trials=self.n_trials, 
            callbacks=[_callback], 
            n_jobs=-1,
            gc_after_trial=True 
        )

        completed_trials = [t for t in study.trials if t.state == optuna.trial.TrialState.COMPLETE and t.value != -999999.0]
        completed_trials.sort(key=lambda t: t.value, reverse=True)

        top_20 = []
        seen_performances = set()

        for trial in completed_trials:
            profit_rounded = round(trial.user_attrs.get("net_profit", 0), 2)
            trades_count = trial.user_attrs.get("total_trades", 0)
            performance_signature = f"{profit_rounded}_{trades_count}"
            
            if performance_signature not in seen_performances:
                seen_performances.add(performance_signature)
                top_20.append(trial)
                if len(top_20) == 20: 
                    break

        results = []
        for trial in top_20:
            results.append({
                "profit": trial.user_attrs.get("net_profit", 0),
                "avg_profit": trial.user_attrs.get("avg_profit", 0),
                "win_rate": trial.user_attrs.get("win_rate", 0),
                "trades": trial.user_attrs.get("total_trades", 0),
                "max_drawdown": trial.user_attrs.get("max_drawdown", 0),
                "params": trial.params
            })
            
        return results