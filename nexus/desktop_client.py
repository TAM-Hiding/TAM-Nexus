"""Asynchronous, one-shot operator channel. The desktop never opens the coordinator database."""

import json

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from .bridge import MAX_REPLY, MAX_REQUEST
from .storage import encode


class Client(QObject):
    progress = Signal(str)
    finished_request = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.process = None

    @property
    def busy(self):
        return self.process is not None

    def cancel(self):
        if self.process is not None:
            self.process.closeWriteChannel()

    def submit(self, action, args, callback):
        if self.busy:
            callback({"error": "busy"})
            return
        wire = (encode({"action": action, "args": args}) + "\n").encode("ascii")
        if len(wire) > MAX_REQUEST:
            callback({"error": "desktop_request_too_large"})
            return
        process = QProcess(self)
        self.process = process
        process.setWorkingDirectory("/")
        process.setStandardErrorFile(QProcess.nullDevice())
        data = bytearray()

        def collect():
            data.extend(bytes(process.readAllStandardOutput()))
            if len(data) > MAX_REPLY + 8192:
                process.kill()
                return
            while b"\n" in data:
                end = data.index(b"\n")
                try:
                    frame = json.loads(data[:end])
                except (ValueError, RecursionError):
                    break
                if type(frame) is not dict or set(frame) != {"progress"}:
                    break
                del data[:end + 1]
                self.progress.emit(str(frame["progress"]))

        def finish(*_):
            if self.process is not process:
                return
            collect()
            self.process = None
            process.deleteLater()
            try:
                result = json.loads(data) if len(data) <= MAX_REPLY + 1 else None
                if process.exitCode() or type(result) is not dict:
                    raise ValueError
            except (ValueError, RecursionError):
                result = {"error": "bridge_unavailable_or_interrupted"}
            callback(result)
            self.finished_request.emit()

        timer = QTimer(process)
        timer.setSingleShot(True)
        timer.timeout.connect(process.kill)
        timer.start(360_000)
        process.readyReadStandardOutput.connect(collect)
        process.finished.connect(finish)
        process.errorOccurred.connect(lambda error: finish() if error == QProcess.FailedToStart else None)
        process.start("/usr/bin/sudo", ["-n", "-u", "nexus-runner", "--", "/usr/local/libexec/nexus-bridge"])
        process.write(wire)
