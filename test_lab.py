import json, subprocess, sys, tempfile, unittest, sqlite3
from pathlib import Path
P=Path(__file__).with_name("lab.py")
class CLI(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=str(Path(self.tmp.name)/"demo.db")
        self.ok("init")
    def tearDown(self):self.tmp.cleanup()
    def args(self,*a):return [sys.executable,"-B",str(P),"--db",self.db,*map(str,a)]
    def run_cmd(self,*a):return subprocess.run(self.args(*a),capture_output=True,text=True,timeout=10)
    def ok(self,*a):
        r=self.run_cmd(*a);self.assertEqual(r.returncode,0,r.stderr);return json.loads(r.stdout)
    def err(self,*a):
        r=self.run_cmd(*a);self.assertEqual(r.returncode,2,r.stderr);return json.loads(r.stderr)["error"]
    def event(self,cmd,actor="A01",event="E001",req="Q001",at=10):
        return [cmd,"--request",req,"--actor",actor,"--event",event,"--at",str(at)]
    def sub(self,actor="A01",event="E001",req="Q001",at=10,kind="access",ttl=10):
        return self.event("submit",actor,event,req,at)+["--kind",kind,"--ttl",str(ttl)]
    def approve(self):return self.ok(*self.event("approve","R01","E002",at=15))
    def test_flow(self):
        self.assertEqual(self.ok(*self.sub())["request"]["status"],"pending")
        self.assertEqual(self.approve()["request"]["reviewer"],"R01")
        self.assertEqual(self.ok(*self.event("fulfill","P01","E003",at=20))["request"]["status"],"fulfilled")
    def test_other_kinds(self):
        for k,n in (("correction","002"),("deletion","003")):
            self.assertEqual(self.ok(*self.sub(event="E"+n,req="Q"+n,kind=k))["request"]["kind"],k)
    def test_no_payload(self):
        r=self.run_cmd(*self.sub(),"--payload","fictional");self.assertNotEqual(r.returncode,0)
        with sqlite3.connect(self.db) as db:self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0],0)
    def test_bad_kind(self):self.assertEqual(self.err(*self.sub(kind="other")),"unknown kind")
    def test_bad_id(self):self.assertEqual(self.err(*self.sub(req="free text")),"invalid id")
    def test_bad_ttl(self):
        for n in (0,1001):self.assertEqual(self.err(*self.sub(ttl=n)),"invalid ttl")
    def test_bad_time(self):self.assertEqual(self.err(*self.sub(at=-1)),"invalid tick")
    def test_unknown_actor(self):self.assertEqual(self.err(*self.sub(actor="X99")),"unknown actor")
    def test_wrong_role(self):self.assertEqual(self.err(*self.sub(actor="R01")),"not authorized")
    def test_segregation(self):
        self.ok(*self.sub(actor="D01"))
        self.assertEqual(self.err(*self.event("approve","D01","E002",at=11)),"segregation")
    def test_before_approval(self):
        self.ok(*self.sub())
        self.assertEqual(self.err(*self.event("fulfill","P01","E002",at=12)),"invalid state")
    def test_expiry(self):
        self.ok(*self.sub())
        self.assertEqual(self.err(*self.event("approve","R01","E002",at=21)),"deadline passed")
        self.assertEqual(self.err(*self.event("expire","R01","E003",at=20)),"deadline not passed")
        self.assertEqual(self.ok(*self.event("expire","R01","E003",at=21))["request"]["status"],"expired")
    def test_expire_assigned_reviewer(self):
        self.ok(*self.sub());self.approve()
        self.assertEqual(self.err(*self.event("expire","R02","E003",at=21)),"not authorized")
        self.ok(*self.event("expire","R01","E003",at=21))
        self.assertEqual(self.ok("audit","--request","Q001","--actor","R01")[-1]["action"],"expire")
    def test_pending_expire_audit(self):
        self.ok(*self.sub()); self.ok(*self.event("expire","R02","E002",at=21))
        self.assertEqual(self.ok("audit","--request","Q001","--actor","R02")[-1]["action"],"expire")
    def test_missing_read_is_opaque(self):
        self.assertEqual(self.err("show","--request","Q999","--actor","A02"),"not authorized")
    def test_time_regression(self):
        self.ok(*self.sub())
        self.assertEqual(self.err(*self.event("approve","R01","E002",at=9)),"time regression")
    def test_deny_terminal(self):
        self.ok(*self.sub())
        self.ok(*self.event("deny","R01","E002",at=11))
        self.assertEqual(self.err(*self.event("approve","R02","E003",at=12)),"invalid state")
    def test_fulfill_deadline(self):
        self.ok(*self.sub());self.approve()
        self.assertEqual(self.err(*self.event("fulfill","P01","E003",at=21)),"deadline passed")
    def test_idempotent(self):
        first=self.ok(*self.sub());self.approve()
        replay=self.ok(*self.sub())
        self.assertTrue(replay["replayed"]);self.assertEqual(replay["request"],first["request"])
    def test_conflicting_event(self):
        self.ok(*self.sub());self.assertEqual(self.err(*self.sub(kind="deletion")),"event conflict")
    def test_duplicate_request(self):
        self.ok(*self.sub());self.assertEqual(self.err(*self.sub(event="E002")),"request conflict")
    def test_reads(self):
        self.ok(*self.sub());self.approve()
        self.assertEqual(self.ok("show","--request","Q001","--actor","A01")["status"],"approved")
        self.assertEqual(self.err("show","--request","Q001","--actor","A02"),"not authorized")
        self.assertEqual(self.err("audit","--request","Q001","--actor","A01"),"not authorized")
        audit=self.ok("audit","--request","Q001","--actor","R01")
        self.assertEqual([x["action"] for x in audit],["submit","approve"])
        self.assertNotIn("fingerprint",audit[0])
    def test_concurrent_retry(self):
        ps=[subprocess.Popen(self.args(*self.sub()),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) for _ in range(4)]
        vals=[]
        for p in ps:
            out,err=p.communicate(timeout=10);self.assertEqual(p.returncode,0,err);vals.append(json.loads(out))
        self.assertEqual(sum(not x["replayed"] for x in vals),1)
        with sqlite3.connect(self.db) as db:self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0],1)
    def test_concurrent_conflict(self):
        self.ok(*self.sub())
        args=[self.event("approve","R01","E002",at=11),self.event("deny","R02","E003",at=12)]
        ps=[subprocess.Popen(self.args(*a),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) for a in args]
        for p in ps:p.communicate(timeout=10)
        self.assertEqual(sorted(p.returncode for p in ps),[0,2])
        with sqlite3.connect(self.db) as db:self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0],2)
if __name__=="__main__":unittest.main()
