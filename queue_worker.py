import json
import os
from datetime import datetime
from PySide6.QtCore import QThread, Signal
import pandas as pd
from optimizer import StrategyOptimizer
from backtester import Backtester
from second_backtester import SecondBacktester

class QueueWorker(QThread):
    # Sygnały do komunikacji z głównym wątkiem UI
    progress_queue_update = Signal(int, int, str)
    progress_optuna_update = Signal(int)
    finished_all = Signal(str)
    error_occurred = Signal(str)

    def __init__(self, df_candles, base_settings, opt_params, queue_config, n_trials, min_trades, app_dir):
        super().__init__()
        self.df_candles = df_candles
        self.base_settings = base_settings
        self.opt_params = opt_params
        self.queue_config = queue_config
        self.n_trials = n_trials
        self.min_trades = min_trades
        self.save_path = os.path.join(app_dir, "queue_results.json")

    def run(self):
        try:
            df = self.df_candles.copy()
            df['Minute'] = df.index.minute
            df['Hour'] = df.index.hour
            df['Day'] = df.index.day
            df['Month'] = df.index.month
            df['Year'] = df.index.year
            df['IsFriday'] = (df.index.weekday == 4).astype(int)
            
            use_days_limit = self.base_settings.get('use_days_limit', True)
            days_back = int(self.base_settings['days_back'])
            if use_days_limit:
                limit_time = df.index.max() - pd.Timedelta(days=days_back)
                df_filtered = df[df.index >= limit_time]
            else:
                df_filtered = df

            core_matrix = df_filtered[['Minute','Hour','Day','Month','Year', 'Open', 'Close', 'High', 'Low', 'IsFriday']].to_numpy()
            
            split_idx = int(len(core_matrix) * 0.7)
            core_matrix_is = core_matrix[:split_idx]

            safe_opt_params = self.opt_params.copy()
            for key in ["start_hour", "start_minute", "candle_count"]:
                if key in safe_opt_params:
                    del safe_opt_params[key]

            combinations = []
            
            h_min = self.queue_config['hour_min']
            h_max = self.queue_config['hour_max']
            h_step = self.queue_config['hour_step']
            
            m_min = self.queue_config['min_min']
            m_max = self.queue_config['min_max']
            m_step = self.queue_config['min_step']
            
            c_min = self.queue_config['candle_min']
            c_max = self.queue_config['candle_max']
            c_step = self.queue_config['candle_step']
            
            top_n = self.queue_config['top_n']

            # ========================================================
            # BEZPIECZNIK 1H/4H/1D: Ignorujemy kroki minutowe
            # ========================================================
            if self.base_settings.get('timeframe', '1H') in ["1H", "4H", "1D"]:
                m_min = 0
                m_max = 0
                m_step = 1

            for h in range(h_min, h_max + 1, h_step):
                for m in range(m_min, m_max + 1, m_step):
                    for c in range(c_min, c_max + 1, c_step):
                        combinations.append({"hour": h, "minute": m, "candles": c})

            total_combos = len(combinations)
            all_results = {}

            if os.path.exists(self.save_path):
                try:
                    with open(self.save_path, 'r', encoding='utf-8') as f:
                        all_results = json.load(f)
                except: pass

            is_second_mode = (self.base_settings.get("position_mode") == "second")
            mode_tag = "[2. POZ]" if is_second_mode else "[1. POZ]"

            for idx, combo in enumerate(combinations):
                symbol = self.base_settings.get('symbol', 'Brak Symbolu')
                timeframe = self.base_settings.get('timeframe', 'Brak timeframeu')
                
                combo_name = f"{mode_tag} {symbol} | {timeframe} | {combo['hour']:02d}:{combo['minute']:02d} | {combo['candles']} świec"
                
                self.progress_queue_update.emit(idx, total_combos, f"Przetwarzam {idx+1}/{total_combos}: {combo_name}")

                if combo_name in all_results:
                    continue

                current_base = self.base_settings.copy()
                current_base['start_hour'] = combo['hour']
                current_base['start_minute'] = combo['minute']
                current_base['candle_count'] = combo['candles']

                opt = StrategyOptimizer(
                    df_candles=core_matrix_is,
                    base_settings=current_base,
                    opt_params=safe_opt_params,
                    min_trades=self.min_trades,
                    n_trials=self.n_trials
                )
                
                def opt_callback(current_trial):
                    self.progress_optuna_update.emit(current_trial)

                raw_results = opt.run_optimization(progress_callback=opt_callback)
                
                # ========================================================
                # WALIDACJA NA GŁÓWNYM SILNIKU (1. LUB 2. POZYCJE)
                # ========================================================
                valid_results = []
                for res in raw_results:
                    kompletne_parametry = current_base.copy()
                    kompletne_parametry.update(res['params'])
                    
                    kompletne_parametry['start_hour'] = str(combo['hour'])
                    kompletne_parametry['start_minute'] = str(combo['minute'])
                    kompletne_parametry['candle_count'] = str(combo['candles'])
                    kompletne_parametry['symbol'] = str(current_base.get('symbol', ''))
                    kompletne_parametry['timeframe'] = str(current_base.get('timeframe', ''))
                    
                    res['params'] = kompletne_parametry
                    
                    test_settings = current_base.copy()
                    test_settings.update(res['params'])
                    test_settings['candle_count'] = str(test_settings['candle_count'])

                    tester = SecondBacktester(self.df_candles, test_settings) if is_second_mode else Backtester(self.df_candles, test_settings)
                    tester.backtest()
                    
                    summary = tester.get_summary_table()
                    glowne_zielone = summary.get("Drugie Wygrane", 0) if is_second_mode else summary.get("Główne Wygrane", 0)
                    glowne_czerwone = summary.get("Drugie Straty", 0) if is_second_mode else summary.get("Główne Straty", 0)
                    eod_zielone = summary.get("Wygrane (EOD)", 0)
                    eod_czerwone = summary.get("Straty (EOD)", 0)
                    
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
                                
                    res['full_init_cap'] = init_cap
                    res['full_final_cap'] = init_cap + total_profit
                    res['full_dd_pct'] = (max_dd / init_cap) * 100 if init_cap > 0 else 0
                    res['full_avg_profit'] = total_profit / completed_trades if completed_trades > 0 else 0
                    res['full_win_rate'] = win_rate
                    res['full_tp_sl'] = f"{glowne_zielone}/{glowne_czerwone}|{eod_zielone}/{eod_czerwone}"

                    valid_results.append(res)
                
                # Sortowanie po pełnym, realnym zysku z OOS (100% danych)
                valid_results.sort(key=lambda x: x.get('full_avg_profit', 0), reverse=True)
                
                # Obcinamy do Top N, tak jak chciałeś
                top_results = valid_results[:top_n]
                all_results[combo_name] = top_results

                with open(self.save_path, 'w', encoding='utf-8') as f:
                    json.dump(all_results, f, indent=4)

            self.progress_queue_update.emit(total_combos, total_combos, "✅ KOLEJKOWANIE ZAKOŃCZONE!")
            self.finished_all.emit(self.save_path)

        except Exception as e:
            import traceback
            self.error_occurred.emit(str(e) + "\n" + traceback.format_exc())