from pathlib import Path
import json
import os
import sys
import time
from datetime import datetime
import numpy as np
import pyqtgraph as pg
import pyqtgraph.exporters
from PySide6.QtCore import Qt, QTimer, QProcess
from PySide6.QtWidgets import (QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QFormLayout,
    QLabel,QPushButton,QLineEdit,QComboBox,QCheckBox,QSpinBox,QDoubleSpinBox,QTableWidget,
    QTableWidgetItem,QHeaderView,QTabWidget,QGroupBox,QFileDialog,QMessageBox,QInputDialog,
    QPlainTextEdit,QScrollArea,QSplitter,QAbstractItemView)
from acquisition.client import Bridge
from signal_processing.analysis import Frame,VOLT_DIV,RATES,METRICS,ref_key,two_point,fft,parse_limits,evaluate
from database.store import Store,utc
from reports.export import write_csv,write_pdf

ROOT=Path(__file__).resolve().parents[1]
DATA=Path(os.environ.get("LOCALAPPDATA",str(ROOT)))/"HantekCustomScope"
DEFAULT_DLL=Path.home()/"Downloads"/"HT6022_SDK"/"HT6022_SDK"/"Hantek6022BE"/"HTMarch.dll"
COLORS=("#ffd34d","#42e6c7")

def combo(options, index=0):
    w=QComboBox()
    for title,data in options:w.addItem(title,data)
    w.setCurrentIndex(index)
    return w

def button(text, func):
    w=QPushButton(text);w.clicked.connect(func);return w

def item(value):
    return QTableWidgetItem(str(value))

def table(headers):
    w=QTableWidget(0,len(headers));w.setHorizontalHeaderLabels(headers)
    w.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    w.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    w.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    return w

def fmt(v):
    return "N/A" if v is None else f"{v:.6g}"

