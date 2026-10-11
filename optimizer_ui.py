from PySide6.QtWidgets import (QVBoxLayout, QHBoxLayout, QPushButton, QLabel, 
                               QTableWidget, QTableWidgetItem, QHeaderView, 
                               QScrollArea, QFrame, QWidget, QFormLayout, 
                               QCheckBox, QLineEdit, QProgressBar, QMessageBox, QApplication)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

class OptimizerUIHelper:
    """Moduł odpowiedzialny za wygląd i działanie zakładki 'Optymalizator AI'"""

    @staticmethod
    def setup_ui(main_opt_panel, app):
        main_layout = QVBoxLayout(main_opt_panel)
        main_layout.setSpacing(10)
        
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        
        scroll_content = QWidget()
        layout = QVBoxLayout(scroll_content)
        layout.setSpacing(15)
        
        top_layout = QHBoxLayout()
        form_layout = QFormLayout()
        
        app.input_n_trials = QLineEdit("500")
        form_layout.addRow("Liczba prób:", app.input_n_trials)
        
        app.input_min_trades = QLineEdit("100")
        form_layout.addRow("Min. liczba transakcji:", app.input_min_trades)
        
        top_layout.addLayout(form_layout)
        top_layout.addStretch()
        layout.addLayout(top_layout)
        
        lbl = QLabel("Wybierz parametry do optymalizacji (Min / Max / Krok):")
        lbl.setObjectName("sectionHeader")
        layout.addWidget(lbl)
        
        app.opt_ui_elements = {}
        
        def add_opt_row(label, param_key, def_min, def_max, def_step):
            row_layout = QHBoxLayout()
            chk = QCheckBox(label)
            inp_min = QLineEdit(def_min)
            inp_max = QLineEdit(def_max)
            inp_step = QLineEdit(def_step)
            
            inp_min.setFixedWidth(60)
            inp_max.setFixedWidth(60)
            inp_step.setFixedWidth(60)
            
            row_layout.addWidget(chk)
            row_layout.addWidget(QLabel("Min:"))
            row_layout.addWidget(inp_min)
            row_layout.addWidget(QLabel("Max:"))
            row_layout.addWidget(inp_max)
            row_layout.addWidget(QLabel("Krok:"))
            row_layout.addWidget(inp_step)
            row_layout.addStretch()
            
            layout.addLayout(row_layout)
            app.opt_ui_elements[param_key] = (chk, inp_min, inp_max, inp_step)
        
        add_opt_row("Godzina startu", "start_hour", "8", "12", "1")
        add_opt_row("Minuta startu", "start_minute", "0", "45", "5")
        add_opt_row("Liczba świec do kanału", "candle_count", "1", "6", "1")
        add_opt_row("Czas trwania kanału (min)", "channel_duration", "240", "480", "60")
        add_opt_row("Min. wysokość kanału", "min_candle_height", "40", "100", "10")
        add_opt_row("Max. wysokość kanału", "max_candle_height", "200", "1000", "100")
        add_opt_row("Dystans 1-szej poz. (%)", "first_trade_percent", "0", "50", "5")
        add_opt_row("Take Profit (%)", "take_profit", "50", "200", "10")
        add_opt_row("Stop Loss (%)", "stop_loss", "0", "100", "10")
        add_opt_row("Dystans 2-giej poz. (%)", "second_trade_percent", "0", "50", "5")
        add_opt_row("Stawka 2-giej poz. (% 1-szej)", "second_trade_stake", "0", "100", "10")
        add_opt_row("Godzina zamknięcia (EOD)", "close_hour", "20", "23", "1")
        add_opt_row("Godzina zamknięcia (Piątek)", "friday_close_hour", "20", "23", "1")
        add_opt_row("Mnożnik po 1 stracie", "multiplier_1", "1", "4", "1")
        add_opt_row("Mnożnik po 2 stratach", "multiplier_2", "1", "4", "1")
        add_opt_row("Mnożnik po 3 stratach", "multiplier_3", "1", "4", "1")
        add_opt_row("Mnożnik po 4 stratach", "multiplier_4", "1", "4", "1")
        add_opt_row("Mnożnik po 5 stratach", "multiplier_5", "1", "4", "1")

        layout.addStretch() 
        scroll.setWidget(scroll_content)
        main_layout.addWidget(scroll) 
        
        app.opt_progress = QProgressBar()
        app.opt_progress.setValue(0)
        app.opt_progress.setTextVisible(True)
        app.opt_progress.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(app.opt_progress)
        
        app.btn_start_opt = QPushButton("🤖 URUCHOM SZTUCZNĄ INTELIGENCJĘ")
        app.btn_start_opt.setObjectName("btnOpt")
        app.btn_start_opt.clicked.connect(app.start_optimization)
        main_layout.addWidget(app.btn_start_opt)
        
        app.opt_results_table = QTableWidget()
        app.opt_results_table.setColumnCount(7) 
        app.opt_results_table.setHorizontalHeaderLabels([
            "Kapitał Początkowy", 
            "Max obsuniecie od kapitalu poczatkowego", 
            "Średni Zysk", 
            "Win Rate", 
            "Główne i koniec dnia i TP/SL",
            "Kapitał Końcowy", 
            "Kopiuj ustawienia"
        ])
        app.opt_results_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        app.opt_results_table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeToContents)
        app.opt_results_table.setEditTriggers(QTableWidget.NoEditTriggers)
        app.opt_results_table.verticalHeader().setVisible(False)
        app.opt_results_table.setMinimumHeight(200)
        
        main_layout.addWidget(app.opt_results_table)

    @staticmethod
    def on_optimization_finished(app, results):
        app.btn_start_opt.setText("🤖 URUCHOM SZTUCZNĄ INTELIGENCJĘ")
        app.btn_start_opt.setEnabled(True)
        app.opt_progress.setValue(app.opt_progress.maximum())
        
        if not results:
            QMessageBox.information(app.window, "Koniec", "Żadna konfiguracja nie przebiła minimalnego progu transakcji.")
            return
            
        app.opt_results_table.setRowCount(len(results))
        for row, res in enumerate(results):
            item_init = QTableWidgetItem(f"{res.get('full_init_cap', 0):.2f} $")
            
            item_dd = QTableWidgetItem(f"{res.get('full_dd_pct', 0):.2f} %")
            item_dd.setForeground(QColor(255, 100, 100))
            
            item_avg = QTableWidgetItem(f"{res.get('full_avg_profit', 0):.2f} $")
            item_avg.setForeground(QColor(0, 255, 0) if res.get('full_avg_profit', 0) > 0 else QColor(255, 0, 0))
            
            item_wr = QTableWidgetItem(f"{res.get('full_win_rate', 0):.2f} %")
            item_wr.setTextAlignment(Qt.AlignCenter)
            
            wl_str = str(res.get('full_tp_sl', '-|-'))
            if "|" in wl_str:
                glowne_str, eod_str = wl_str.split("|")
                glowne_zielone, glowne_czerwone = glowne_str.split("/")
                eod_zielone, eod_czerwone = eod_str.split("/")
            else:
                glowne_zielone, glowne_czerwone, eod_zielone, eod_czerwone = "-", "-", "-", "-"
            
            tp_raw = float(res['params'].get('take_profit', app.window.input_take_profit.text()))
            sl_raw = float(res['params'].get('stop_loss', app.window.input_stop_loss.text()))
            entry_dist = float(res['params'].get('first_trade_percent', app.window.input_first_trade_percent.text()))
            
            real_tp = tp_raw - entry_dist
            real_sl = sl_raw + entry_dist
            
            html_text = f"""
            <div style='text-align: center;'>
                <span title='Główne Wygrane' style='color: #00e676; font-weight: bold; font-size: 14px;'>{glowne_zielone}</span>
                <span style='color: #9ca3af; font-weight: bold; font-size: 14px;'> / </span>
                <span title='Główne Straty' style='color: #ff4444; font-weight: bold; font-size: 14px;'>{glowne_czerwone}</span>
                <span style='color: #9ca3af; font-size: 13px;'> &nbsp; i &nbsp; </span>
                <span title='Wygrane EOD' style='color: #a7f3d0; font-weight: bold; font-size: 12px;'>{eod_zielone}</span>
                <span style='color: #9ca3af; font-weight: bold; font-size: 12px;'> / </span>
                <span title='Straty EOD' style='color: #fca5a5; font-weight: bold; font-size: 12px;'>{eod_czerwone}</span>
                <span style='color: #9ca3af; font-size: 13px;'> &nbsp; i &nbsp; </span>
                <span title='Rzeczywisty TP / SL' style='color: #3b82f6; font-weight: bold; font-size: 13px;'>{real_tp:g}% / {real_sl:g}%</span>
            </div>
            """
            lbl_tpsl = QLabel(html_text)
            lbl_tpsl.setAlignment(Qt.AlignCenter)
            
            dummy_item = QTableWidgetItem() 
            dummy_item.setData(Qt.UserRole, res.get('params', {})) 
            
            final_cap = res.get('full_final_cap', 0)
            item_final = QTableWidgetItem(f"{final_cap:.2f} $")
            font = item_final.font()
            font.setBold(True)
            item_final.setFont(font)
            item_final.setForeground(QColor(0, 255, 0) if final_cap > res.get('full_init_cap', 0) else QColor(255, 0, 0))
            
            btn_copy = QPushButton("📥 Skopiuj do ustawień")
            btn_copy.setObjectName("btnCopy")
            btn_copy.setCursor(Qt.PointingHandCursor)
            # Użycie parametru nazwanego w lambda zapobiega problemom z "late binding" (Późne powiązanie w pętli for)
            btn_copy.clicked.connect(lambda checked=False, p=res['params']: OptimizerUIHelper.apply_optimized_settings(app, p))

            app.opt_results_table.setItem(row, 0, item_init)
            app.opt_results_table.setItem(row, 1, item_dd)
            app.opt_results_table.setItem(row, 2, item_avg)
            app.opt_results_table.setItem(row, 3, item_wr)
            app.opt_results_table.setItem(row, 4, dummy_item)
            app.opt_results_table.setCellWidget(row, 4, lbl_tpsl)
            app.opt_results_table.setItem(row, 5, item_final)
            app.opt_results_table.setCellWidget(row, 6, btn_copy)
            
        QMessageBox.information(app.window, "Sukces!", "Optymalizacja zakończona! Koniecznie porównaj Zysk z Treningu z Zyskiem OOS.")

    @staticmethod
    def apply_optimized_settings(app, params):
        # 1. Dokładne mapowanie pól z settings_ui.py
        mapping = {
            "start_hour": app.window.input_start_hour,
            "start_minute": app.window.input_start_minute,
            "symbol": app.window.input_symbol,  # <--- TICKER DODANY!
            "channel_duration": app.window.input_channel_duration,
            "min_candle_height": app.window.input_min_candle_height,
            "max_candle_height": app.window.input_max_candle_height,
            "first_trade_percent": app.window.input_first_trade_percent,
            "take_profit": app.window.input_take_profit,
            "stop_loss": app.window.input_stop_loss,
            "second_trade_percent": app.window.input_second_trade_percent,
            "second_trade_stake": app.window.input_second_trade_stake,
            "close_hour": app.window.input_close_hour,
            "friday_close_hour": app.window.input_friday_close_hour,
            "multiplier_1": app.window.input_multiplier_1,
            "multiplier_2": app.window.input_multiplier_2,
            "multiplier_3": app.window.input_multiplier_3,
            "multiplier_4": app.window.input_multiplier_4,
            "multiplier_5": app.window.input_multiplier_5,
        }

        # 2. Wklejanie danych do interfejsu
        for key, value in params.items():
            if key in mapping:
                mapping[key].setText(str(value))
                
            # Specjalna obsługa rozwijanej listy dla liczby świec
            elif key == "candle_count":
                for i in range(app.window.combo_candle_count.count()):
                    if str(value) in app.window.combo_candle_count.itemText(i):
                        app.window.combo_candle_count.setCurrentIndex(i)
                        break
                        
            # Specjalna obsługa rozwijanej listy dla interwału (Timeframe)
            elif key == "timeframe":
                for i in range(app.window.combo_timeframe.count()):
                    if str(value) == app.window.combo_timeframe.itemText(i):
                        app.window.combo_timeframe.setCurrentIndex(i)
                        break

        # 3. Kopiowanie do schowka systemowego
        formatted_params = "\n".join([f"{k}: {v}" for k, v in params.items()])
        from PySide6.QtWidgets import QApplication, QMessageBox
        clipboard = QApplication.clipboard()
        clipboard.setText(formatted_params)
        
        QMessageBox.information(
            app.window, 
            "Zastosowano!", 
            "Parametry zostały wczytane do Głównej Zakładki\nMożesz teraz od razu kliknąć 'START BACKTESTU'."
        )
        app.tabs.setCurrentIndex(0)