"""Offline verification, including negative controls on synthetic and perturbed copies."""
from pathlib import Path
import csv, gzip, json, unittest
from dataclasses import replace
from audit import Event, audit, compare, parse, summary, token

HERE = Path(__file__).resolve().parent

class TestAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(gzip.decompress((HERE / "trace_lines.json.gz").read_bytes()))
        cls.streams = parse(cls.data)
        cls.rows, cls.counts = audit(cls.streams)
        cls.report = summary(cls.rows,cls.counts,cls.streams,cls.data)

    def test_exact_replay(self):
        expected = json.loads((HERE/"summary.json").read_bytes())
        import hashlib
        self.assertEqual(expected.pop("pairs_sha256"),hashlib.sha256((HERE/"pairs.csv").read_bytes()).hexdigest())
        self.assertEqual(expected,self.report)
        with (HERE/"pairs.csv").open(newline="",encoding="utf-8") as f:
            self.assertEqual(list(csv.DictReader(f)),[{k:str(v) for k,v in r.items()} for r in self.rows])

    def test_identity_scope_and_nulls(self):
        e = Event("sample",32,0,0,1,"A","onCreate",{"this":"MainActivity@112","a0":"null"})
        self.assertEqual(token("MainActivity@112"),token("Context@112"))
        self.assertEqual(compare(e,"a0",e,"a0"),"both_null")
        self.assertEqual(compare(e,"a0",e,"this"),"one_null")
        self.assertEqual(compare(e,"a0",e,"a1"),"missing")
        for e2 in [replace(e,pid=987), replace(e,generation=1), replace(e,case="other")]:
            with self.assertRaises(ValueError):
                compare(e,"this",e2,"this")

    def test_pid_reuse_and_gaps(self):
        log = "D/FBTRACE (  43): s 0 A.onCreate this=MainActivity@2 a0=null t=2"
        d = dict(log_sha256={"s":""}, trace_lines=[["s",1,log],["s",2,log]])
        self.assertEqual(len(parse(d)),2)
        d["trace_lines"][1][2] = log.replace("s 0","s 3")
        with self.assertRaises(ValueError): parse(d)

    def test_opposing_host_token_stays_in_denominator(self):
        # Inject a deliberately wrong host argument into one in-memory copy.
        scope,stream = next((k,v) for k,v in self.streams.items() if k[0]=="a1" and v[0].name()=="A.onCreate")
        stream = list(stream)
        i = next(i for i,e in enumerate(stream) if e.cb=="onAttach")
        stream[i] = replace(stream[i], slots={**stream[i].slots,"a0":"Activity@ffffffff"})
        self.assertEqual(token(stream[i].slots["a0"]),"ffffffff")
        rows,_ = audit({scope:stream})
        mismatches = [r for r in rows if r["rule"]=="Host.onAttach" and r["relation"]=="unequal"]
        self.assertEqual(len(mismatches),1)
        self.assertEqual(mismatches[0]["lhs_line"],stream[i].line)

    def test_p9_and_e4(self):
        rows=[r for r in self.rows if r["case"]=="p9"]
        self.assertTrue(any(r["rule"]=="A.create_vs_save" and r["lhs_value"]=="Bundle@9db2c58"
                        and r["rhs_value"]=="Bundle@4aa0e3a" for r in rows))
        self.assertTrue(any(r["rule"]=="A.last_save_to_next_creation" and r["lhs_value"]=="Bundle@4aa0e3a"
                        and r["relation"]=="equal" for r in rows))
        late = [r for r in self.rows if r["rule"]=="F.create_vs_later_view" and r["relation"]=="one_null"]
        self.assertEqual({r["case"] for r in late},{"e4"})
        self.assertEqual(len(late),12)
        self.assertEqual(len({r["lhs_receiver"] for r in late}),3)
        self.assertEqual(self.report["rules"]["View.recreated"]["unequal"],4)
        self.assertIsNone(self.report["direct_return_to_view"])

if __name__ == "__main__":
    unittest.main(verbosity=2)
