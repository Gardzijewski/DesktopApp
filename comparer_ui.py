import pandas as pd
from PySide6.QtWidgets import (QVBoxLayout, QHBoxLayout, QPushButton, QLabel, 
                               QTableWidget, QTableWidgetItem, QHeaderView, 
                               QFileDialog, QMessageBox)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from comparer import Comparer

class ComparerUIHelper:
    """Moduł odpowiedzialny za wygląd i działanie zakładki 'Porównywarka TV'"""
    
    @staticmethod
    def setup_ui(main_right_panel, app):
        right_layout = QVBoxLayout(main_right_panel)

        app.btn_load_csv = QPushButton("1. Załącz plik CSV z TradingView")
        # Zauważ użycie lambda: przekazujemy instancję naszej aplikacji (app) do funkcji
        app.btn_load_csv.clicked.connect(lambda: ComparerUIHelper.load_tv_file(app))
        right_layout.addWidget(app.btn_load_csv)

        app.lbl_file_path = QLabel("Brak załączonego pliku")
        app.lbl_file_path.setWordWrap(True)
        app.lbl_file_path.setStyleSheet("color: #aaaaaa; margin-bottom: 10px;")
        right_layout.addWidget(app.lbl_file_path)

        app.btn_compare = QPushButton("2. Porównaj Wyniki")
        app.btn_compare.clicked.connect(lambda: ComparerUIHelper.run_comparison(app))
        right_layout.addWidget(app.btn_compare)

        app.compare_stats_table = QTableWidget()
        app.compare_stats_table.setColumnCount(2)
        app.compare_stats_table.setHorizontalHeaderLabels(["Porównanie", "Wynik"])
        app.compare_stats_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        app.compare_stats_table.setEditTriggers(QTableWidget.NoEditTriggers)
        app.compare_stats_table.verticalHeader().setVisible(False)
        app.compare_stats_table.setMaximumHeight(85)
        right_layout.addWidget(app.compare_stats_table)

        lbl_mismatches = QLabel("Wizualizacja rozjazdów: TradingView vs Bot")
        lbl_mismatches.setStyleSheet("font-weight: bold; margin-top: 10px; color: #ffaa00; font-size: 14px;")
        right_layout.addWidget(lbl_mismatches)

        tables_layout = QHBoxLayout()
        
        # Tabela TV
        app.tv_mismatch_table = QTableWidget()
        app.tv_mismatch_table.setColumnCount(5)
        app.tv_mismatch_table.setHorizontalHeaderLabels(["TV Sygnał", "Data", "Cena", "Ilość", "Zysk ($)"])
        tv_header = app.tv_mismatch_table.horizontalHeader()
        tv_header.setSectionResizeMode(QHeaderView.Interactive)
        tv_header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        tv_header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        tv_header.setSectionResizeMode(2, QHeaderView.Stretch)
        tv_header.setSectionResizeMode(3, QHeaderView.Stretch)
        tv_header.setSectionResizeMode(4, QHeaderView.Stretch)
        app.tv_mismatch_table.setEditTriggers(QTableWidget.NoEditTriggers)
        app.tv_mismatch_table.verticalHeader().setVisible(False)
        app.tv_mismatch_table.setWordWrap(True)
        
        # Tabela Bota
        app.bot_mismatch_table = QTableWidget()
        app.bot_mismatch_table.setColumnCount(5)
        app.bot_mismatch_table.setHorizontalHeaderLabels(["Bot Sygnał", "Data", "Cena", "Ilość", "Zysk ($)"])
        bot_header = app.bot_mismatch_table.horizontalHeader()
        bot_header.setSectionResizeMode(QHeaderView.Interactive)
        bot_header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        bot_header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        bot_header.setSectionResizeMode(2, QHeaderView.Stretch)
        bot_header.setSectionResizeMode(3, QHeaderView.Stretch)
        bot_header.setSectionResizeMode(4, QHeaderView.Stretch)
        app.bot_mismatch_table.setEditTriggers(QTableWidget.NoEditTriggers)
        app.bot_mismatch_table.verticalHeader().setVisible(False)
        app.bot_mismatch_table.setWordWrap(True)

        tables_layout.addWidget(app.tv_mismatch_table)
        tables_layout.addWidget(app.bot_mismatch_table)
        right_layout.addLayout(tables_layout)

        app.bot_mismatch_table.itemClicked.connect(lambda item: ComparerUIHelper.show_candle_details(app, item))
        
        app.btn_export_excel = QPushButton("💾 Eksportuj rozjazdy do Excela")
        app.btn_export_excel.setObjectName("btnGreen")
        app.btn_export_excel.clicked.connect(lambda: ComparerUIHelper.export_mismatches(app))
        app.btn_export_excel.setVisible(False)
        right_layout.addWidget(app.btn_export_excel)

    @staticmethod
    def load_tv_file(app):
        file_path, _ = QFileDialog.getOpenFileName(app.window, "Wybierz plik CSV", "", "CSV Files (*.csv)")
        if file_path:
            app.tv_file_path = file_path
            app.lbl_file_path.setText(f"Plik: {file_path.split('/')[-1]}")

    @staticmethod
    def run_comparison(app):
        if not hasattr(app, 'tv_file_path') or not app.tv_file_path:
            QMessageBox.warning(app.window, "Błąd", "Najpierw załącz plik CSV z TradingView!")
            return
            
        is_second_mode = (app.window.combo_position_mode.currentText() == "Tylko Drugie Pozycje")
        
        if is_second_mode:
            if not hasattr(app, 'second_silnik') or not app.second_silnik.trade_history:
                QMessageBox.warning(app.window, "Błąd", "Najpierw odpal backtest bota w trybie Drugich Pozycji (START), żeby mieć z czym porównać!")
                return
            target_history = app.second_silnik.trade_history
        else:
            if not hasattr(app, 'silnik') or not app.silnik.trade_history:
                QMessageBox.warning(app.window, "Błąd", "Najpierw odpal backtest bota w trybie Pierwszych Pozycji (START), żeby mieć z czym porównać!")
                return
            target_history = app.silnik.trade_history
            
        try:
            comparer = Comparer()
            
            if is_second_mode:
                zgodnosc_pct, odd_trades = comparer.SecondCompare(target_history, app.tv_file_path)
            else:
                zgodnosc_pct, odd_trades = comparer.Compare(target_history, app.tv_file_path)
            
            app.last_odd_trades = odd_trades
            app.btn_export_excel.setVisible(len(odd_trades) > 0)
            
            app.compare_stats_table.setRowCount(2)
            app.compare_stats_table.setItem(0, 0, QTableWidgetItem(f"Zgodność (%) - {'Drugie Pozycje' if is_second_mode else 'Pierwsze Pozycje'}"))
            item_pct = QTableWidgetItem(f"{zgodnosc_pct:.2f} %")
            item_pct.setTextAlignment(Qt.AlignCenter)
            item_pct.setForeground(Qt.green if zgodnosc_pct == 100 else Qt.red)
            app.compare_stats_table.setItem(0, 1, item_pct)
            
            app.compare_stats_table.setItem(1, 0, QTableWidgetItem("Błędnych transakcji"))
            item_odd = QTableWidgetItem(str(len(odd_trades)))
            item_odd.setTextAlignment(Qt.AlignCenter)
            item_odd.setForeground(Qt.red if len(odd_trades) > 0 else Qt.green)
            app.compare_stats_table.setItem(1, 1, item_odd)
            
            app.tv_mismatch_table.setRowCount(len(odd_trades))
            app.bot_mismatch_table.setRowCount(len(odd_trades))
            
            for row_idx, trade_pair in enumerate(odd_trades):
                tv = trade_pair["tv"]
                app.tv_mismatch_table.setItem(row_idx, 0, QTableWidgetItem(str(tv['signal'])))
                app.tv_mismatch_table.setItem(row_idx, 1, QTableWidgetItem(str(tv['date'])))
                app.tv_mismatch_table.setItem(row_idx, 2, QTableWidgetItem(f"{float(tv['price']):.5f}" if pd.notna(tv['price']) else "-"))
                app.tv_mismatch_table.setItem(row_idx, 3, QTableWidgetItem(f"{float(tv['qty']):.5f}" if pd.notna(tv['qty']) else "-"))
                
                if tv['profit'] is not None and pd.notna(tv['profit']):
                    item_profit = QTableWidgetItem(f"{float(tv['profit']):.2f}")
                    item_profit.setForeground(Qt.green if float(tv['profit']) > 0 else Qt.red)
                else:
                    item_profit = QTableWidgetItem("-")
                app.tv_mismatch_table.setItem(row_idx, 4, item_profit)

                bot = trade_pair["bot"]
                if bot:
                    is_yellow = bot.get("is_yellow", False)
                    signal_str = f"🟨 {bot['signal']}" if is_yellow else str(bot['signal'])
                    
                    item_signal = QTableWidgetItem(signal_str)
                    item_signal.setData(Qt.UserRole, bot)
                    item_date = QTableWidgetItem(str(bot['date']))
                    item_price = QTableWidgetItem(f"{bot['price']:.5f}" if bot['price'] is not None else "-")
                    item_qty = QTableWidgetItem(f"{bot['qty']:.5f}" if bot['qty'] is not None else "-")
                    
                    if bot['profit'] is not None:
                        item_profit = QTableWidgetItem(f"{bot['profit']:.2f}")
                        if not is_yellow:
                            item_profit.setForeground(Qt.green if float(bot['profit']) > 0 else Qt.red)
                    else:
                        item_profit = QTableWidgetItem("-")

                    if is_yellow:
                        yellow_bg = QColor(60, 50, 0)
                        yellow_text = QColor(255, 215, 0)
                        for item in (item_signal, item_date, item_price, item_qty, item_profit):
                            item.setBackground(yellow_bg)
                            item.setForeground(yellow_text)

                    app.bot_mismatch_table.setItem(row_idx, 0, item_signal)
                    app.bot_mismatch_table.setItem(row_idx, 1, item_date)
                    app.bot_mismatch_table.setItem(row_idx, 2, item_price)
                    app.bot_mismatch_table.setItem(row_idx, 3, item_qty)
                    app.bot_mismatch_table.setItem(row_idx, 4, item_profit)

                    mismatch_bg = QColor(255, 60, 60, 70) 
                    for col in range(3):
                        tv_itm = app.tv_mismatch_table.item(row_idx, col)
                        bot_itm = app.bot_mismatch_table.item(row_idx, col)
                        if tv_itm and bot_itm:
                            tv_text = tv_itm.text().strip()
                            bot_text = bot_itm.text().replace("🟨 ", "").strip()
                            is_mismatch = False
                            try:
                                if float(tv_text) != float(bot_text): is_mismatch = True
                            except ValueError:
                                if tv_text != bot_text: is_mismatch = True
                            if is_mismatch:
                                tv_itm.setBackground(mismatch_bg)
                                bot_itm.setBackground(mismatch_bg)
                else:
                    for col in range(5):
                        empty_item = QTableWidgetItem("BRAK AKCJI BOTA")
                        empty_item.setForeground(QColor(100, 100, 100))
                        app.bot_mismatch_table.setItem(row_idx, col, empty_item)
                
        except Exception as e:
            QMessageBox.critical(app.window, "Błąd Porównania", f"Wystąpił błąd:\n{str(e)}")

    @staticmethod
    def export_mismatches(app):
        if not hasattr(app, 'last_odd_trades') or not app.last_odd_trades:
            QMessageBox.information(app.window, "Info", "Brak błędnych transakcji do wyeksportowania.")
            return

        file_path, _ = QFileDialog.getSaveFileName(app.window, "Zapisz raport rozjazdów", "Raport_Rozjazdow.xlsx", "Excel Files (*.xlsx);;CSV Files (*.csv)")
        if not file_path: return

        data = []
        for i, trade_pair in enumerate(app.last_odd_trades, 1):
            tv = trade_pair.get("tv", {})
            bot = trade_pair.get("bot")
            if bot is None: bot = {"signal": "BRAK AKCJI", "date": "-", "price": "-", "profit": "-"}

            data.append({
                "Nr": i, "TV Sygnał": tv.get("signal", ""), "TV Data": tv.get("date", ""),
                "TV Cena": tv.get("price", ""), "TV Zysk ($)": tv.get("profit", ""), "---": "|",
                "BOT Sygnał": bot.get("signal", ""), "BOT Data": bot.get("date", ""),
                "BOT Cena": bot.get("price", ""), "BOT Zysk ($)": bot.get("profit", "")
            })

        try:
            df = pd.DataFrame(data)
            if file_path.endswith('.xlsx'):
                try: df.to_excel(file_path, index=False)
                except ModuleNotFoundError:
                    QMessageBox.warning(app.window, "Brak biblioteki", "Brakuje modułu 'openpyxl'. Zapisuję jako CSV.")
                    file_path = file_path.replace('.xlsx', '.csv')
                    df.to_csv(file_path, sep=';', index=False, decimal=',')
            else:
                df.to_csv(file_path, sep=';', index=False, decimal=',')
            QMessageBox.information(app.window, "Sukces", f"Zapisano raport:\n{file_path}")
        except Exception as e:
            QMessageBox.critical(app.window, "Błąd Zapisu", f"Błąd:\n{str(e)}")

    @staticmethod
    def show_candle_details(app, item):
        row = item.row()
        signal_item = app.bot_mismatch_table.item(row, 0)
        bot_data = signal_item.data(Qt.UserRole)
        if bot_data:
            open_p = bot_data.get("open_price", "Brak")
            high_p = bot_data.get("high_price", "Brak")
            low_p = bot_data.get("low_price", "Brak")
            close_p = bot_data.get("close_price", "Brak")
            msg = (
                f"Szczegóły wejścia Bota:\nData: {bot_data.get('date', '')}\nSygnał: {bot_data.get('signal', '')}\n\n"
                f"📈 High:  {high_p}\n🟢 Open:  {open_p}\n🔴 Close: {close_p}\n📉 Low:   {low_p}"
            )
            QMessageBox.information(app.window, "Dane Świecy", msg)