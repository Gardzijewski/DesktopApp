import optuna
import pandas as pd
import logging
from fast_backtest import FastBacktester
from fast_second_backtester import FastSecondBacktester
from PySide6.QtCore import QThread, Signal
from backtester import Backtester
from second_backtester import SecondBacktester

optuna.logging.set_verbosity(optuna.logging.WARNING)

class OptimizerWorker(QThread):
    progress_update = Signal(int)
    optimization_finished = Signal(list)
    error_occurred = Signal(str)

    def __init__(self, df_candles, base_settings, opt_params, min_trades, n_trials):
        super().__init__()
        self.df_candles = df_candles
        self.base_settings = base_settings
        self.opt_params = opt_params
        self.min_trades = min_trades
        self.n_trials = n_trials

    def run(self):
        try:
            # 1. PRZYGOTOWANIE MACIERZY (RAZ NA ZAWSZE, POZA PĘTLĄ OPTUNY!)
            import pandas as pd
            df = self.df_candles.copy()
            
            # Wyciąganie czasu i flag
            df['Minute'] = df.index.minute
            df['Hour'] = df.index.hour
            df['Day'] = df.index.day
            df['Month'] = df.index.month
            df['Year'] = df.index.year
            df['IsFriday'] = (df.index.weekday == 4).astype(int)
            
            # Odcięcie historii
            use_days_limit = self.base_settings.get('use_days_limit', True)
            days_back = int(self.base_settings['days_back'])
            if use_days_limit:
                limit_time = df.index.max() - pd.Timedelta(days=days_back)
                df_filtered = df[df.index >= limit_time]
            else:
                df_filtered = df

            # Tworzymy surową tablicę NumPy
            core_matrix = df_filtered[['Minute','Hour','Day','Month','Year', 'Open', 'Close', 'High', 'Low', 'IsFriday']].to_numpy()

            # 2. PODZIAŁ 70/30 (IN-SAMPLE / OUT-OF-SAMPLE)
            total_rows = len(core_matrix)
            split_idx = int(total_rows * 0.7)
            
            core_matrix_is = core_matrix[:split_idx]
            core_matrix_oos = core_matrix[split_idx:]

            
            is_second_mode = (self.base_settings.get("position_mode") == "second")

            safe_opt_params = self.opt_params.copy()
            if self.base_settings.get('timeframe', '1H') in ["1H", "4H", "1D"]:
                safe_opt_params.pop("start_minute", None)

            if not is_second_mode:
                safe_opt_params.pop("second_trade_percent", None)
                safe_opt_params.pop("second_trade_stake", None)

            # 3. TRENOWANIE SZTUCZNEJ INTELIGENCJI
            opt = StrategyOptimizer(
                df_candles=core_matrix_is, # Przekazujemy CZYSTY NumPy
                base_settings=self.base_settings,
                opt_params=safe_opt_params,
                min_trades=self.min_trades,
                n_trials=self.n_trials
            )
            
            def prog_callback(current_trial):
                self.progress_update.emit(current_trial)

            results = opt.run_optimization(progress_callback=prog_callback)
            
            # 4. WALIDACJA NA PEŁNYM OKRESIE (GŁÓWNY SILNIK Z UWZGLĘDNIENIEM SPREADU)
            
            is_second_mode = (self.base_settings.get("position_mode") == "second")
            
            for res in results:
                test_settings = self.base_settings.copy()
                test_settings.update(res['params'])
                test_settings['candle_count'] = str(test_settings['candle_count'])
                
                tester = SecondBacktester(self.df_candles, test_settings) if is_second_mode else Backtester(self.df_candles, test_settings)
                tester.backtest()
                
                # --- INTELIGENTNE POBIERANIE WYNIKÓW Z GŁÓWNEGO SILNIKA ---
                summary = tester.get_summary_table()
                glowne_zielone = summary.get("Drugie Wygrane", 0) if is_second_mode else summary.get("Główne Wygrane", 0)
                glowne_czerwone = summary.get("Drugie Straty", 0) if is_second_mode else summary.get("Główne Straty", 0)
                eod_zielone = summary.get("Wygrane (EOD)", 0)
                eod_czerwone = summary.get("Straty (EOD)", 0)
                
                # Prawdziwy Win Rate BEZ szumu z EOD
                total_glowne = glowne_zielone + glowne_czerwone
                win_rate = (glowne_zielone / total_glowne * 100) if total_glowne > 0 else 0
                
                init_cap = float(self.base_settings.get('initial_capital', 100000))
                running_profit = 0.0
                max_dd = 0.0
                total_profit = 0.0
                completed_trades = 0
                
                for trade in tester.trade_history:
                    if trade.get('profit') is not None:
                        profit = float(trade['profit'])
                        running_profit += profit
                        total_profit += profit
                        completed_trades += 1
                        
                        current_balance = init_cap + running_profit
                        if current_balance < init_cap:
                            current_drop = init_cap - current_balance
                            if current_drop > max_dd:
                                max_dd = current_drop
                            
                # Złożenie ostatecznych metryk
                final_capital = init_cap + total_profit
                dd_pct = (max_dd / init_cap) * 100 if init_cap > 0 else 0
                avg_profit = total_profit / completed_trades if completed_trades > 0 else 0
                
                res['full_init_cap'] = init_cap
                res['full_final_cap'] = final_capital
                res['full_dd_pct'] = dd_pct
                res['full_avg_profit'] = avg_profit
                res['full_win_rate'] = win_rate
                res['full_tp_sl'] = f"{glowne_zielone}/{glowne_czerwone}|{eod_zielone}/{eod_czerwone}"

            results.sort(key=lambda x: x.get('full_avg_profit', 0), reverse=True)
                
            self.optimization_finished.emit(results)
            
        except Exception as e:
            import traceback
            self.error_occurred.emit(str(e) + "\n" + traceback.format_exc())

class StrategyOptimizer:
    def __init__(self, df_candles, base_settings, opt_params, min_trades, n_trials):
        self.df_candles = df_candles
        self.base_settings = base_settings
        self.opt_params = opt_params
        self.min_trades = min_trades
        self.n_trials = n_trials
        self.is_second_mode = (base_settings.get("position_mode") == "second")

    def objective(self, trial):
        current_settings = self.base_settings.copy()
        
        for param_name, bounds in self.opt_params.items():
            if isinstance(bounds["step"], float):
                val = trial.suggest_float(param_name, bounds["min"], bounds["max"], step=bounds["step"])
            else:
                val = trial.suggest_int(param_name, bounds["min"], bounds["max"], step=bounds["step"])
            current_settings[param_name] = val 
        try:
            tester = FastSecondBacktester(self.df_candles, current_settings) if self.is_second_mode else FastBacktester(self.df_candles, current_settings)
            tester.backtest()
            win_rate, net_profit, total_trades, max_drawdown = tester.get_results()
        except Exception as e:
            print(f"❌ [OPTIMIZER ERROR]: {e}")
            return -999999.0

        if total_trades < self.min_trades:
            return -999999.0 

        avg_profit = net_profit / total_trades if total_trades > 0 else 0
        
        trial.set_user_attr("total_trades", total_trades)
        trial.set_user_attr("win_rate", win_rate)
        trial.set_user_attr("max_drawdown", max_drawdown)
        trial.set_user_attr("net_profit", net_profit)
        trial.set_user_attr("avg_profit", avg_profit)
        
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