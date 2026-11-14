import matplotlib.pyplot as plt
from PySide6.QtWidgets import QTableWidgetItem, QMessageBox
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

class BacktesterUIHelper:
    """Klasa pomocnicza zarządzająca aktualizacją tabel wyników Bota w UI"""
    
    @staticmethod
    def populate_table(table_widget, trade_history):
        """Wpisuje historię transakcji prosto do głównej tabeli UI."""
        table_widget.setRowCount(len(trade_history))
        for row_idx, trade in enumerate(trade_history):
            item_id = QTableWidgetItem(str(trade['id']))
            item_type = QTableWidgetItem(trade['type'])
            item_signal = QTableWidgetItem(trade['signal'])
            item_date = QTableWidgetItem(trade['date'])
            item_price = QTableWidgetItem(f"{trade['price']:.5f}")
            item_qty = QTableWidgetItem(f"{trade['qty']:.5f}")
            
            if trade['profit'] is not None:
                item_profit = QTableWidgetItem(f"{trade['profit']:.2f}")
                if trade['profit'] > 0: item_profit.setForeground(Qt.green)
                elif trade['profit'] < 0: item_profit.setForeground(Qt.red)
            else:
                item_profit = QTableWidgetItem("-")

            is_yellow = trade.get('is_yellow', False)
            is_white = "biała świeca" in str(trade.get('signal', '')).lower()

            bg_color = None
            text_color = None

            if is_white:
                bg_color = QColor(100, 100, 100)
                text_color = QColor(0, 0, 0)
                if trade['profit'] is not None:
                    item_profit.setForeground(QColor(0, 100, 0) if trade['profit'] > 0 else QColor(150, 0, 0))

            elif is_yellow:
                bg_color = QColor(100, 80, 0)
                text_color = QColor(255, 215, 0)
                
                if trade['profit'] is not None:
                    item_profit.setForeground(QColor(0, 255, 0) if trade['profit'] > 0 else QColor(255, 100, 100))

            items = (item_id, item_type, item_signal, item_date, item_price, item_qty, item_profit)
            if bg_color:
                for item in items:
                    item.setBackground(bg_color)
                    if text_color and item != item_profit: 
                        item.setForeground(text_color)
                
            for col_idx, item in enumerate(items):
                table_widget.setItem(row_idx, col_idx, item)

    @staticmethod
    def populate_summary(summary_table, silnik, exec_time, initial_capital_str):
        """Wypełnia główną tabelę podsumowującą danymi z bota (lewa strona)."""
        tv_stats = silnik.get_summary_table()
        
        try:
            init_cap = float(initial_capital_str)
        except:
            init_cap = 100000.0

        running_profit = 0.0
        max_dd = 0.0
        total_profit = 0.0
        completed_trades = 0
        
        for trade in silnik.trade_history:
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
                    
        avg_profit = total_profit / completed_trades if completed_trades > 0 else 0.0
        recovery_factor = total_profit / max_dd if max_dd > 0 else total_profit
        
        dd_pct = (max_dd / init_cap * 100) if init_cap > 0 else 0.0
        tv_stats["Maksymalne obsunięcie kapitału"] = f"{dd_pct:.2f} %"
        tv_stats["Średni Zysk na Transakcję"] = round(avg_profit, 2)
        tv_stats["Wskaźnik Odbudowy"] = round(recovery_factor, 2)
        tv_stats["Czas wykonania"] = f"{exec_time:.3f} s"
        
        summary_table.setRowCount(len(tv_stats))
        for row_idx, (name, val) in enumerate(tv_stats.items()):
            item_name = QTableWidgetItem(name)
            item_val = QTableWidgetItem(str(val))
            
            item_val.setTextAlignment(Qt.AlignCenter)
            font = item_name.font()
            font.setBold(True)
            item_name.setFont(font)
            
            # Kolorowanie
            if "Wygrane" in name and name != "Procent Wygranych":
                item_name.setForeground(Qt.green); item_val.setForeground(Qt.green)
            elif "Straty" in name and not name.startswith("Serie") and name != "Aktualna Seria Strat":
                item_name.setForeground(Qt.red); item_val.setForeground(Qt.red)
            elif "Serie po" in name or name == "Aktualna Seria Strat":
                orange_color = QColor(255, 165, 0)
                item_name.setForeground(orange_color); item_val.setForeground(orange_color)
            elif name in ["Zysk Netto", "Średni Zysk na Transakcję", "Recovery Factor"]:
                item_val.setFont(font)
                if name != "Wskaźnik Odbudowy":
                    item_val.setText(f"{val} $")
                try:
                    if float(val) > 0:
                        item_name.setForeground(Qt.green); item_val.setForeground(Qt.green)
                    elif float(val) < 0:
                        item_name.setForeground(Qt.red); item_val.setForeground(Qt.red)
                except: pass
            elif name in ["Maksymalne obsunięcie kapitału", "Maksumalne obsuniecie kapitalu", "Max Drawdown (DD)"]:
                item_val.setFont(font)
                alert_color = QColor(255, 100, 100) 
                item_name.setForeground(alert_color)
                item_val.setForeground(alert_color)
            
            summary_table.setItem(row_idx, 0, item_name)
            summary_table.setItem(row_idx, 1, item_val)

    @staticmethod
    def show_equity_chart(silnik, initial_capital_str):
        """Generuje interaktywny wykres kapitału (nie blokuje wątku)"""
        try:
            equity = float(initial_capital_str)
        except:
            equity = 100000.0

        equity_curve = [equity]
        dates = ["Start"] 

        for trade in silnik.trade_history:
            if trade.get('profit') is not None:
                equity += float(trade['profit'])
                equity_curve.append(equity)
                dates.append(trade['date'])

        plt.style.use('dark_background')
        fig, ax = plt.subplots(figsize=(10, 6))
        fig.canvas.manager.set_window_title('Analiza Ryzyka - Krzywa Kapitału')
        
        line, = ax.plot(equity_curve, color='#00e676', linewidth=2.5)
        
        ax.set_title("Krzywa Aktualnego Kapitału", fontsize=14, fontweight='bold', pad=15)
        ax.set_xlabel("Numer Transakcji")
        ax.set_ylabel("Stan Konta ($)")
        ax.grid(color='#2b2b36', linestyle='--', linewidth=0.5)

        annot = ax.annotate(
            "", xy=(0,0), xytext=(15, 15),
            textcoords="offset points",
            bbox=dict(boxstyle="round4,pad=0.5", fc="#22222b", ec="#3b82f6", lw=1.5),
            color="white", fontsize=10, fontweight="bold",
            arrowprops=dict(arrowstyle="->", color="#3b82f6")
        )
        annot.set_visible(False)

        def update_annot(ind):
            x, y = line.get_data()
            index = ind["ind"][0]
            annot.xy = (x[index], y[index])
            
            text = f"Data: {dates[index]}\nKapitał: {y[index]:.2f} $"
            annot.set_text(text)
            
            xlim = ax.get_xlim()
            if x[index] > (xlim[0] + xlim[1]) / 2:
                annot.set_position((-15, 15)) 
                annot.set_ha('right')         
            else:
                annot.set_position((15, 15))  
                annot.set_ha('left')          

        def hover(event):
            vis = annot.get_visible()
            if event.inaxes == ax:
                cont, ind = line.contains(event)
                if cont:
                    update_annot(ind)
                    annot.set_visible(True)
                    fig.canvas.draw_idle()
                else:
                    if vis:
                        annot.set_visible(False)
                        fig.canvas.draw_idle()

        fig.canvas.mpl_connect("motion_notify_event", hover)
        plt.tight_layout()
        plt.show()

    @staticmethod
    def setup_tables(main_center_panel, window, trigger_equity_chart_callback):
        """Konfiguruje nagłówki i wygląd obu tabel w środkowym panelu."""
        from PySide6.QtWidgets import QVBoxLayout, QPushButton, QTableWidget, QHeaderView
        
        center_layout = QVBoxLayout(main_center_panel)

        btn_show_dd = QPushButton("📈 Pokaż Wykres Kapitału")
        btn_show_dd.setObjectName("btnGreen")
        btn_show_dd.clicked.connect(trigger_equity_chart_callback)
        center_layout.addWidget(btn_show_dd)
        
        summary_table = QTableWidget()
        summary_table.setColumnCount(2)
        summary_table.setHorizontalHeaderLabels(["Statystyka", "Wartość"])
        summary_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        summary_table.setEditTriggers(QTableWidget.NoEditTriggers)
        summary_table.verticalHeader().setVisible(False)
        summary_table.setMaximumHeight(350) 
        center_layout.addWidget(summary_table)

        table_widget = QTableWidget()
        table_widget.setColumnCount(7)
        table_widget.setHorizontalHeaderLabels([
            "Nr", "Typ", "Sygnał", "Data i godzina", "Cena", "Ilość", "Zysk/Strata ($)"
        ])
        table_widget.verticalHeader().setVisible(False)
        table_widget.setEditTriggers(QTableWidget.NoEditTriggers)

        header = table_widget.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setStretchLastSection(True)
        table_widget.setWordWrap(True)

        center_layout.addWidget(table_widget)
        
        return summary_table, table_widget, btn_show_dd