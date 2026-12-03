"""Local SQLite with immutable frame data and indexed recording/test history."""
import io
import json
import sqlite3
from datetime import datetime, timezone
import numpy as np
from signal_processing.analysis import Frame

def utc(ts=None):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="milliseconds") if ts is not None else datetime.now(timezone.utc).isoformat(timespec="milliseconds")

def pack_frame(frame):
    f = io.BytesIO()
    np.savez_compressed(f, raw=frame.raw, meta=json.dumps(frame.meta, allow_nan=False))
    return f.getvalue()

def unpack_frame(blob):
    with np.load(io.BytesIO(blob), allow_pickle=False) as z:
        return Frame(z["raw"], json.loads(z["meta"].item()))

class Store:
    def __init__(self, path):
        self.conn = sqlite3.connect(path)
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS sessions(
          id INTEGER PRIMARY KEY, created TEXT NOT NULL, customer TEXT NOT NULL,
          equipment TEXT NOT NULL, operator TEXT NOT NULL, remarks TEXT NOT NULL,
          kind TEXT NOT NULL, limits TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS frames(
          id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL REFERENCES sessions(id),
          captured TEXT NOT NULL, waveform BLOB NOT NULL, measurements TEXT NOT NULL,
          verdict TEXT NOT NULL, details TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS sessions_customer ON sessions(customer);
        CREATE INDEX IF NOT EXISTS sessions_equipment ON sessions(equipment);
        CREATE INDEX IF NOT EXISTS frames_session ON frames(session_id,id);
        """)
    def new_session(self, info, kind, limits):
        with self.conn:
            c = self.conn.execute("INSERT INTO sessions(created,customer,equipment,operator,remarks,kind,limits) VALUES(?,?,?,?,?,?,?)",
                (utc(), info["customer"], info["equipment"], info["operator"], info["remarks"], kind, json.dumps(limits)))
            return c.lastrowid
    def add(self, session_id, frame, metrics, verdict, details):
        with self.conn:
            c = self.conn.execute("INSERT INTO frames(session_id,captured,waveform,measurements,verdict,details) VALUES(?,?,?,?,?,?)",
                (session_id, utc(frame.meta["timestamp"]), pack_frame(frame), json.dumps(metrics,allow_nan=False),verdict,json.dumps(details,allow_nan=False)))
            return c.lastrowid
    def history(self, customer="", equipment=""):
        return self.conn.execute("""
        SELECT s.id,s.created,s.customer,s.equipment,s.operator,s.kind,COUNT(f.id),
        CASE WHEN SUM(f.verdict='FAIL')>0 THEN 'FAIL'
             WHEN SUM(f.verdict='UNVERIFIED')>0 THEN 'UNVERIFIED'
             WHEN SUM(f.verdict='NOT TESTED')>0 THEN 'NOT TESTED'
             WHEN COUNT(f.id)>0 THEN 'PASS' ELSE 'NO DATA' END
        FROM sessions s LEFT JOIN frames f ON s.id=f.session_id
        WHERE instr(lower(s.customer),lower(?))>0 OR ?=''
        GROUP BY s.id
        HAVING instr(lower(s.equipment),lower(?))>0 OR ?=''
        ORDER BY s.id DESC
        """, (customer,customer,equipment,equipment)).fetchall()
    def session(self, sid):
        r = self.conn.execute("SELECT customer,equipment,operator,remarks,limits FROM sessions WHERE id=?", (sid,)).fetchone()
        if r is None: raise ValueError("Session not found")
        return dict(zip(("customer","equipment","operator","remarks"),r[:4])), json.loads(r[4])
    def frame_ids(self, sid):
        return [r[0] for r in self.conn.execute("SELECT id FROM frames WHERE session_id=? ORDER BY id",(sid,))]
    def load(self, fid):
        r = self.conn.execute("SELECT waveform,measurements,verdict,details FROM frames WHERE id=?", (fid,)).fetchone()
        if r is None: raise ValueError("Frame not found")
        return unpack_frame(r[0]),json.loads(r[1]),r[2],json.loads(r[3])
