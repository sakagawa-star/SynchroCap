
import gc

import imagingcontrol4 as ic4

from PySide6.QtWidgets import QApplication

from mainwindow import MainWindow

def main():
    with ic4.Library.init_context():
        app = QApplication()
        app.setApplicationName("synchroCap")
        app.setApplicationDisplayName("SynchroCap")
        app.setStyle("fusion")

        w = MainWindow()
        w.show()

        app.exec()

        # IC4 の部品（Grabber など）を、ライブラリが閉じる前に解放する（bug-016）
        del w
        gc.collect()

if __name__ == "__main__":
    main()