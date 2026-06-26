import sys
import qdarktheme
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtUiTools import QUiLoader
from PySide6.QtCore import QFile

from settings_parser import get_settings

def main():
    app = QApplication(sys.argv)
    qdarktheme.setup_theme("dark")

    ui_file = QFile("MainUi.ui")
    ui_file.open(QFile.ReadOnly)
    loader = QUiLoader()
    window = loader.load(ui_file)
    ui_file.close()

    def start_bot():
        try:
            settings = get_settings(window)
            
        except ValueError as e:
            QMessageBox.critical(window, "Błąd danych wejściowych")
            return
        print("🔥 BOT WYSTARTOWAŁ! 🔥")
        print(f"Pobrane ustawienia: {settings}")

    window.btn_start.clicked.connect(start_bot)

    window.showMaximized()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()