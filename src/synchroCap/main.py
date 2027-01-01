
import gc

import imagingcontrol4 as ic4
import shiboken6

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

        # 画面の部品を先にまとめて片付ける。gc に任せると、表示部品の属性が先に消えてエラーになる（feat-025）
        shiboken6.delete(w)
        # IC4 の部品（Grabber など）を、ライブラリが閉じる前に解放する（bug-016）
        del w
        gc.collect()

if __name__ == "__main__":
    main()