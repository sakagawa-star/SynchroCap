
from PySide6.QtCore import QStandardPaths, QDir, QTimer, QEvent, Qt
from PySide6.QtGui import QAction, QKeySequence, QCloseEvent
from PySide6.QtWidgets import (
    QMainWindow,
    QMessageBox,
    QLabel,
    QApplication,
    QToolBar,
    QTabWidget,
)

import imagingcontrol4 as ic4

from channel_registry import ChannelRegistry
import device_resolver
from resourceselector import ResourceSelector
from ui_calibration import CalibrationWidget
from ui_camera_settings import CameraSettingsWidget
from ui_camera_settings_viewer import CameraSettingsViewerWidget
from ui_channel_manager import ChannelManagerWidget
from ui_multi_view import MultiViewWidget

DEVICE_LOST_EVENT = QEvent.Type(QEvent.Type.User + 2)

class MainWindow(QMainWindow):

    def __init__(self):
        QMainWindow.__init__(self)

        # Make sure the %appdata%/demoapp directory exists
        self.appdata_directory = QStandardPaths.writableLocation(QStandardPaths.AppDataLocation)
        QDir(self.appdata_directory).mkpath(".")

        self.device_file = self.appdata_directory + "/device.json"
        self.channels_file = self.appdata_directory + "/channels.json"

        self.channel_registry = ChannelRegistry(self.channels_file)
        try:
            self.channel_registry.load()
        except ValueError as e:
            QMessageBox.critical(self, "", f"Loading channel registry failed: {e}", QMessageBox.StandardButton.Ok)
            self.channel_registry = ChannelRegistry(self.channels_file)
        self.device_resolver = device_resolver

        self.grabber = ic4.Grabber()
        self.grabber.event_add_device_lost(lambda g: QApplication.postEvent(self, QEvent(DEVICE_LOST_EVENT)))

        class Listener(ic4.QueueSinkListener):
            def sink_connected(self, sink: ic4.QueueSink, image_type: ic4.ImageType, min_buffers_required: int) -> bool:
                # Allocate more buffers than suggested, because we temporarily take some buffers
                # out of circulation when saving an image or video files.
                sink.alloc_and_queue_buffers(min_buffers_required + 2)
                return True

            def sink_disconnected(self, sink: ic4.QueueSink):
                pass

            def frames_queued(listener, sink: ic4.QueueSink):
                buf = sink.pop_output_buffer()

                # Connect the buffer's chunk data to the device's property map
                # This allows for properties backed by chunk data to be updated
                self.device_property_map.connect_chunkdata(buf)

        self.sink = ic4.QueueSink(Listener())

        self.property_dialog = None

        self.createUI()
        self._close_after_recording = False
        self._tabs_locked = False
        self._tab_lock_revert_pending = False

        try:
            self.display = self.video_widget.as_display()
            self.display.set_render_position(ic4.DisplayRenderPosition.STRETCH_CENTER)
        except Exception as e:
            QMessageBox.critical(self, "", f"{e}", QMessageBox.StandardButton.Ok)

        self.updateControls()

    def createUI(self):
        self.resize(1024, 768)

        selector = ResourceSelector()

        self.device_select_act = QAction(selector.loadIcon("images/camera.png"), "&Select", self)
        self.device_select_act.setStatusTip("Select a video capture device")
        self.device_select_act.setShortcut(QKeySequence.Open)
        self.device_select_act.triggered.connect(self.onSelectDevice)

        self.device_properties_act = QAction(selector.loadIcon("images/imgset.png"), "&Properties", self)
        self.device_properties_act.setStatusTip("Show device property dialog")
        self.device_properties_act.triggered.connect(self.onDeviceProperties)

        self.device_driver_properties_act = QAction("&Driver Properties", self)
        self.device_driver_properties_act.setStatusTip("Show device driver property dialog")
        self.device_driver_properties_act.triggered.connect(self.onDeviceDriverProperties)

        self.trigger_mode_act = QAction(selector.loadIcon("images/triggermode.png"), "&Trigger Mode", self)
        self.trigger_mode_act.setStatusTip("Enable and disable trigger mode")
        self.trigger_mode_act.setCheckable(True)
        self.trigger_mode_act.triggered.connect(self.onToggleTriggerMode)

        self.start_live_act = QAction(selector.loadIcon("images/livestream.png"), "&Live Stream", self)
        self.start_live_act.setStatusTip("Start and stop the live stream")
        self.start_live_act.setCheckable(True)
        self.start_live_act.triggered.connect(self.startStopStream)

        self.close_device_act = QAction("Close", self)
        self.close_device_act.setStatusTip("Close the currently opened device")
        self.close_device_act.setShortcuts(QKeySequence.Close)
        self.close_device_act.triggered.connect(self.onCloseDevice)

        exit_act = QAction("E&xit", self)
        exit_act.setShortcut(QKeySequence.Quit)
        exit_act.setStatusTip("Exit program")
        exit_act.triggered.connect(self.close)

        file_menu = self.menuBar().addMenu("&File")
        file_menu.addAction(exit_act)

        device_menu = self.menuBar().addMenu("&Device")
        device_menu.addAction(self.device_select_act)
        device_menu.addAction(self.device_properties_act)
        device_menu.addAction(self.device_driver_properties_act)
        device_menu.addAction(self.trigger_mode_act)
        device_menu.addAction(self.start_live_act)
        device_menu.addSeparator()
        device_menu.addAction(self.close_device_act)

        toolbar = QToolBar(self)
        self.addToolBar(Qt.TopToolBarArea, toolbar)
        toolbar.addAction(self.device_select_act)
        toolbar.addAction(self.device_properties_act)
        toolbar.addSeparator()
        toolbar.addAction(self.trigger_mode_act)
        toolbar.addSeparator()
        toolbar.addAction(self.start_live_act)

        self.tabs = QTabWidget(self)

        self.channel_manager_widget = ChannelManagerWidget(self.channel_registry, self)
        self.tabs.addTab(self.channel_manager_widget, "Channel Manager")

        self.camera_settings_widget = CameraSettingsWidget(
            registry=self.channel_registry,
            resolver=self.device_resolver,
            parent=self,
        )
        self.tabs.addTab(self.camera_settings_widget, "Camera Settings")
        self.multi_view_widget = MultiViewWidget(
            registry=self.channel_registry,
            resolver=self.device_resolver,
            appdata_directory=self.appdata_directory,
            parent=self,
        )
        self.multi_view_widget.tabs_lock_changed.connect(self.set_tabs_locked)
        self.multi_view_widget.recording_finished.connect(self._on_recording_finished)
        self.tabs.addTab(self.multi_view_widget, "Multi View")

        self.camera_settings_viewer_widget = CameraSettingsViewerWidget(
            registry=self.channel_registry,
            resolver=self.device_resolver,
            parent=self,
        )
        self.tabs.addTab(self.camera_settings_viewer_widget, "Camera Settings Viewer")

        try:
            self.calibration_widget = CalibrationWidget(
                registry=self.channel_registry,
                resolver=self.device_resolver,
                parent=self,
            )
            self.tabs.addTab(self.calibration_widget, "Calibration")
        except Exception as e:
            print(f"[ERROR] Failed to create CalibrationWidget: {e}")
            self.calibration_widget = None

        self.tabs.currentChanged.connect(self.onTabChanged)

        self.video_widget = ic4.pyside6.DisplayWidget()
        self.video_widget.setParent(self)
        self.video_widget.setMinimumSize(640, 480)
        self.video_widget.hide()

        self.setCentralWidget(self.tabs)

        self.statusBar().showMessage("Ready")
        self.statistics_label = QLabel("", self.statusBar())
        self.statusBar().addPermanentWidget(self.statistics_label)
        self.statusBar().addPermanentWidget(QLabel("  "))
        self.camera_label = QLabel(self.statusBar())
        self.statusBar().addPermanentWidget(self.camera_label)

        self.update_statistics_timer = QTimer()
        self.update_statistics_timer.timeout.connect(self.onUpdateStatisticsTimer)
        self.update_statistics_timer.start()

    def _stop_calibration_if_active(self) -> None:
        """Stop calibration live view if CalibrationWidget exists."""
        if self.calibration_widget is not None:
            self.calibration_widget.stop_live_view()

    def onTabChanged(self, index: int):
        if self._tabs_locked:
            multi_index = self.tabs.indexOf(self.multi_view_widget)
            if multi_index != -1 and index != multi_index:
                print("[tab-lock] blocked tab switch during recording")
                self._schedule_tab_lock_return(multi_index)
                return
        if self.tabs.widget(index) is self.camera_settings_widget:
            print("[tab-switch] to Tab2: stopping MultiView")
            try:
                self.multi_view_widget.stop_all()
            except Exception:
                pass
            self._stop_calibration_if_active()
            QTimer.singleShot(0, self.camera_settings_widget.refresh_channels)
        elif self.tabs.widget(index) is self.multi_view_widget:
            print("[tab-switch] to Tab3: stopping CameraSettings preview")
            try:
                self.camera_settings_widget.stop_preview_only()
            except Exception:
                pass
            self._stop_calibration_if_active()
            QTimer.singleShot(0, self.multi_view_widget.refresh_and_resume)
        elif self.tabs.widget(index) is self.camera_settings_viewer_widget:
            print("[tab-switch] to Tab4: stopping other tabs")
            try:
                self.multi_view_widget.stop_all()
            except Exception:
                pass
            try:
                self.camera_settings_widget.stop_preview_only()
            except Exception:
                pass
            self._stop_calibration_if_active()
            QTimer.singleShot(0, self.camera_settings_viewer_widget.refresh)
        elif self.calibration_widget is not None and self.tabs.widget(index) is self.calibration_widget:
            print("[tab-switch] to Tab5: stopping other tabs")
            try:
                self.multi_view_widget.stop_all()
            except Exception:
                pass
            try:
                self.camera_settings_widget.stop_preview_only()
            except Exception:
                pass
            QTimer.singleShot(0, self.calibration_widget.on_tab_activated)
        else:
            self._stop_calibration_if_active()

    def set_tabs_locked(self, locked: bool) -> None:
        self._tabs_locked = locked
        tab1_index = self.tabs.indexOf(self.channel_manager_widget)
        tab2_index = self.tabs.indexOf(self.camera_settings_widget)
        tab3_index = self.tabs.indexOf(self.multi_view_widget)
        tab4_index = self.tabs.indexOf(self.camera_settings_viewer_widget)
        if tab1_index != -1:
            self.tabs.setTabEnabled(tab1_index, not locked)
        if tab2_index != -1:
            self.tabs.setTabEnabled(tab2_index, not locked)
        if tab3_index != -1:
            self.tabs.setTabEnabled(tab3_index, True)
        if tab4_index != -1:
            self.tabs.setTabEnabled(tab4_index, not locked)
        if self.calibration_widget is not None:
            tab_calib_index = self.tabs.indexOf(self.calibration_widget)
            if tab_calib_index != -1:
                self.tabs.setTabEnabled(tab_calib_index, not locked)
        if locked:
            self.statusBar().showMessage("Tabs locked during recording")
            if tab3_index != -1 and self.tabs.currentIndex() != tab3_index:
                self._schedule_tab_lock_return(tab3_index)
        else:
            self.statusBar().showMessage("Ready")

    def _schedule_tab_lock_return(self, tab3_index: int) -> None:
        if self._tab_lock_revert_pending:
            return
        self._tab_lock_revert_pending = True

        def _return():
            try:
                self.tabs.setCurrentIndex(tab3_index)
            finally:
                self._tab_lock_revert_pending = False

        QTimer.singleShot(0, _return)

    def onCloseDevice(self):
        if self.grabber.is_streaming:
            self.startStopStream()
        
        try:
            self.grabber.device_close()
        except:
            pass

        self.device_property_map = None
        self.display.display_buffer(None)

        self.updateControls()

    def closeEvent(self, ev: QCloseEvent):
        if self.multi_view_widget.is_recording_active():
            # 後始末の間は何もしない。終わると _on_recording_finished が閉じる
            if self._close_after_recording or not self._confirm_stop_recording():
                ev.ignore()
                return
            # 確認の間に録画が終わっていれば、そのまま閉じる
            if self.multi_view_widget.is_recording_active():
                self._close_after_recording = True
                self.multi_view_widget.request_recording_stop()
                ev.ignore()
                return
        self.multi_view_widget.stop_all()
        self.camera_settings_widget.stop_preview_only()
        if self.calibration_widget is not None:
            self.calibration_widget.stop_live_view()

        if self.grabber.is_streaming:
            self.grabber.stream_stop()

        if self.grabber.is_device_valid:
            self.grabber.device_save_state_to_file(self.device_file)

    def _confirm_stop_recording(self) -> bool:
        answer = QMessageBox.question(
            self,
            "Recording in progress",
            "Recording is in progress. Stop recording and exit?\n"
            "Frames recorded so far will be saved.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _on_recording_finished(self) -> None:
        if self._close_after_recording:
            QTimer.singleShot(0, self.close)

    def customEvent(self, ev: QEvent):
        if ev.type() == DEVICE_LOST_EVENT:
            self.onDeviceLost()

    def onSelectDevice(self):
        dlg = ic4.pyside6.DeviceSelectionDialog(self.grabber, parent=self)
        if dlg.exec() == 1:
            if not self.property_dialog is None:
                self.property_dialog.update_grabber(self.grabber)
            
            self.onDeviceOpened()
        self.updateControls()

    def onDeviceProperties(self):
        if self.property_dialog is None:
            self.property_dialog = ic4.pyside6.PropertyDialog(self.grabber, parent=self, title="Device Properties")
            # set default vis
        
        self.property_dialog.show()

    def onDeviceDriverProperties(self):
        dlg = ic4.pyside6.PropertyDialog(self.grabber.driver_property_map, parent=self, title="Device Driver Properties")
        # set default vis

        dlg.exec()

        self.updateControls()

    def onToggleTriggerMode(self):
        try:
            self.device_property_map.set_value(ic4.PropId.TRIGGER_MODE, self.trigger_mode_act.isChecked())
        except ic4.IC4Exception as e:
            QMessageBox.critical(self, "", f"{e}", QMessageBox.StandardButton.Ok)

    def onUpdateStatisticsTimer(self):
        if not self.grabber.is_device_valid:
            return
        
        try:
            stats = self.grabber.stream_statistics
            text = f"Frames Delivered: {stats.sink_delivered} Dropped: {stats.device_transmission_error}/{stats.device_underrun}/{stats.transform_underrun}/{stats.sink_underrun}"
            self.statistics_label.setText(text)
            tooltip = (
                f"Frames Delivered: {stats.sink_delivered}"
                f"Frames Dropped:"
                f"  Device Transmission Error: {stats.device_transmission_error}"
                f"  Device Underrun: {stats.device_underrun}"
                f"  Transform Underrun: {stats.transform_underrun}"
                f"  Sink Underrun: {stats.sink_underrun}"
            )
            self.statistics_label.setToolTip(tooltip)
        except ic4.IC4Exception:
            pass

    def onDeviceLost(self):
        QMessageBox.warning(self, "", f"The video capture device is lost!", QMessageBox.StandardButton.Ok)

        # stop video

        self.updateCameraLabel()
        self.updateControls()

    def onDeviceOpened(self):
        self.device_property_map = self.grabber.device_property_map

        trigger_mode = self.device_property_map.find(ic4.PropId.TRIGGER_MODE)
        trigger_mode.event_add_notification(self.updateTriggerControl)

        self.updateCameraLabel()

        # if start_stream_on_open
        self.startStopStream()

    def updateTriggerControl(self, p: ic4.Property):
        if not self.grabber.is_device_valid:
            self.trigger_mode_act.setChecked(False)
            self.trigger_mode_act.setEnabled(False)
        else:
            try:
                self.trigger_mode_act.setChecked(self.device_property_map.get_value_str(ic4.PropId.TRIGGER_MODE) == "On")
                self.trigger_mode_act.setEnabled(True)
            except ic4.IC4Exception:
                self.trigger_mode_act.setChecked(False)
                self.trigger_mode_act.setEnabled(False)

    def updateControls(self):
        if not self.grabber.is_device_open:
            self.statistics_label.clear()

        self.device_properties_act.setEnabled(self.grabber.is_device_valid)
        self.device_driver_properties_act.setEnabled(self.grabber.is_device_valid)
        self.start_live_act.setEnabled(self.grabber.is_device_valid)
        self.start_live_act.setChecked(self.grabber.is_streaming)
        self.close_device_act.setEnabled(self.grabber.is_device_open)

        self.updateTriggerControl(None)

    def updateCameraLabel(self):
        try:
            info = self.grabber.device_info
            self.camera_label.setText(f"{info.model_name} {info.serial}")
        except ic4.IC4Exception:
            self.camera_label.setText("No Device")

    def startStopStream(self):
        try:
            if self.grabber.is_device_valid:
                if self.grabber.is_streaming:
                    self.grabber.stream_stop()
                else:
                    self.grabber.stream_setup(self.sink, self.display)

        except ic4.IC4Exception as e:
            QMessageBox.critical(self, "", f"{e}", QMessageBox.StandardButton.Ok)

        self.updateControls()
