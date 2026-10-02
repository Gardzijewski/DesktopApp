import json
import os
from datetime import datetime
from PySide6.QtCore import QThread, Signal
import pandas as pd
from optimizer import StrategyOptimizer

class QueueWorker(QThread):
    # Sygnały do komunikacji z głównym wątkiem UI
    progress_queue_update = Signal(int, int, str) # aktualny krok, max kroków, status tekstowy
    progress_optuna_update = Signal(int)          # postęp pojedynczej optymalizacji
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
        
        # Ścieżka do ratunkowego zapisywania plików
        self.save_path = os.path.join(app_dir, "queue_results.json")

    def run(self):
        try:
            # 1. Przygotowanie danych (tak jak w zwykłym optymalizatorze)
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

            # 2. Usuwamy z opt_params parametry, którymi będzie sterować nasza kolejka!
            safe_opt_params = self.opt_params.copy()
            for key in ["start_hour", "start_minute", "candle_count"]:
                if key in safe_opt_params:
                    del safe_opt_params[key]

            # 3. Budujemy listę wszystkich kombinacji do sprawdzenia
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

            for h in range(h_min, h_max + 1, h_step):
                for m in range(m_min, m_max + 1, m_step):
                    for c in range(c_min, c_max + 1, c_step):
                        combinations.append({"hour": h, "minute": m, "candles": c})

            total_combos = len(combinations)
            all_results = {}

            # Spróbuj załadować już istniejące wyniki (jakby prąd wywaliło i wznowiłbyś)
            if os.path.exists(self.save_path):
                try:
                    with open(self.save_path, 'r', encoding='utf-8') as f:
                        all_results = json.load(f)
                except: pass

            # 4. GŁÓWNA PĘTLA KOLEJKI
            for idx, combo in enumerate(combinations):
                combo_name = f"{combo['hour']:02d}:{combo['minute']:02d} | {combo['candles']} świec"
                
                # Aktualizacja UI
                msg = f"Przetwarzam {idx+1}/{total_combos}: {combo_name}"
                self.progress_queue_update.emit(idx, total_combos, msg)

                # Jeżeli to już liczyliśmy (np. po awarii), pomijamy!
                if combo_name in all_results:
                    continue

                # Konfiguracja bazowa dla TEJ konkretnej iteracji
                current_base = self.base_settings.copy()
                current_base['start_hour'] = combo['hour']
                current_base['start_minute'] = combo['minute']
                current_base['candle_count'] = combo['candles']

                # Odpalenie Optuny
                opt = StrategyOptimizer(
                    df_candles=core_matrix_is,
                    base_settings=current_base,
                    opt_params=safe_opt_params,
                    min_trades=self.min_trades,
                    n_trials=self.n_trials
                )
                
                def opt_callback(current_trial):
                    self.progress_optuna_update.emit(current_trial)

                # Zwróci TOP 20 z Optuny (z pliku optimizer.py)
                raw_results = opt.run_optimization(progress_callback=opt_callback)
                
                # Zostawiamy tylko Top N, które zażyczył sobie szef
                top_results = raw_results[:top_n]

                # Dodajemy wyniki do słownika
                all_results[combo_name] = top_results

                # ZAPISUJEMY DO PLIKU (Zabezpieczenie przed awarią!)
                with open(self.save_path, 'w', encoding='utf-8') as f:
                    json.dump(all_results, f, indent=4)

            # Po zakończeniu całej pętli:
            self.progress_queue_update.emit(total_combos, total_combos, "✅ KOLEJKOWANIE ZAKOŃCZONE!")
            self.finished_all.emit(self.save_path)

        except Exception as e:
            import traceback
            self.error_occurred.emit(str(e) + "\n" + traceback.format_exc())