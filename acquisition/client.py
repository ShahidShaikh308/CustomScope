"""Non-blocking QProcess bridge. One request in flight; no network listener."""
import json
from pathlib import Path
from PySide6.QtCore import QObject, Signal, QProcess, QTimer

ROOT=Path(__file__).resolve().parents[1]

class Bridge(QObject):
    ready=Signal(object)
    message=Signal(object)
    error=Signal(str)
    ended=Signal()
    def __init__(self,parent=None):
        super().__init__(parent)
        self.proc=QProcess(self)
        self.proc.readyReadStandardOutput.connect(self.read)
        self.proc.readyReadStandardError.connect(self.stderr)
        self.proc.finished.connect(self.finished)
        self.proc.errorOccurred.connect(self.proc_error)
        self.timeout=QTimer(self);self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.timed_out)
        self.buf=b""; self.err="";self.pending=False;self.stopping=False
    def start(self,dll,python32):
        if self.proc.state()!=QProcess.ProcessState.NotRunning: return
        self.buf=b"";self.err="";self.pending=True;self.stopping=False
        cmd=python32.strip()
        exe,args=(cmd,[]) if cmd else ("py",["-3.10-32"])
        self.proc.setProgram(exe)
        self.proc.setArguments(args+["-u",str(ROOT/"hardware"/"sdk_worker.py"),str(dll)])
        self.proc.setWorkingDirectory(str(ROOT))
        self.timeout.start(20000)
        self.proc.start()
    def request(self,settings):
        if self.pending or self.proc.state()!=QProcess.ProcessState.Running or self.stopping: return False
        self.pending=True
        self.proc.write((json.dumps({"cmd":"capture","settings":settings})+"\n").encode())
        self.timeout.start(15000)
        return True
    def read(self):
        self.buf+=bytes(self.proc.readAllStandardOutput())
        if len(self.buf)>2_000_000:
            self.error.emit("Invalid oversized worker output");self.stop();return
        while b"\n" in self.buf:
            line,self.buf=self.buf.split(b"\n",1)
            if self.stopping: continue
            try: msg=json.loads(line)
            except Exception:
                self.error.emit("Invalid worker output: "+line[:200].decode(errors="replace"));self.stop();return
            self.timeout.stop(); self.pending=False
            kind=msg.get("kind")
            if kind=="ready": self.ready.emit(msg)
            elif kind in ("frame","waiting"): self.message.emit(msg)
            elif kind=="error": self.error.emit(msg.get("message","Worker error"));self.stop()
            else: self.error.emit("Unknown worker message");self.stop()
    def stderr(self):
        self.err=(self.err+bytes(self.proc.readAllStandardError()).decode(errors="replace"))[-3000:]
    def proc_error(self,err):
        if not self.stopping:
            self.error.emit("32-bit worker error: "+self.proc.errorString()+" "+self.err)
        self.timeout.stop();self.pending=False
    def timed_out(self):
        self.error.emit("SDK request timed out. Check USB or trigger; reconnect in Auto mode.")
        self.stop()
    def finished(self,code,status):
        self.timeout.stop(); self.pending=False
        if not self.stopping:
            self.error.emit(f"SDK worker ended ({code}): {self.err}")
        self.ended.emit()
    def stop(self):
        self.stopping=True;self.timeout.stop();self.pending=False
        if self.proc.state()!=QProcess.ProcessState.NotRunning:
            self.proc.write(b'{"cmd":"exit"}\n')
            self.proc.closeWriteChannel()
            # Force exit only if the native call does not return.
            QTimer.singleShot(1200,self.force_stop)
    def force_stop(self):
        if self.stopping and self.proc.state()!=QProcess.ProcessState.NotRunning:
            self.proc.kill()
    def shutdown(self):
        self.stop()
        if not self.proc.waitForFinished(1500):
            self.proc.kill();self.proc.waitForFinished(1500)
