"""Synthetic metadata workflow, never a real privacy system."""
import argparse, json, re, sqlite3, sys

ACTORS = {"A01":{"requester"}, "A02":{"requester"}, "R01":{"reviewer"}, "R02":{"reviewer"}, "D01":{"requester","reviewer"}, "P01":{"processor"}}
KINDS = ("access","correction","deletion")
SCHEMA = """
CREATE TABLE IF NOT EXISTS requests(
 id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN('access','correction','deletion')),
 owner TEXT NOT NULL, reviewer TEXT, status TEXT NOT NULL CHECK(status IN('pending','approved','denied','fulfilled','expired')),
 created INTEGER NOT NULL, deadline INTEGER NOT NULL, last_tick INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS events(
 seq INTEGER PRIMARY KEY, event_id TEXT NOT NULL UNIQUE, request_id TEXT NOT NULL REFERENCES requests(id),
 action TEXT NOT NULL, actor TEXT NOT NULL, tick INTEGER NOT NULL, fingerprint TEXT NOT NULL, result TEXT NOT NULL);
"""
class Rejected(Exception):pass
def require(cond,msg):
    if not cond:raise Rejected(msg)
def encode(o):return json.dumps(o,sort_keys=True,separators=(",",":"))
def ident(s,prefix):
    require(isinstance(s,str) and re.fullmatch(prefix+r"[0-9]{3}",s),"invalid id")
def tick(x):
    require(type(x) is int and 0<=x<=1000000,"invalid tick")

def output(row):
    return dict(row)

def command(db,a):
    if a.cmd=="init":
        db.executescript(SCHEMA)
        return {"initialized":True}
    ident(a.request,"Q")
    require(a.actor in ACTORS,"unknown actor")
    if a.cmd in ("show","audit"):
        db.execute("BEGIN")
        row=db.execute("SELECT * FROM requests WHERE id=?",(a.request,)).fetchone()
        require(row is not None,"not authorized")
        if a.cmd=="audit":
            require("reviewer" in ACTORS[a.actor] and a.actor in (row["reviewer"],) and a.actor!=row["owner"],"not authorized")
            return [output(x) for x in db.execute("SELECT seq,event_id,request_id,action,actor,tick FROM events WHERE request_id=? ORDER BY seq",(a.request,))]
        require(a.actor in (row["owner"],row["reviewer"]),"not authorized")
        return output(row)
    ident(a.event,"E");tick(a.at)
    roles=ACTORS[a.actor]
    require({"submit":"requester","approve":"reviewer","deny":"reviewer","fulfill":"processor","expire":"reviewer"}[a.cmd] in roles,"not authorized")
    if a.cmd=="submit":
        require(a.kind in KINDS,"unknown kind")
        require(1<=a.ttl<=1000 and a.at+a.ttl<=1000000,"invalid ttl")
    # Only bounded, allowlisted metadata, no free text, content or payload.
    args={k:getattr(a,k) for k in ("cmd","actor","request","event","at")}
    if a.cmd=="submit":args.update(kind=a.kind,ttl=a.ttl)
    fp=encode(args)
    db.execute("BEGIN IMMEDIATE")
    old=db.execute("SELECT fingerprint,result FROM events WHERE event_id=?",(a.event,)).fetchone()
    if old:
        require(old["fingerprint"]==fp,"event conflict")
        return {"replayed":True,"request":json.loads(old["result"])}
    row=db.execute("SELECT * FROM requests WHERE id=?",(a.request,)).fetchone()
    if a.cmd=="submit":
        require(row is None,"request conflict")
        db.execute("INSERT INTO requests VALUES(?,?,?,NULL,'pending',?,?,?)",(a.request,a.kind,a.actor,a.at,a.at+a.ttl,a.at))
    else:
        require(row is not None,"request unavailable")
        require(a.at>=row["last_tick"],"time regression")
        if a.cmd in ("approve","deny"):
            require(a.actor!=row["owner"],"segregation")
            require(row["status"]=="pending","invalid state")
            require(a.at<=row["deadline"],"deadline passed")
            db.execute("UPDATE requests SET reviewer=?,status=?,last_tick=? WHERE id=?",(a.actor,"approved" if a.cmd=="approve" else "denied",a.at,a.request))
        elif a.cmd=="fulfill":
            require(a.actor not in (row["owner"],row["reviewer"]),"segregation")
            require(row["status"]=="approved","invalid state")
            require(a.at<=row["deadline"],"deadline passed")
            db.execute("UPDATE requests SET status='fulfilled',last_tick=? WHERE id=?",(a.at,a.request))
        elif a.cmd=="expire":
            require(a.actor!=row["owner"],"segregation")
            require(row["status"] in ("pending","approved"),"invalid state")
            require(row["reviewer"] in (None,a.actor),"not authorized")
            require(a.at>row["deadline"],"deadline not passed")
            db.execute("UPDATE requests SET reviewer=?,status='expired',last_tick=? WHERE id=?",(a.actor,a.at,a.request))
    result=output(db.execute("SELECT * FROM requests WHERE id=?",(a.request,)).fetchone())
    db.execute("INSERT INTO events(event_id,request_id,action,actor,tick,fingerprint,result) VALUES(?,?,?,?,?,?,?)",(a.event,a.request,a.cmd,a.actor,a.at,fp,encode(result)))
    return {"replayed":False,"request":result}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",required=True)
    subs=p.add_subparsers(dest="cmd",required=True)
    subs.add_parser("init")
    for name in ("submit","approve","deny","fulfill","expire","show","audit"):
        s=subs.add_parser(name)
        s.add_argument("--request",required=True)
        s.add_argument("--actor",required=True)
        if name not in ("show","audit"):
            s.add_argument("--event",required=True)
            s.add_argument("--at",type=int,required=True)
        if name=="submit":
            s.add_argument("--kind",required=True)
            s.add_argument("--ttl",type=int,required=True)
    a=p.parse_args()
    try:
        with sqlite3.connect(a.db,timeout=5) as db:
            db.row_factory=sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            result=command(db,a)
        print(encode(result))
        return 0
    except Rejected as e:
        print(encode({"error":str(e)}),file=sys.stderr)
        return 2
    except sqlite3.Error:
        # Avoid echoing local path, SQL or arguments.
        print(encode({"error":"database unavailable"}),file=sys.stderr)
        return 3
if __name__=="__main__":sys.exit(main())
