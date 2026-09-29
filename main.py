import sys
from PySide6.QtWidgets import QApplication
from UI import BacktesterApp
def main():
    app = QApplication(sys.argv)
    app.setStyleSheet("""
        /* Tło główne i globalna czcionka */
        QLabel#sectionHeader {
            color: #3b82f6; /* Jasny, "neonowy" niebieski by mocno kontrastował z tłem */
            font-size: 18px;
            font-weight: 900;
            padding-top: 30px; /* Duży odstęp od poprzedniej sekcji */
            padding-bottom: 10px;
            letter-spacing: 1px;
        }
        QWidget { 
            background-color: #121215; 
            color: #d1d5db; 
            font-family: 'Segoe UI', Arial, sans-serif;
            font-size: 14px; 
        }

        /* Nowoczesne Zakładki (Tabs) */
        QTabWidget::pane { 
            border: 1px solid #2b2b36; 
            border-radius: 8px; 
            background-color: #1a1a21;
        }
        QTabBar::tab { 
            background-color: #121215; 
            color: #9ca3af; 
            padding: 12px 24px; 
            font-weight: 600;
            border-top-left-radius: 8px; 
            border-top-right-radius: 8px;
            border: 1px solid transparent;
            margin-right: 4px;
        }
        QTabBar::tab:hover {
            color: #ffffff;
            background-color: #1a1a21;
        }
        QTabBar::tab:selected { 
            background-color: #1a1a21; 
            color: #2962ff; /* Kolor główny z TradingView */
            border: 1px solid #2b2b36;
            border-bottom-color: #1a1a21; /* Zlewa się z tłem poniżej */
        }

        /* Pola tekstowe i inputy */
        QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox { 
            background-color: #22222b; 
            color: #ffffff; 
            border: 1px solid #373745; 
            border-radius: 6px; 
            padding: 8px 12px; 
            min-height: 20px;
            selection-background-color: #2962ff;
        }
        QLineEdit:focus, QComboBox:focus { 
            border: 1px solid #2962ff; /* Efekt "Glow" po kliknięciu */
            background-color: #262633;
        }
        QComboBox::drop-down {
            border: none;
        }

        /* Globalne Przyciski (Standaryzacja na #2962ff) */
        QPushButton { 
            background-color: #2962ff; 
            color: #ffffff; 
            border: none; 
            border-radius: 6px; 
            padding: 12px 20px; 
            font-weight: bold; 
            font-size: 14px;
        }
        QPushButton:hover { background-color: #1e4bd8; }
        QPushButton:pressed { 
            background-color: #1538a6;
            padding-top: 14px; 
            padding-bottom: 10px;
        }

        /* Wielki przycisk START (specjalne ID) */
        QPushButton#btnStart {
            font-size: 18px; 
            font-weight: 900; 
            padding: 16px; 
            margin-top: 25px; 
            border-radius: 8px;
        }

        /* Przycisk Optymalizatora (specjalne ID) */
        QPushButton#btnOpt {
            background-color: #7b1fa2; /* Zachowany fioletowy dla sztucznej inteligencji */
            font-size: 16px;
        }
        QPushButton#btnOpt:hover { background-color: #6a1b9a; }
        QPushButton#btnOpt:pressed { 
            background-color: #4a148c;
            padding-top: 14px; padding-bottom: 10px;
        }

        /* Przycisk z wykresem i Excelem (specjalne ID) */
        QPushButton#btnGreen {
            background-color: #2e7d32; 
        }
        QPushButton#btnGreen:hover { background-color: #1b5e20; }
        QPushButton#btnGreen:pressed { 
            background-color: #0d3b11;
            padding-top: 14px; padding-bottom: 10px;
        }
        /* Tabele - czysto i czytelnie */
        QTableWidget { 
            background-color: #1a1a21; 
            alternate-background-color: #1e1e26;
            color: #e5e7eb; 
            gridline-color: #2b2b36; 
            border: 1px solid #2b2b36; 
            border-radius: 8px;
        }
        QHeaderView::section { 
            background-color: #22222b; 
            color: #9ca3af; 
            border: none; 
            border-right: 1px solid #2b2b36;
            border-bottom: 1px solid #2b2b36;
            padding: 12px; 
            font-weight: bold; 
            text-transform: uppercase;
        }

        /* Smukły Scrollbar (Zabija stary, windowsowy suwak) */
        QScrollBar:vertical {
            border: none;
            background: #121215;
            width: 12px;
            margin: 0px 0px 0px 0px;
        }
        QScrollBar::handle:vertical {
            background: #373745;
            min-height: 30px;
            border-radius: 6px;
        }
        QScrollBar::handle:vertical:hover {
            background: #4b4b5e;
        }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
            border: none;
            background: none;
            height: 0px;
        }
        
        /* Czyste Checkboxy */
        QCheckBox {
            spacing: 8px;
            font-size: 14px;
        }
        QCheckBox::indicator {
            width: 18px;
            height: 18px;
            border: 1px solid #373745;
            border-radius: 4px;
            background-color: #22222b;
        }
        QCheckBox::indicator:checked {
            background-color: #2962ff;
            border-color: #2962ff;
        }
    """)
    
    bot_app = BacktesterApp()
    bot_app.window.showMaximized()
    
    sys.exit(app.exec())

if __name__ == "__main__":
    main()