class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Hantek CustomScope | 6022BE")
        self.resize(1480,900); self.setMinimumSize(1050,650)
        DATA.mkdir(parents=True,exist_ok=True)
        self.config_path=DATA/"settings.json"
        try: self.cfg=json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError,ValueError): self.cfg={}
        self.references=self.cfg.get("references",{})
        self.verified=self.cfg.get("verified_rates",[])
        self.limit_text=self.cfg.get("limit_text","")
        try:self.limits=parse_limits(self.limit_text)
        except ValueError:self.limits=[];self.limit_text=""
        self.store=Store(DATA/"tests.sqlite3")
        self.frame=None;self.metrics=None;self.verdict="NOT TESTED";self.details=[]
        self.overlay=None;self.running=False;self.connected=False;self.record_id=None
        self.record_count=0;self.record_limits=[];self.live_info=None;self.saved_info=None
        self.sdk_cal=[];self.dc_points={};self.play_ids=[];self.play_index=0
        self.bridge=Bridge(self)
        self.bridge.ready.connect(self.on_ready);self.bridge.message.connect(self.on_message)
        self.bridge.error.connect(self.on_error);self.bridge.ended.connect(self.on_ended)
        self.acquire_timer=QTimer(self);self.acquire_timer.setInterval(80);self.acquire_timer.timeout.connect(self.request)
        self.play_timer=QTimer(self);self.play_timer.setInterval(300);self.play_timer.timeout.connect(self.play_next)
        self.build()
        self.refresh_history()
        self.set_status("Disconnected — connect the actual Hantek to start.", "#a9bfce")

    def save_config(self):
        data={"dll":self.dll.text(),"python32":self.python32.text(),"references":self.references,
              "verified_rates":self.verified,"limit_text":self.limit_text}
        tmp=self.config_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data,indent=2,allow_nan=False),encoding="utf-8")
        os.replace(tmp,self.config_path)

    def build(self):
        pg.setConfigOptions(antialias=False,background="#101820",foreground="#a9bfce")
        self.setStyleSheet("""
            QMainWindow,QWidget{background:#17232e;color:#e6edf3;font-size:12px;}
            QGroupBox{border:1px solid #3a5061;border-radius:7px;margin-top:10px;padding-top:12px;font-weight:600;}
            QGroupBox::title{subcontrol-origin:margin;left:10px;padding:0 5px;}
            QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox,QPlainTextEdit,QTableWidget{background:#0e1922;border:1px solid #3b5263;border-radius:4px;padding:4px;selection-background-color:#2f677e;}
            QPushButton{background:#263e50;border:1px solid #456177;border-radius:5px;padding:7px;font-weight:600;}
            QPushButton:hover{background:#34576a;} QPushButton:disabled{color:#667782;background:#222c34;}
            QHeaderView::section{background:#294353;color:white;padding:6px;border:0;}
            QTabBar::tab{padding:10px 18px;background:#263846;} QTabBar::tab:selected{background:#356075;}
            QCheckBox{spacing:6px;} QStatusBar{background:#101820;}
        """)
        root=QWidget(); self.setCentralWidget(root); layout=QVBoxLayout(root)
        bar=QHBoxLayout();title=QLabel("CUSTOMSCOPE   /   HANTEK 6022BE");title.setStyleSheet("font-size:20px;font-weight:800;color:#d8edf8;")
        bar.addWidget(title);bar.addStretch()
        self.status=QLabel("DISCONNECTED");bar.addWidget(self.status);layout.addLayout(bar)
        self.tabs=QTabWidget();layout.addWidget(self.tabs)
        scope=QWidget();self.tabs.addTab(scope,"Oscilloscope");sl=QVBoxLayout(scope)
        top=QHBoxLayout();self.dll=QLineEdit(self.cfg.get("dll",str(DEFAULT_DLL)))
        worker_path=ROOT/"worker_python.txt"
        default_python=worker_path.read_text(encoding="utf-8").strip() if worker_path.is_file() else ""
        self.python32=QLineEdit(self.cfg.get("python32") or default_python);self.python32.setPlaceholderText("32-bit python.exe path")
        self.python32.setMaximumWidth(300);top.addWidget(QLabel("SDK DLL"));top.addWidget(self.dll,1)
        top.addWidget(button("Browse",self.pick_dll));top.addWidget(QLabel("32-bit Python"));top.addWidget(self.python32)
        self.start_btn=button("Start / Connect",self.start);self.stop_btn=button("Stop / Disconnect",self.stop)
        self.start_btn.setStyleSheet("background:#14685a;");self.stop_btn.setStyleSheet("background:#633e42;")
        top.addWidget(self.start_btn);top.addWidget(self.stop_btn);sl.addLayout(top)
        split=QSplitter(Qt.Orientation.Horizontal);sl.addWidget(split,1)
        left=QWidget();ll=QVBoxLayout(left);ll.setContentsMargins(0,0,0,0);split.addWidget(left)
        controls=QHBoxLayout()
        self.show1=QCheckBox("CH1");self.show1.setChecked(True);self.show1.setStyleSheet("color:#ffd34d")
        self.show2=QCheckBox("CH2");self.show2.setChecked(True);self.show2.setStyleSheet("color:#42e6c7")
        self.mode=combo([("Overlay","overlay"),("Difference CH1 − CH2","diff"),("FFT spectrum","fft"),("XY comparison","xy")])
        for w in (self.show1,self.show2,self.mode):controls.addWidget(w)
        controls.addWidget(button("Autoscale",self.autoscale));controls.addWidget(button("Set overlay reference",self.set_overlay))
        controls.addWidget(button("Clear reference",self.clear_overlay));controls.addStretch()
        self.cursor=QCheckBox("Cursors");controls.addWidget(self.cursor);ll.addLayout(controls)
        self.plot=pg.PlotWidget(); self.plot.showGrid(x=True,y=True,alpha=.3);self.plot.addLegend()
        self.plot.setLabel("bottom","Nominal time","s");self.plot.setLabel("left","SDK counts")
        self.curves=[self.plot.plot(pen=pg.mkPen(c,width=1.4),name="CH"+str(i+1)) for i,c in enumerate(COLORS)]
        self.math=self.plot.plot(pen=pg.mkPen("#e5a4ff",width=1.4),name="Math / XY")
        self.refcurves=[self.plot.plot(pen=pg.mkPen(c,width=1,style=Qt.PenStyle.DashLine),name=f"Ref CH{i+1}") for i,c in enumerate(COLORS)]
        self.lines=[pg.InfiniteLine(angle=90,movable=True,pen=pg.mkPen("#a3b8ff",width=1)),
                    pg.InfiniteLine(angle=90,movable=True,pen=pg.mkPen("#a3b8ff",width=1)),
                    pg.InfiniteLine(angle=0,movable=True,pen=pg.mkPen("#f396c7",width=1)),
                    pg.InfiniteLine(angle=0,movable=True,pen=pg.mkPen("#f396c7",width=1))]
        for line in self.lines:self.plot.addItem(line,ignoreBounds=True);line.hide();line.sigPositionChanged.connect(self.cursor_text)
        ll.addWidget(self.plot,1)
        self.cursor_label=QLabel("Drag to pan · mouse wheel to zoom");ll.addWidget(self.cursor_label)
        playback=QHBoxLayout();self.scope_play_label=QLabel("Playback idle")
        for title,action in [("Previous frame",lambda:self.play_step(-1)),("Next frame",lambda:self.play_step(1)),("Play saved frames",self.play_recording),("Pause playback",self.play_timer.stop)]:
            playback.addWidget(button(title,action))
        playback.addStretch();playback.addWidget(self.scope_play_label);ll.addLayout(playback)
        self.frame_label=QLabel("No waveform acquired.");self.frame_label.setWordWrap(True);ll.addWidget(self.frame_label)
        self.measure=table(["Measurement","CH1","CH2"]);self.measure.setMaximumHeight(270);ll.addWidget(self.measure)
        for signal in (self.show1.toggled,self.show2.toggled,self.mode.currentIndexChanged):signal.connect(lambda *_:self.render(True))
        self.cursor.toggled.connect(self.toggle_cursors)
        scroll=QScrollArea();scroll.setWidgetResizable(True);split.addWidget(scroll)
        side=QWidget();sf=QVBoxLayout(side);scroll.setWidget(side);side.setMinimumWidth(300);split.setSizes([1030,390])
        g=QGroupBox("HARDWARE SETTINGS");f=QFormLayout(g)
        ranges=[(f"{v:g} V/div",i) for i,v in enumerate(VOLT_DIV)]
        self.v1=combo(ranges,5); self.v2=combo(ranges,5)
        self.probe1=combo([("1×",1),("10×",10)]);self.probe2=combo([("1×",1),("10×",10)])
        self.rate=combo([(f"{v/1e6:g} MSa/s" if v>=1e6 else f"{v/1000:g} kSa/s",i) for i,v in RATES.items()],4)
        self.timebase=combo([(f"{v*1000:g} ms/div" if v>=.001 else f"{v*1e6:g} µs/div",v) for v in (.000002,.000005,.00001,.00002,.00005,.0001,.0002,.0005,.001,.002,.005,.01)],8)
        self.sweep=combo([("Auto",0),("Normal",1),("Single",2)])
        self.source=combo([("CH1",0),("CH2",1)]);self.slope=combo([("Rising",0),("Falling",1)])
        self.level=QSpinBox();self.level.setRange(0,255);self.level.setValue(64)
        self.position=QSpinBox();self.position.setRange(0,100);self.position.setValue(50);self.position.setSuffix(" %")
        for label,w in [("CH1 range",self.v1),("CH2 range",self.v2),("CH1 probe",self.probe1),("CH2 probe",self.probe2),("Sample rate",self.rate),("View timebase",self.timebase),("Trigger mode",self.sweep),("Trigger source",self.source),("Trigger edge",self.slope),("Trigger level (SDK)",self.level),("Trigger position",self.position)]:f.addRow(label,w)
        self.timebase.currentIndexChanged.connect(self.apply_timebase)
        sf.addWidget(g)
        g=QGroupBox("REFERENCE SCALING / VALIDATION");f=QVBoxLayout(g)
        self.ref_label=QLabel("Voltage conversion: raw SDK counts until reference scaling.");self.ref_label.setWordWrap(True);f.addWidget(self.ref_label)
        f.addWidget(button("Capture known DC reference point",self.capture_reference))
        f.addWidget(button("Clear reference scaling",self.clear_refs))
        f.addWidget(button("Confirm timebase comparison",self.verify_timing))
        sf.addWidget(g)
        g=QGroupBox("TEST DETAILS");f=QFormLayout(g)
        self.customer=QLineEdit();self.equipment=QLineEdit();self.operator=QLineEdit()
        self.remarks=QPlainTextEdit();self.remarks.setMaximumHeight(60)
        for label,w in [("Customer",self.customer),("Equipment",self.equipment),("Operator",self.operator),("Remarks",self.remarks)]:f.addRow(label,w)
        self.verdict_label=QLabel("NOT TESTED");self.verdict_label.setStyleSheet("font-weight:800;font-size:16px");f.addRow("Test status",self.verdict_label)
        f.addRow(button("Configure pass/fail limits",self.edit_limits));f.addRow(button("Save current test",self.save_test))
        sf.addWidget(g)
        g=QGroupBox("RECORD & EXPORT");f=QVBoxLayout(g)
        self.record_btn=button("Start recording",self.toggle_record);f.addWidget(self.record_btn)
        self.record_label=QLabel("Frame recording is idle.");f.addWidget(self.record_label)
        for title,func in [("Export measurement + waveform CSV",self.export_csv),("Export waveform PNG",self.export_png),("Generate PDF test report",self.export_pdf)]:f.addWidget(button(title,func))
        sf.addWidget(g);sf.addStretch()
        hist=QWidget();self.tabs.addTab(hist,"Customer / equipment history");hl=QVBoxLayout(hist)
        row=QHBoxLayout();self.filter_customer=QLineEdit();self.filter_customer.setPlaceholderText("Customer name");self.filter_equipment=QLineEdit();self.filter_equipment.setPlaceholderText("Equipment / motor")
        row.addWidget(QLabel("Filter"));row.addWidget(self.filter_customer);row.addWidget(self.filter_equipment);row.addWidget(button("Search / refresh",self.refresh_history));hl.addLayout(row)
        self.history=table(["ID","Created UTC","Customer","Equipment","Operator","Type","Frames","Verdict"]);hl.addWidget(self.history,1)
        row=QHBoxLayout();row.addWidget(button("Open selected session",self.open_session));row.addWidget(button("Previous frame",lambda:self.play_step(-1)));row.addWidget(button("Next frame",lambda:self.play_step(1)));row.addWidget(button("Play",self.play_recording));row.addWidget(button("Pause",self.play_timer.stop));row.addStretch()
        self.play_label=QLabel("No session loaded");row.addWidget(self.play_label);hl.addLayout(row)
        self.history.cellDoubleClicked.connect(lambda *_:self.open_session())
        self.statusBar().showMessage(f"Database: {DATA/'tests.sqlite3'}")

    def pick_dll(self):
        p,_=QFileDialog.getOpenFileName(self,"Select official HTMarch.dll",self.dll.text(),"DLL (*.dll)")
        if p:self.dll.setText(p)
    def set_status(self,text,color="#a9bfce"):
        self.status.setText(text);self.status.setStyleSheet(f"color:{color};font-weight:700;")
    def alert(self,text):
        QMessageBox.warning(self,"CustomScope",str(text))
    def settings(self):
        return {"v1":self.v1.currentData(),"v2":self.v2.currentData(),"rate":self.rate.currentData(),
                "sweep":self.sweep.currentData(),"source":self.source.currentData(),"level":self.level.value(),
                "slope":self.slope.currentData(),"position":self.position.value(),
                "probes":[self.probe1.currentData(),self.probe2.currentData()]}
    def info(self):
        return {"customer":self.customer.text().strip(),"equipment":self.equipment.text().strip(),
                "operator":self.operator.text().strip(),"remarks":self.remarks.toPlainText().strip()}
    def frame_info(self):
        return self.saved_info if self.saved_info is not None else self.info()
    def start(self):
        if self.bridge.proc.state()!=QProcess.ProcessState.NotRunning:
            self.alert("Wait for SDK worker to stop.");return
        if not Path(self.dll.text()).is_file():self.alert("Select your actual HTMarch.dll.");return
        if self.python32.text().strip() and not Path(self.python32.text().strip()).is_file():
            self.alert("Select the full path to your 32-bit python.exe, or leave the field blank to use the Python launcher.");return
        self.play_timer.stop();self.play_ids=[];self.saved_info=None;self.frame=None;self.metrics=None;self.scope_play_label.setText("Playback idle")
        self.render(True)
        self.running=True;self.connected=False;self.start_btn.setEnabled(False)
        self.set_status("Connecting…","#ffcf71")
        try:self.save_config();self.bridge.start(self.dll.text(),self.python32.text())
        except Exception as ex:self.on_error(str(ex))
    def on_ready(self,msg):
        self.sdk_cal=msg["calibration"];self.connected=True
        self.set_status("SDK + device opened; awaiting waveform","#ffcf71")
        self.acquire_timer.start();self.request()
    def request(self):
        if self.running and self.connected:self.bridge.request(self.settings())
    def on_message(self,msg):
        if not self.running:return
        if msg["kind"]=="waiting":
            self.set_status("Waiting for SDK waveform / trigger","#ffcf71");return
        try:
            refs={k:v for k,v in self.references.items() if v.get("sdk_calibration")==self.sdk_cal}
            self.frame=Frame.from_message(msg,refs,self.verified,msg["settings"]["probes"],self.sdk_cal)
            self.metrics=self.frame.metrics();self.verdict,self.details=evaluate(self.frame,self.limits,self.metrics)
            self.saved_info=None
            self.set_status("LIVE • Hantek 6022BE • actual USB acquisition","#58e3ba")
            self.render()
            if self.record_id is not None:
                verdict,details=evaluate(self.frame,self.record_limits,self.metrics)
                self.store.add(self.record_id,self.frame,self.metrics,verdict,details)
                self.record_count+=1;self.record_label.setText(f"Recording {self.record_count} acquired frames")
            if msg["settings"]["sweep"]==2:self.stop()
        except Exception as ex:self.on_error(str(ex));self.stop()
    def on_error(self,err):
        self.running=False;self.acquire_timer.stop();self.connected=False;self.finish_record()
        self.set_status("SDK ERROR — "+err[:170],"#ff9595")
        self.statusBar().showMessage(err)
        self.start_btn.setEnabled(True)
    def on_ended(self):
        self.running=False;self.connected=False;self.acquire_timer.stop();self.start_btn.setEnabled(True)
        self.finish_record()
    def stop(self):
        self.running=False;self.connected=False;self.acquire_timer.stop();self.play_timer.stop();self.finish_record();self.bridge.stop()
        self.set_status("PLAYBACK PAUSED" if self.saved_info is not None else "STOPPED • last capture frozen","#ffcf71");self.start_btn.setEnabled(True)
    def apply_timebase(self,*_):
        if self.frame is not None and self.mode.currentData() in ("overlay","diff"):
            end=min(float(self.frame.t[-1]),self.timebase.currentData()*10)
            self.plot.setXRange(0,end,padding=0)
    def autoscale(self):
        self.plot.enableAutoRange();self.plot.autoRange()
    def toggle_cursors(self,checked):
        if checked:
            xr,yr=self.plot.viewRange()
            for line,value in zip(self.lines,[xr[0]+.25*(xr[1]-xr[0]),xr[0]+.75*(xr[1]-xr[0]),yr[0]+.25*(yr[1]-yr[0]),yr[0]+.75*(yr[1]-yr[0])]):line.setValue(value)
        for line in self.lines:line.setVisible(checked)
        self.cursor_text()
    def cursor_text(self,*_):
        if not self.cursor.isChecked():
            self.cursor_label.setText("Drag to pan · mouse wheel to zoom");return
        a,b,c,d=[line.value() for line in self.lines];dx=b-a
        reciprocal=f" | 1/Δt = {1/abs(dx):.6g} Hz" if dx and self.mode.currentData() in ("overlay","diff") else ""
        self.cursor_label.setText(f"Cursor X1 {a:.6g} / X2 {b:.6g} | ΔX {dx:.6g} | ΔY {d-c:.6g}"+reciprocal)
    def set_overlay(self):
        if self.frame is None:self.alert("Capture a waveform first.");return
        self.overlay=self.frame;self.render(True)
    def clear_overlay(self):
        self.overlay=None;self.render(True)
    def render(self,reset=False):
        for c in (*self.curves,self.math,*self.refcurves):c.setData([],[])
        if self.frame is None:
            self.measure.setRowCount(0);self.frame_label.setText("No waveform acquired.");self.plot.setTitle("No acquired data");self.verdict_label.setText("NOT TESTED");return
        fr=self.frame;mode=self.mode.currentData()
        a,u1=fr.channel(0);b,u2=fr.channel(1)
        channels=[a,b];units=[u1,u2];visible=[self.show1.isChecked(),self.show2.isChecked()]
        # Do not plot raw counts and volts against one shared axis.
        display_units={u for u,v in zip(units,visible) if v}
        mixed=len(display_units)>1
        if mixed:channels=[fr.raw[0],fr.raw[1]];units=["count","count"]
        t=fr.t;note=""
        if mode=="overlay":
            for i,c in enumerate(self.curves):
                if visible[i]:c.setData(t,channels[i])
            if self.overlay is not None:
                for i,c in enumerate(self.refcurves):
                    if visible[i]:
                        y,u=self.overlay.channel(i)
                        if units[i]=="count":y=self.overlay.raw[i];u="count"
                        if u==units[i]:c.setData(self.overlay.t,y)
            self.plot.setLabel("bottom","Nominal time","s");self.plot.setLabel("left","Amplitude", "V" if "V" in units and not mixed and "V" in display_units else "count")
            if mixed:note="Mixed scaling; both traces displayed as raw counts."
        elif mode=="diff":
            self.plot.setLabel("bottom","Nominal time","s");self.plot.setLabel("left","CH1 − CH2","V")
            if u1==u2=="V":self.math.setData(t,a-b)
            else:note="Difference in volts requires reference scaling on both channels."
        elif mode=="fft":
            for i,c in enumerate(self.curves):
                if visible[i]:
                    f,z=fft(channels[i],fr.meta["fs"]);c.setData(f,z)
            self.plot.setLabel("bottom","Nominal frequency","Hz");self.plot.setLabel("left","Peak amplitude","V" if not mixed and "V" in display_units else "count")
            note="Hann-windowed FFT, DC removed." + (" Mixed scaling: raw counts." if mixed else "")
        else:
            self.plot.setLabel("bottom", "CH1",u1);self.plot.setLabel("left","CH2",u2);self.math.setData(a,b)
        self.frame_label.setText(f"{utc(fr.meta['timestamp'])} | {fr.raw.shape[1]:,} samples/ch | "
            f"{fr.meta['fs']:,} nominal Sa/s | trigger index {fr.meta['trigger']} | "
            f"{'Timing compared' if fr.meta['timing_verified'] else 'Timing NOT verified'} | "
            f"CH1 {u1}, CH2 {u2}. "+note)
        self.ref_label.setText(f"CH1: {u1}; CH2: {u2}. Settings-specific reference conversion. Timing: {'compared' if fr.meta['timing_verified'] else 'unverified'}.")
        self.measure.setRowCount(len(METRICS))
        for j,name in enumerate(METRICS):
            self.measure.setItem(j,0,item(name.replace("_"," ")))
            for i in range(2):
                m=self.metrics[f"CH{i+1}"];unit=m["unit"] if name in METRICS[:5] else ""
                self.measure.setItem(j,i+1,item(fmt(m[name])+(" "+unit if unit else "")))
        self.verdict_label.setText(self.verdict)
        self.verdict_label.setStyleSheet("font-size:16px;font-weight:800;color:"+{"PASS":"#58e3ba","FAIL":"#ff9595"}.get(self.verdict,"#ffcf71"))
        self.plot.setTitle(("Saved USB capture" if self.saved_info is not None else "Hantek USB capture")+" | "+utc(fr.meta["timestamp"])+" | "+("Timing compared" if fr.meta["timing_verified"] else "Nominal timing"))
        signature=(mode,units,visible,fr.meta["fs"])
        if reset or signature!=getattr(self,"last_view",None):
            self.last_view=signature;self.plot.enableAutoRange();self.plot.autoRange()
            if mode in ("overlay","diff"):self.apply_timebase()
        self.cursor_text()

    def capture_reference(self):
        if self.running or self.connected:
            self.alert("Stop acquisition to freeze a stable DC capture before adding a reference point.");return
        if self.frame is None or self.saved_info is not None:
            self.alert("Acquire a fresh DC waveform from the real device.");return
        fr=self.frame
        ch,ok=QInputDialog.getItem(self,"Reference channel","Choose channel",["CH1","CH2"],0,False)
        if not ok:return
        i=int(ch[-1])-1;raw=fr.raw[i].astype(float)
        if np.std(raw)>2.0 or np.ptp(raw)>12:
            self.alert("Reference is not stable DC. Connect a safe, stable measured DC reference, then acquire again.");return
        v,ok=QInputDialog.getDouble(self,"Measured reference","Enter independently measured voltage at the probe tip (V). Do not use nominal ESP32 voltage as calibration.",0,-50,50,5)
        if not ok:return
        key=ref_key(i,fr.meta["settings"],fr.meta["probes"][i])
        point=(float(raw.mean()),float(v),list(fr.meta["sdk_calibration"]))
        old=self.dc_points.get(key)
        if old is None or old[2]!=point[2]:
            self.dc_points[key]=point
            self.alert("First DC reference stored. Acquire a second distinct safe DC voltage at the SAME channel, range, probe factor and sample rate.")
        else:
            try:
                ref=two_point(old[0],old[1],point[0],point[1])
                ref["sdk_calibration"]=point[2];ref["created_utc"]=utc()
                self.references[key]=ref;self.dc_points.pop(key);self.save_config()
                self.alert("Reference conversion saved. Restart or acquire a new frame and compare with the original Hantek software. This is not a certified calibration.")
            except Exception as ex:self.alert(str(ex))
    def clear_refs(self):
        if QMessageBox.question(self,"Clear reference conversion","Clear all software reference points? This does not change the hardware calibration.")==QMessageBox.StandardButton.Yes:
            self.references.clear();self.dc_points.clear();self.save_config()
    def verify_timing(self):
        if self.frame is None or self.saved_info is not None:self.alert("Acquire a real periodic waveform first.");return
        rate=str(self.frame.meta["settings"]["rate"])
        if QMessageBox.question(self,"Verify nominal timing",
            "Confirm only if you compared measured frequency and period at this sample rate against a reliable reference or the original Hantek application. This records your confirmation, not an automatic calibration.")==QMessageBox.StandardButton.Yes:
            if rate not in self.verified:self.verified.append(rate);self.save_config()
            self.alert("Timing comparison recorded for this rate. Acquire a new frame.")
    def edit_limits(self):
        text,ok=QInputDialog.getMultiLineText(self,"Pass/fail limits",
            "One limit per line: CH1.frequency_hz,950,1050 or CH2.peak_to_peak,3.1,3.5\n"
            "Blank lower or upper bound allowed. Metric names: "+", ".join(METRICS)+"\n"
            "Voltage limits use V; time s; frequency Hz; duty %. Unqualified data cannot PASS.",self.limit_text)
        if ok:
            try:
                limits=parse_limits(text);self.limit_text=text;self.limits=limits;self.save_config()
                if self.frame is not None and self.saved_info is None:
                    self.verdict,self.details=evaluate(self.frame,self.limits,self.metrics);self.render()
            except Exception as ex:self.alert(str(ex))
    def require_info(self):
        info=self.info()
        if not all(info[k] for k in ("customer","equipment","operator")):
            self.alert("Enter customer, equipment and operator before saving a test.");return None
        return info
    def save_test(self):
        if self.frame is None or self.saved_info is not None:self.alert("Capture a real live/frozen frame first.");return
        info=self.require_info()
        if info is None:return
        try:
            sid=self.store.new_session(info,"Test",self.limits)
            self.store.add(sid,self.frame,self.metrics,self.verdict,self.details)
            self.refresh_history();self.statusBar().showMessage(f"Test {sid} saved")
        except Exception as ex:self.alert(str(ex))
    def toggle_record(self):
        if self.record_id is not None:self.finish_record();return
        if not self.running or not self.connected:self.alert("Start real acquisition first.");return
        info=self.require_info()
        if info is None:return
        try:
            self.record_limits=list(self.limits);self.record_id=self.store.new_session(info,"Recording",self.record_limits)
            self.record_count=0;self.record_btn.setText("Stop recording");self.record_label.setText("Recording 0 frames")
        except Exception as ex:self.alert(str(ex))
    def finish_record(self):
        if self.record_id is not None:
            self.record_id=None;self.record_btn.setText("Start recording");self.record_label.setText(f"Saved {self.record_count} frames (not continuous ADC stream)")
            self.refresh_history()
    def refresh_history(self):
        rows=self.store.history(self.filter_customer.text(),self.filter_equipment.text())
        self.history.setRowCount(len(rows))
        for i,row in enumerate(rows):
            for j,v in enumerate(row):self.history.setItem(i,j,item(v))
    def open_session(self):
        row=self.history.currentRow()
        if row<0:self.alert("Select a saved test or recording.");return
        sid=int(self.history.item(row,0).text())
        ids=self.store.frame_ids(sid)
        if not ids:self.alert("No captured frames in this session.");return
        self.stop();self.play_timer.stop()
        self.saved_info,_=self.store.session(sid);self.play_ids=ids;self.play_index=0;self.load_play_frame()
    def load_play_frame(self):
        if not self.play_ids:return
        self.frame,self.metrics,self.verdict,self.details=self.store.load(self.play_ids[self.play_index])
        self.set_status("PLAYBACK • previously acquired USB data","#89c7ff")
        self.play_label.setText(f"Frame {self.play_index+1}/{len(self.play_ids)}");self.scope_play_label.setText(self.play_label.text())
        self.render();self.tabs.setCurrentIndex(0)
    def play_step(self,step):
        self.play_timer.stop()
        if self.play_ids and not self.running:
            self.play_index=max(0,min(len(self.play_ids)-1,self.play_index+step));self.load_play_frame()
    def play_next(self):
        if not self.play_ids or self.play_index>=len(self.play_ids)-1:self.play_timer.stop();return
        self.play_index+=1;self.load_play_frame()
    def play_recording(self):
        if self.play_ids and not self.running:
            if self.play_index==len(self.play_ids)-1:self.play_index=0;self.load_play_frame()
            self.play_timer.start();self.tabs.setCurrentIndex(0)
    def export(self,typ,fn):
        if self.frame is None:self.alert("Acquire or load a saved frame first.");return
        path,_=QFileDialog.getSaveFileName(self,f"Export {typ}",str(Path.home()/f"hantek_{datetime.now():%Y%m%d_%H%M%S}.{typ.lower()}"),f"{typ} (*.{typ.lower()})")
        if not path:return
        if not path.lower().endswith("."+typ.lower()):path+="."+typ.lower()
        try:fn(path);self.statusBar().showMessage("Exported "+path)
        except Exception as ex:self.alert(str(ex))
    def export_csv(self):self.export("CSV",lambda p:write_csv(p,self.frame,self.metrics,self.verdict,self.details,self.frame_info()))
    def export_pdf(self):self.export("PDF",lambda p:write_pdf(p,self.frame,self.metrics,self.verdict,self.details,self.frame_info()))
    def export_png(self):
        def png(path):
            exporter=pg.exporters.ImageExporter(self.plot.plotItem);exporter.parameters()["width"]=1600;exporter.export(path)
        self.export("PNG",png)
    def closeEvent(self,event):
        self.acquire_timer.stop();self.play_timer.stop();self.finish_record();self.bridge.shutdown()
        try:self.save_config()
        except OSError:pass
        self.store.conn.close();event.accept()
