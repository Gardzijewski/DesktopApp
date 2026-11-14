import os
import json
from datetime import datetime
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QTreeWidget, 
                               QTreeWidgetItem, QTableWidget, QTableWidgetItem, 
                               QHeaderView, QLabel, QMessageBox)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

from optimizer_ui import OptimizerUIHelper

class QueueResultsUI(QWidget):
    def __init__(self, app_instance):
        super().__init__()
        self.app = app_instance
        self.setup_ui()

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        
        # --- GÓRNY PASEK Z PRZYCISKAMI ---
        top_bar = QHBoxLayout()
        
        self.btn_refresh = QPushButton("🔄 Odśwież i załaduj wyniki")
        self.btn_refresh.setObjectName("btnOpt")
        self.btn_refresh.clicked.connect(self.load_results)
        top_bar.addWidget(self.btn_refresh)
        
        self.btn_clear = QPushButton("🗑️ Usuń poprzednie wyniki (Wyczyść sesję)")
        self.btn_clear.setStyleSheet("""
            QPushButton { background-color: #d32f2f; color: white; border-radius: 6px; padding: 12px 20px; font-weight: bold; font-size: 15px;}
            QPushButton:hover { background-color: #b71c1c; }
        """)
        self.btn_clear.clicked.connect(self.clear_queue_session)
        top_bar.addWidget(self.btn_clear)
        
        layout.addLayout(top_bar)
        
        # --- GŁÓWNE DRZEWO KASKADOWE ---
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True) 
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

    def clear_queue_session(self):
        """Usuwa plik z sesją z nocy (zabezpieczone okienkiem, bo usuwa wszystko z sesji)"""
        reply = QMessageBox.question(self, "Potwierdzenie", 
            "Czy na pewno chcesz usunąć wyniki ostatniej sesji? \n(Zapisane strategie w głównym folderze pozostaną nietknięte)", 
            QMessageBox.Yes | QMessageBox.No)
            
        if reply == QMessageBox.Yes:
            file_path = os.path.join(self.app.get_app_dir(), "queue_results.json")
            if os.path.exists(file_path):
                os.remove(file_path)
                self.load_results()

    def load_results(self):
        """Czyta pliki JSON (zapisane oraz bieżąca sesja) i buduje drzewo"""
        
        expanded_items = set()
        for i in range(self.tree.topLevelItemCount()):
            root = self.tree.topLevelItem(i)
            if root.isExpanded():
                expanded_items.add(root.text(0))
            for j in range(root.childCount()):
                child = root.child(j)
                if child.isExpanded():
                    expanded_items.add(child.text(0))
                    
        self.tree.clear()
        
        queue_file = os.path.join(self.app.get_app_dir(), "queue_results.json")
        saved_file = os.path.join(self.app.get_app_dir(), "saved_strategies.json")

        # --- SEKCJA 1: ZAPISANE STRATEGIE ---
        if os.path.exists(saved_file):
            try:
                with open(saved_file, 'r', encoding='utf-8') as f:
                    saved_results = json.load(f)
                
                if saved_results:
                    root_saved = QTreeWidgetItem(["💾 Zapisane strategie"])
                    font = root_saved.font(0)
                    font.setBold(True)
                    font.setPointSize(12)
                    root_saved.setFont(0, font)
                    self.tree.addTopLevelItem(root_saved)
                    
                    for combo_name, top_strategies in saved_results.items():
                        is_sec = "[2. POZ]" in combo_name
                        prefix = "🟣" if is_sec else "🔵"
                        combo_item = QTreeWidgetItem([f"{prefix} {combo_name}"])
                        combo_font = combo_item.font(0)
                        combo_font.setBold(True)
                        combo_item.setFont(0, combo_font)
                        if is_sec:
                            combo_item.setForeground(0, QColor("#d8b4fe"))
                        root_saved.addChild(combo_item)
                        
                        table_container = QTreeWidgetItem()
                        combo_item.addChild(table_container)
                        
                        table_widget = self.create_results_table(top_strategies, combo_name, combo_item, is_saved=True)
                        self.tree.setItemWidget(table_container, 0, table_widget)
                        
                        row_height = 45 
                        header_height = 35
                        base_height = header_height + (len(top_strategies) * row_height) + 15
                        table_widget.setMinimumHeight(base_height)
                        table_container.setSizeHint(0, table_widget.sizeHint())
            except Exception:
                pass

        # --- SEKCJA 2: BIEŻĄCA SESJA KOLEJKOWANIA ---
        if os.path.exists(queue_file):
            try:
                with open(queue_file, 'r', encoding='utf-8') as f:
                    queue_results = json.load(f)
                    
                if queue_results:
                    mod_time = os.path.getmtime(queue_file)
                    date_str = datetime.fromtimestamp(mod_time).strftime('%Y-%m-%d %H:%M')
                    
                    root_queue = QTreeWidgetItem([f"📅 Sesja Kolejkowania z dnia: {date_str}"])
                    font = root_queue.font(0)
                    font.setBold(True)
                    font.setPointSize(12)
                    root_queue.setFont(0, font)
                    self.tree.addTopLevelItem(root_queue)
                    
                    for combo_name, top_strategies in queue_results.items():
                        is_sec = "[2. POZ]" in combo_name
                        prefix = "🟣" if is_sec else "🔵"
                        combo_item = QTreeWidgetItem([f"{prefix} {combo_name}"])
                        combo_font = combo_item.font(0)
                        combo_font.setBold(True)
                        combo_item.setFont(0, combo_font)
                        if is_sec:
                            combo_item.setForeground(0, QColor("#d8b4fe"))
                        root_queue.addChild(combo_item)
                        
                        table_container = QTreeWidgetItem()
                        combo_item.addChild(table_container)
                        
                        table_widget = self.create_results_table(top_strategies, combo_name, combo_item, is_saved=False)
                        self.tree.setItemWidget(table_container, 0, table_widget)
                        
                        row_height = 45 
                        header_height = 35
                        base_height = header_height + (len(top_strategies) * row_height) + 15
                        table_widget.setMinimumHeight(base_height)
                        table_container.setSizeHint(0, table_widget.sizeHint())
            except Exception:
                pass
                
        # Odtwarzanie rozwinięcia (główne gałęzie rozwijamy domyślnie)
        for i in range(self.tree.topLevelItemCount()):
            root = self.tree.topLevelItem(i)
            if "Sesja" in root.text(0) or "Zapisane" in root.text(0) or root.text(0) in expanded_items:
                root.setExpanded(True)
            for j in range(root.childCount()):
                child = root.child(j)
                if child.text(0) in expanded_items:
                    child.setExpanded(True)

    def create_results_table(self, results, combo_name, combo_item, is_saved):
        """Generuje tabelę. Zależnie od argumentu is_saved dodaje przycisk Usuń lub Zapisz"""
        table = QTableWidget()
        table.setColumnCount(8) 
        
        is_second_combo = "[2. POZ]" in combo_name
        tpsl_header = "DRUGIE I EOD (TP/SL)" if is_second_combo else "GŁÓWNE I EOD (TP/SL)"
        last_col_header = "Usuń" if is_saved else "Zapisz"
        table.setHorizontalHeaderLabels([
            "KAPITAŁ POCZĄTKOWY", "MAX OBSUNIĘCIE", "ŚREDNI ZYSK", 
            "WIN RATE", tpsl_header, "KAPITAŁ KOŃCOWY", "KOPIUJ", last_col_header
        ])
        
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.horizontalHeader().setSectionResizeMode(6, QHeaderView.Fixed)
        table.setColumnWidth(6, 110) 
        table.horizontalHeader().setSectionResizeMode(7, QHeaderView.Fixed)
        table.setColumnWidth(7, 100)
        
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
            
            wl_str = str(res.get('full_tp_sl', '-/-|-/-'))
            if "|" in wl_str:
                glowne_str, eod_str = wl_str.split("|", 1) 
                glowne_zielone, glowne_czerwone = glowne_str.split("/") if "/" in glowne_str else (glowne_str, "-")
                eod_zielone, eod_czerwone = eod_str.split("/") if "/" in eod_str else (eod_str, "-")
            else:
                glowne_zielone, glowne_czerwone, eod_zielone, eod_czerwone = "-", "-", "-", "-"
            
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
            
            btn_copy = QPushButton("Kopiuj")
            btn_copy.setObjectName("btnCopy")
            btn_copy.setCursor(Qt.PointingHandCursor)
            btn_copy.setStyleSheet("""
                QPushButton { background-color: #2962ff; color: white; border-radius: 4px; padding: 4px 8px; font-weight: bold; }
                QPushButton:hover { background-color: #1e4bd8; }
            """)
            btn_copy.clicked.connect(
                lambda checked=False, p=res['params'], c=combo_name: OptimizerUIHelper.apply_optimized_settings(self.app, p, c)
            )

            if is_saved:
                btn_action = QPushButton("🗑️ Usuń")
                btn_action.setCursor(Qt.PointingHandCursor)
                btn_action.setStyleSheet("""
                    QPushButton { background-color: #d32f2f; color: white; border-radius: 4px; padding: 4px 8px; font-weight: bold; }
                    QPushButton:hover { background-color: #b71c1c; }
                """)
                btn_action.clicked.connect(lambda checked=False, c=combo_name, r=res, tw=table, ci=combo_item, btn=btn_action: self.delete_saved_strategy(c, r, tw, ci, btn))
            else:
                btn_action = QPushButton("💾 Zapisz")
                btn_action.setCursor(Qt.PointingHandCursor)
                btn_action.setStyleSheet("""
                    QPushButton { background-color: #00897b; color: white; border-radius: 4px; padding: 4px 8px; font-weight: bold; }
                    QPushButton:hover { background-color: #00695c; }
                """)
                # Zapis automatycznie usuwa wiersz z bieżącej sesji, by nie zaśmiecać!
                btn_action.clicked.connect(lambda checked=False, c=combo_name, r=res, tw=table, ci=combo_item, btn=btn_action: self.save_strategy(c, r, tw, ci, btn))

            table.setItem(row, 0, item_init)
            table.setItem(row, 1, item_dd)
            table.setItem(row, 2, item_avg)
            table.setItem(row, 3, item_wr)
            table.setItem(row, 4, dummy_item)
            table.setCellWidget(row, 4, lbl_tpsl)
            table.setItem(row, 5, item_final)
            table.setItem(row, 6, QTableWidgetItem()) 
            table.setCellWidget(row, 6, btn_copy)
            table.setItem(row, 7, QTableWidgetItem()) 
            table.setCellWidget(row, 7, btn_action)
            
        return table

    def save_strategy(self, combo_name, strat_data, table_widget, combo_item, btn):
        """Zapisuje strategię cicho i natychmiastowo zdejmuje ją z widoku sesji."""
        file_path = os.path.join(self.app.get_app_dir(), "saved_strategies.json")
        try:
            saved_results = {}
            if os.path.exists(file_path):
                with open(file_path, 'r', encoding='utf-8') as f:
                    saved_results = json.load(f)

            if combo_name not in saved_results:
                saved_results[combo_name] = []

            strat_dump = json.dumps(strat_data, sort_keys=True)
            for s in saved_results[combo_name]:
                if json.dumps(s, sort_keys=True) == strat_dump:
                    return # Ciche ignorowanie (już zapisano wcześniej)

            saved_results[combo_name].append(strat_data)
            saved_results[combo_name].sort(key=lambda x: x.get('full_avg_profit', 0), reverse=True)

            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(saved_results, f, indent=4)
                
            # Po poprawnym zapisie cicho usuwamy tę strategię z pliku queue_results.json
            self.delete_single_strategy_silently(combo_name, strat_data, table_widget, combo_item, btn)
            
            # Odświeżamy drzewko by zaktualizować listę "Zapisanych"
            self.load_results()

        except Exception as e:
            QMessageBox.critical(self, "Błąd", f"Nie udało się zapisać:\n{str(e)}")

    def delete_single_strategy_silently(self, combo_name, strat_data, table_widget, combo_item, btn):
        """Ciche usuwanie strategii z bieżącej sesji po kliknięciu Zapisz"""
        file_path = os.path.join(self.app.get_app_dir(), "queue_results.json")
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                all_results = json.load(f)

            if combo_name in all_results:
                strat_dump = json.dumps(strat_data, sort_keys=True)
                new_list = []
                for s in all_results[combo_name]:
                    if json.dumps(s, sort_keys=True) != strat_dump:
                        new_list.append(s)
                        
                all_results[combo_name] = new_list
                if not all_results[combo_name]:
                    del all_results[combo_name]

                with open(file_path, 'w', encoding='utf-8') as f:
                    json.dump(all_results, f, indent=4)
                    
            if table_widget and btn:
                for i in range(table_widget.rowCount()):
                    if table_widget.cellWidget(i, 7) == btn:
                        table_widget.removeRow(i)
                        break
                        
                if table_widget.rowCount() == 0:
                    root = self.tree.topLevelItem(1) # Index 1 to Sesja (jeśli istnieją Zapisane)
                    if root:
                        root.removeChild(combo_item)
                else:
                    row_height = 45 
                    header_height = 35
                    base_height = header_height + (table_widget.rowCount() * row_height) + 15
                    table_widget.setMinimumHeight(base_height)
                    combo_item.child(0).setSizeHint(0, table_widget.sizeHint())
                    
        except Exception:
            pass

    def delete_saved_strategy(self, combo_name, strat_data, table_widget, combo_item, btn):
        """Usuwa strategię z magazynu zapisanych (Cicho, bez okienek!)"""
        file_path = os.path.join(self.app.get_app_dir(), "saved_strategies.json")
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                all_results = json.load(f)

            if combo_name in all_results:
                strat_dump = json.dumps(strat_data, sort_keys=True)
                new_list = []
                for s in all_results[combo_name]:
                    if json.dumps(s, sort_keys=True) != strat_dump:
                        new_list.append(s)
                        
                all_results[combo_name] = new_list
                if not all_results[combo_name]:
                    del all_results[combo_name]

                with open(file_path, 'w', encoding='utf-8') as f:
                    json.dump(all_results, f, indent=4)
                    
            if table_widget and btn:
                for i in range(table_widget.rowCount()):
                    if table_widget.cellWidget(i, 7) == btn:
                        table_widget.removeRow(i)
                        break
                        
                if table_widget.rowCount() == 0:
                    for i in range(self.tree.topLevelItemCount()):
                        root = self.tree.topLevelItem(i)
                        if "Zapisane" in root.text(0):
                            root.removeChild(combo_item)
                            break
                else:
                    row_height = 45 
                    header_height = 35
                    base_height = header_height + (table_widget.rowCount() * row_height) + 15
                    table_widget.setMinimumHeight(base_height)
                    combo_item.child(0).setSizeHint(0, table_widget.sizeHint())
                
        except Exception as e:
            QMessageBox.critical(self, "Błąd", f"Nie udało się usunąć strategii:\n{str(e)}")