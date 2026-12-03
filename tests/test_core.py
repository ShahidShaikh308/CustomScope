# Numerical fixtures are used ONLY in unit tests; never in live acquisition.
import base64
import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
from signal_processing.analysis import Frame, measure, fft, two_point, parse_limits, evaluate
from database.store import Store,pack_frame,unpack_frame
from reports.export import write_csv,write_pdf

def fixture(qualified=True):
    fs=1_000_000
    t=np.arange(10000)/fs
    a=np.where((t*1000)%1<.5,200,100).astype("<i2")
    b=np.where((t*1000)%1<.25,180,100).astype("<i2")
    ref=two_point(100,0,200,3.3)
    meta={"timestamp":1700000000.,"fs":fs,"settings":{"v1":5,"v2":5,"rate":14,"sweep":0,"source":0,"level":64,"slope":0,"position":50,"probes":[1,1]},
          "trigger":0,"sdk_result":1,"references":[ref,ref] if qualified else [None,None],"probes":[1,1],
          "timing_verified":qualified,"sdk_calibration":[0]*32,"source":"UNIT TEST ONLY"}
    return Frame(np.stack([a,b]),meta)

class CoreTests(unittest.TestCase):
    def test_square(self):
        fr=fixture();m=fr.metrics()["CH1"]
        self.assertAlmostEqual(m["maximum"],3.3)
        self.assertAlmostEqual(m["minimum"],0)
        self.assertAlmostEqual(m["peak_to_peak"],3.3)
        self.assertAlmostEqual(m["rms"],3.3/np.sqrt(2),places=2)
        self.assertAlmostEqual(m["frequency_hz"],1000,delta=2)
        self.assertAlmostEqual(m["duty_pct"],50,delta=.3)
        self.assertIsNone(m["rise_s"]) # transition below 2 samples
    def test_dc(self):
        m=measure(np.ones(10000),1e6)
        self.assertIsNone(m["frequency_hz"]);self.assertEqual(m["rms"],1)
    def test_ramp(self):
        # 20 samples rising, 20 samples falling, with plateaus
        y=np.tile(np.r_[np.zeros(100),np.linspace(0,1,21),np.ones(100),np.linspace(1,0,21)],40)
        m=measure(y,1e6)
        self.assertAlmostEqual(m["rise_s"],16e-6,places=8)
        self.assertAlmostEqual(m["fall_s"],16e-6,places=8)
    def test_fft(self):
        t=np.arange(10000)/1e6
        f,y=fft(2*np.sin(2*np.pi*1000*t),1e6)
        self.assertEqual(f[np.argmax(y)],1000);self.assertAlmostEqual(max(y),2,places=3)
    def test_limits(self):
        limits=parse_limits("CH1.frequency_hz,950,1050\nCH1.peak_to_peak,3,3.6")
        self.assertEqual(evaluate(fixture(),limits)[0],"PASS")
        self.assertEqual(evaluate(fixture(False),limits)[0],"UNVERIFIED")
        self.assertEqual(evaluate(fixture(),parse_limits("CH1.maximum,0,2"))[0],"FAIL")
        for s in ["CH3.rms,0,1","CH1.rms,3,1","CH1.rms,nan,1","CH1.rms,,"]:
            with self.assertRaises(ValueError):parse_limits(s)
    def test_store_and_exports(self):
        fr=fixture()
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);db=Store(p/"db.sqlite")
            info={"customer":"Acme & Co","equipment":"Test motor","operator":"Rocky","remarks":"Test <only>"}
            m=fr.metrics();limits=parse_limits("CH1.maximum,3,3.5");v,d=evaluate(fr,limits,m)
            sid=db.new_session(info,"Recording",limits);fid=db.add(sid,fr,m,v,d)
            loaded,m2,v2,d2=db.load(fid)
            np.testing.assert_array_equal(loaded.raw,fr.raw)
            self.assertEqual(loaded.meta,fr.meta);self.assertEqual(m,m2);self.assertEqual(v,v2)
            self.assertEqual(db.history("acme","motor")[0][6],1)
            self.assertEqual(db.history("missing","motor"),[])
            self.assertEqual(db.history("acme","missing"),[])
            write_csv(p/"sample.csv",fr,m,v,d,info)
            write_pdf(p/"sample.pdf",fr,m,v,d,info)
            self.assertTrue((p/"sample.pdf").read_bytes().startswith(b"%PDF"))
            self.assertIn("CH1_raw",(p/"sample.csv").read_text(encoding="utf-8-sig"))
            db.conn.close()
    def test_frame_message(self):
        fr=fixture()
        msg={"kind":"frame","a":base64.b64encode(fr.raw[0].tobytes()).decode(),"b":base64.b64encode(fr.raw[1].tobytes()).decode(),
             "n":10000,**{k:fr.meta[k] for k in ["timestamp","fs","settings","trigger","sdk_result"]}}
        r=Frame.from_message(msg,{},[],[1,1],[0]*32)
        np.testing.assert_array_equal(r.raw,fr.raw);self.assertEqual(r.channel(0)[1],"count")

if __name__=="__main__":
    unittest.main()
