import os
import json
from datetime import datetime
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QPushButton, QTreeWidget, 
                               QTreeWidgetItem, QTableWidget, QTableWidgetItem, 
                               QHeaderView, QLabel, QMessageBox)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

# Importujemy helper z Optymalizatora, żeby przycisk "Kopiuj" działał od razu!
from optimizer_ui import OptimizerUIHelper

class QueueResultsUI(QWidget):
    def __init__(self, app_instance):
        super().__init__()
        self.app = app_instance
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        
        self.btn_refresh = QPushButton("🔄 Odśwież i załaduj wyniki z nocy")
        self.btn_refresh.setObjectName("btnOpt") # Użyje Twojego fioletowego stylu
        self.btn_refresh.clicked.connect(self.load_results)
        layout.addWidget(self.btn_refresh)
        
        # --- GŁÓWNE DRZEWO KASKADOWE ---
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True) # Ukrywamy nagłówek, żeby wyglądało jak czysta lista akordeonowa
        self.tree.setStyleSheet("""
            QTreeWidget { 
                background-color: #1a1a21; 
                border: 1px solid #2b2b36; 
                border-radius: 8px; 
                color: #d1d5db; 
                font-size: 14px; 
            }
            QTreeWidget::item { 
                padding: 8px; 
                border-bottom: 1px solid #2b2b36; 
            }
            QTreeWidget::item:selected { 
                background-color: #2962ff; 
                color: white; 
            }
        """)
        layout.addWidget(self.tree)

    def load_results(self):
        """Czyta plik JSON i buduje strukturę drzewa"""
        self.tree.clear()
        file_path = os.path.join(self.app.get_app_dir(), "queue_results.json")
        
        if not os.path.exists(file_path):
            QMessageBox.information(self, "Brak wyników", "Nie znaleziono pliku wyników. Uruchom najpierw kolejkowanie!")
            return
            
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                all_results = json.load(f)
                
            # Jako że JSON to słownik, bierzemy datę modyfikacji pliku jako główny "Korzeń" (Data)
            mod_time = os.path.getmtime(file_path)
            date_str = datetime.fromtimestamp(mod_time).strftime('%Y-%m-%d %H:%M')
            
            # 1. POZIOM: DATA
            root_item = QTreeWidgetItem([f"📅 Sesja Kolejkowania z dnia: {date_str}"])
            font = root_item.font(0)
            font.setBold(True)
            font.setPointSize(12)
            root_item.setFont(0, font)
            self.tree.addTopLevelItem(root_item)
            
            # 2. POZIOM: PARAMETRY (np. godzina 8:00 2 świece)
            for combo_name, top_strategies in all_results.items():
                combo_item = QTreeWidgetItem([f"⏱️ {combo_name}"])
                combo_font = combo_item.font(0)
                combo_font.setBold(True)
                combo_item.setFont(0, combo_font)
                root_item.addChild(combo_item)
                
                # 3. POZIOM: TABELA (Pusty widget, w który wklejamy prawdziwą tabelę)
                table_container = QTreeWidgetItem()
                combo_item.addChild(table_container)
                
                # Renderowanie tabeli 1:1 jak w Optymalizatorze
                table_widget = self.create_results_table(top_strategies)
                
                # Wstrzyknięcie tabeli do drzewa
                self.tree.setItemWidget(table_container, 0, table_widget)
                
                # Ustawiamy na sztywno wysokość kontenera, żeby tabela nie była ucięta
                row_height = 45 # Średnia wysokość rzędu
                header_height = 35
                base_height = header_height + (len(top_strategies) * row_height) + 15
                table_widget.setMinimumHeight(base_height)
                table_container.setSizeHint(0, table_widget.sizeHint())

            # Rozwijamy od razu pierwszą zakładkę z datą
            root_item.setExpanded(True) 
            
        except Exception as e:
            import traceback
            QMessageBox.critical(self, "Błąd", f"Nie udało się wczytać wyników:\n{str(e)}\n{traceback.format_exc()}")

    def create_results_table(self, results):
        """Generuje tabelę dokładnie taką samą jak w zakładce Optymalizatora AI"""
        from PySide6.QtWidgets import QTableWidget, QTableWidgetItem, QHeaderView, QLabel, QPushButton
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QColor
        from optimizer_ui import OptimizerUIHelper
        
        table = QTableWidget()
        table.setColumnCount(7) 
        table.setHorizontalHeaderLabels([
            "Kapitał Początkowy", "Max obsuniecie", "Średni Zysk", 
            "Win Rate", "Główne i EOD (TP/SL)", "Kapitał Końcowy", "Kopiuj"
        ])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeToContents)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.setStyleSheet("background-color: #121215; border: none;") 
        
        table.setRowCount(len(results))
        for row, res in enumerate(results):
            
            item_init = QTableWidgetItem(f"{res.get('full_init_cap', 0):.2f} $")
            item_dd = QTableWidgetItem(f"{res.get('full_dd_pct', 0):.2f} %")
            item_dd.setForeground(QColor(255, 100, 100))
            
            item_avg = QTableWidgetItem(f"{res.get('full_avg_profit', 0):.2f} $")
            item_avg.setForeground(QColor(0, 255, 0) if res.get('full_avg_profit', 0) > 0 else QColor(255, 0, 0))
            
            item_wr = QTableWidgetItem(f"{res.get('full_win_rate', 0):.2f} %")
            item_wr.setTextAlignment(Qt.AlignCenter)
            
            # --- POPRAWIONY, PANCERNY KOD ---
            wl_str = str(res.get('full_tp_sl', '-/-|-/-'))
            if "|" in wl_str:
                glowne_str, eod_str = wl_str.split("|", 1) # ,1 gwarantuje max 1 podział
                
                # Bezpieczne dzielenie głownych
                glowne_zielone, glowne_czerwone = glowne_str.split("/") if "/" in glowne_str else (glowne_str, "-")
                
                # Bezpieczne dzielenie EOD
                eod_zielone, eod_czerwone = eod_str.split("/") if "/" in eod_str else (eod_str, "-")
            else:
                glowne_zielone, glowne_czerwone, eod_zielone, eod_czerwone = "-", "-", "-", "-"
            # ----------------------------------
            
            # Użyj bezpiecznego pobierania tekstów z inputów:
            try:
                tp_raw = float(res['params'].get('take_profit', self.app.window.input_take_profit.text() or 0))
                sl_raw = float(res['params'].get('stop_loss', self.app.window.input_stop_loss.text() or 0))
                entry_dist = float(res['params'].get('first_trade_percent', self.app.window.input_first_trade_percent.text() or 0))
            except ValueError:
                tp_raw, sl_raw, entry_dist = 0, 0, 0
                
            real_tp = tp_raw - entry_dist
            real_sl = sl_raw + entry_dist
            
            html_text = f"""
            <div style='text-align: center;'>
                <span style='color: #00e676; font-weight: bold; font-size: 14px;'>{glowne_zielone}</span>
                <span style='color: #9ca3af; font-weight: bold; font-size: 14px;'> / </span>
                <span style='color: #ff4444; font-weight: bold; font-size: 14px;'>{glowne_czerwone}</span>
                <span style='color: #9ca3af; font-size: 13px;'> &nbsp; i &nbsp; </span>
                <span style='color: #a7f3d0; font-weight: bold; font-size: 12px;'>{eod_zielone}</span>
                <span style='color: #9ca3af; font-weight: bold; font-size: 12px;'> / </span>
                <span style='color: #fca5a5; font-weight: bold; font-size: 12px;'>{eod_czerwone}</span>
                <span style='color: #9ca3af; font-size: 13px;'> &nbsp; i &nbsp; </span>
                <span style='color: #3b82f6; font-weight: bold; font-size: 13px;'>{real_tp:g}% / {real_sl:g}%</span>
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
            
            btn_copy = QPushButton("📥 Kopiuj")
            btn_copy.setObjectName("btnCopy")
            btn_copy.setCursor(Qt.PointingHandCursor)
            btn_copy.clicked.connect(lambda checked=False, p=res['params']: OptimizerUIHelper.apply_optimized_settings(self.app, p))

            table.setItem(row, 0, item_init)
            table.setItem(row, 1, item_dd)
            table.setItem(row, 2, item_avg)
            table.setItem(row, 3, item_wr)
            table.setItem(row, 4, dummy_item)
            table.setCellWidget(row, 4, lbl_tpsl)
            table.setItem(row, 5, item_final)
            table.setCellWidget(row, 6, btn_copy)
            
        return table