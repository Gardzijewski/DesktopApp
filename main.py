import sys
import qdarktheme  # Importujemy naszą nową bibliotekę od motywu
from PySide6.QtWidgets import QApplication
from PySide6.QtUiTools import QUiLoader
from PySide6.QtCore import QFile

def main():
    app = QApplication(sys.argv)
    qdarktheme.setup_theme("dark")
    ui_file = QFile("MainUi.ui")
    ui_file.open(QFile.ReadOnly)
    loader = QUiLoader()
    window = loader.load(ui_file)
    ui_file.close()
    window.showMaximized()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()