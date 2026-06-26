import sys
import qdarktheme  # Importujemy naszą nową bibliotekę od motywu
from PySide6.QtWidgets import QApplication
from PySide6.QtUiTools import QUiLoader
from PySide6.QtCore import QFile

def main():
    # 1. Inicjalizacja aplikacji
    app = QApplication(sys.argv)

    # 2. Nałożenie mrocznego motywu (Dark Mode)
    qdarktheme.setup_theme("dark")

    # 3. Wczytanie Twojego pliku z Qt Designera
    ui_file = QFile("MainUi.ui")
    ui_file.open(QFile.ReadOnly)
    
    loader = QUiLoader()
    window = loader.load(ui_file)
    ui_file.close()

    # 4. Wyświetlenie okna powiększonego na cały ekran
    window.showMaximized()

    # 5. Uruchomienie głównej pętli programu
    sys.exit(app.exec())

if __name__ == "__main__":
    main()