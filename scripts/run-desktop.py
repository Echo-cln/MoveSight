"""MoveSight PySide6 desktop host. Reuses the single local A/B/C workbench."""
from pathlib import Path
import argparse
import sys
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"src"))

def main():
    from PySide6.QtCore import QUrl, Signal
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox, QFileDialog
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEnginePermission
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from movesight.application.server import LocalServer
    from movesight.application.storage import Store
    from movesight.preview.__main__ import default_model

    parser=argparse.ArgumentParser(description="MoveSight desktop training workbench")
    parser.add_argument("--model",type=Path,default=default_model())
    parser.add_argument("--data-root",type=Path,default=ROOT.parent/"local-data")
    args=parser.parse_args()
    app=QApplication(sys.argv[:1])
    app.setApplicationName("MoveSight")
    store=Store(args.data_root)
    try:
        server=LocalServer(("127.0.0.1",0),store,args.model,ROOT/"web")
    except Exception:
        store.close()
        raise
    url=QUrl(f"http://127.0.0.1:{server.server_port}/")
    thread=Thread(target=server.serve_forever,kwargs={"poll_interval":.2},daemon=True)
    thread.start()

    def local(target):
        return target.scheme()==url.scheme() and target.host()==url.host() and target.port()==url.port()

    class LocalPage(QWebEnginePage):
        def acceptNavigationRequest(self,target,kind,main_frame):
            if local(target) or target.scheme() in ("about","blob","data") and not main_frame:
                return True
            if main_frame and kind==QWebEnginePage.NavigationType.NavigationTypeLinkClicked and target.scheme()=="https":
                QDesktopServices.openUrl(target)
            return False

    class Window(QMainWindow):
        cleaned=Signal()
        def __init__(self):
            super().__init__()
            self.setWindowTitle("MoveSight · 动见")
            self.resize(1440,900)
            self.closing=False
            self.closed=False
            self.cleaned.connect(self.finish_close)
            self.profile=QWebEngineProfile("MoveSightDesktop",self)
            self.view=QWebEngineView(self)
            self.page=LocalPage(self.profile,self.view)
            self.view.setPage(self.page)
            self.setCentralWidget(self.view)
            self.page.permissionRequested.connect(self.permission)
            self.profile.downloadRequested.connect(self.download)
            self.view.load(url)
            self.statusBar().showMessage("本地训练工作台 · 摄像头与麦克风需主动授权")
        def permission(self,permission):
            kinds=QWebEnginePermission.PermissionType
            if not local(permission.origin()) or permission.permissionType() not in (kinds.MediaAudioCapture,kinds.MediaVideoCapture,kinds.MediaAudioVideoCapture):
                permission.deny()
                return
            yes=QMessageBox.question(self,"设备权限","允许本机 MoveSight 使用所请求的麦克风或摄像头？音视频仅在本机处理。")
            if yes==QMessageBox.StandardButton.Yes:
                permission.grant()
            else:
                permission.deny()
        def download(self,request):
            path,_=QFileDialog.getSaveFileName(self,"保存训练结果",request.suggestedFileName())
            if not path:
                request.cancel()
                return
            dest=Path(path)
            request.setDownloadDirectory(str(dest.parent))
            request.setDownloadFileName(dest.name)
            request.accept()
        def closeEvent(self,event):
            if self.closed:
                event.accept()
                return
            event.ignore()
            if self.closing:
                return
            if QMessageBox.question(self,"退出动见","退出将结束正在进行的训练并保存已有记录。确认退出？")!=QMessageBox.StandardButton.Yes:
                return
            self.closing=True
            self.view.setEnabled(False)
            self.statusBar().showMessage("正在结束训练并释放本地设备…")
            Thread(target=self.cleanup,daemon=True).start()
        def cleanup(self):
            try:
                server.shutdown()
                server.close()
                thread.join(5)
            finally:
                store.close()
                self.cleaned.emit()
        def finish_close(self):
            self.closed=True
            self.close()

    window=Window()
    window.show()
    result=app.exec()
    if not window.closed:
        server.shutdown()
        server.close()
        store.close()
    return result

if __name__=="__main__":
    raise SystemExit(main())
