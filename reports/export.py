"""Reports and data exports; no fabricated data or unlabeled engineering units."""
import csv
import json
import numpy as np
from database.store import utc

def write_csv(path, frame, metrics, verdict, details, info):
    # Excel-friendly UTF-8 BOM. One self-describing waveform CSV.
    with open(path,"w",newline="",encoding="utf-8-sig") as f:
        w=csv.writer(f)
        w.writerow(["Field","Value"])
        for key,value in info.items():
            # Avoid spreadsheet formula injection in free-text fields.
            value=str(value)
            w.writerow([key, "'"+value if value.lstrip().startswith(("=","+","-","@")) else value])
        w.writerow(["Captured UTC",utc(frame.meta["timestamp"])])
        w.writerow(["Source",frame.meta["source"]])
        w.writerow(["Nominal sampling rate (Hz)",frame.meta["fs"]])
        w.writerow(["Timing compared with original",frame.meta["timing_verified"]])
        w.writerow(["Settings",json.dumps(frame.meta["settings"])])
        w.writerow(["Probe factors",json.dumps(frame.meta["probes"])])
        w.writerow(["Reference coefficients",json.dumps(frame.meta["references"])])
        w.writerow(["Pass/fail",verdict])
        w.writerow([])
        w.writerow(["Channel","Metric","Value","Amplitude unit"])
        for ch,m in metrics.items():
            for name,value in m.items():
                if name!="unit": w.writerow([ch,name,value,m["unit"] if name in ("maximum","minimum","peak_to_peak","rms","average") else ""])
        w.writerow([])
        w.writerow(["Limit","Value","Minimum","Maximum","Result"])
        for d in details: w.writerow([d["key"],d["value"],d["min"],d["max"],d["result"]])
        w.writerow([])
        a,u1=frame.channel(0); b,u2=frame.channel(1)
        w.writerow(["Time_nominal_s","CH1_raw","CH2_raw","CH1_"+u1,"CH2_"+u2])
        w.writerows(zip(frame.t,frame.raw[0],frame.raw[1],a,b))

def write_pdf(path, frame, metrics, verdict, details, info):
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak
    from reportlab.graphics.shapes import Drawing, Rect, Line, String, PolyLine
    from xml.sax.saxutils import escape
    st=getSampleStyleSheet()
    story=[]
    def p(t, style="BodyText"):
        story.append(Paragraph(escape(str(t)).replace("\n","<br/>"),st[style]))
    p("Hantek 6022BE | Electrical waveform test","Title")
    p("Status: "+verdict,"Heading2")
    for k,v in info.items(): p(f"{k.title()}: {v}")
    p("Capture UTC: "+utc(frame.meta["timestamp"]))
    p(f"Nominal sampling rate: {frame.meta['fs']:,} Sa/s | Timing comparison: {'recorded' if frame.meta['timing_verified'] else 'not recorded'}")
    p("Engineering validation required. No calibration certificate or instrument safety certification is provided.")
    p("Setup: "+json.dumps(frame.meta["settings"]))
    p("Probe factors: "+json.dumps(frame.meta["probes"]))
    for i,ref in enumerate(frame.meta["references"]):
        p(f"CH{i+1} reference scaling: "+("none; raw SDK counts" if not ref else json.dumps(ref)))
    for i in range(2):
        y,u=frame.channel(i)
        d=Drawing(475,160)
        left,bottom,width,height=48,28,410,105
        lo,hi=float(y.min()),float(y.max())
        if hi==lo: lo-=1;hi+=1
        d.add(Rect(left,bottom,width,height,strokeColor=colors.HexColor("#adb5bd"),fillColor=None))
        for j in range(1,10): d.add(Line(left+j*width/10,bottom,left+j*width/10,bottom+height,strokeColor=colors.HexColor("#e4e8ed")))
        n=len(y)
        pts=[]
        # Min/max envelope per horizontal pixel preserves narrow pulses in printed view.
        for idx in np.array_split(np.arange(n),410):
            segment=y[idx]
            for k in sorted({int(idx[np.argmin(segment)]),int(idx[np.argmax(segment)])}):
                pts.extend([left+width*k/(n-1),bottom+height*(y[k]-lo)/(hi-lo)])
        d.add(PolyLine(pts,strokeColor=colors.HexColor("#a66a00" if i==0 else "#007c83"),strokeWidth=.7))
        d.add(String(left,146,f"CH{i+1} ({u})",fontSize=10))
        d.add(String(2,bottom,f"{lo:.4g}",fontSize=8))
        d.add(String(2,bottom+height-3,f"{hi:.4g}",fontSize=8))
        d.add(String(left,13,"0 s",fontSize=8))
        d.add(String(left+width-70,13,f"{frame.t[-1]:.6g} s",fontSize=8))
        story.append(d)
    story.append(PageBreak())
    p("Automatic measurements","Heading2")
    def fmt(x): return "N/A" if x is None else f"{x:.6g}"
    rows=[["Metric","CH1 ("+metrics["CH1"]["unit"]+")","CH2 ("+metrics["CH2"]["unit"]+")"]]
    for name in metrics["CH1"]:
        if name!="unit": rows.append([name,fmt(metrics["CH1"][name]),fmt(metrics["CH2"][name])])
    def table(rows,widths):
        t=Table(rows,colWidths=widths,repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#22334a")),("TEXTCOLOR",(0,0),(-1,0),colors.white),
            ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#f0f4f7")]),("FONTSIZE",(0,0),(-1,-1),9),
            ("BOTTOMPADDING",(0,0),(-1,-1),6),("TOPPADDING",(0,0),(-1,-1),6)]))
        story.append(t)
    table(rows,[190,140,140])
    p("Configured limits","Heading2")
    if details:
        table([["Metric","Value","Min","Max","Result"]]+[[d["key"],fmt(d["value"]),fmt(d["min"]),fmt(d["max"]),d["result"]] for d in details],
              [160,78,70,70,92])
    else: p("No limits configured.")
    p("Frequency and time values use the SDK's nominal sampling rate. Rise/fall values below two sample intervals are not reported.")
    SimpleDocTemplate(str(path),pagesize=A4,rightMargin=52,leftMargin=52,topMargin=42,bottomMargin=42).build(story)
