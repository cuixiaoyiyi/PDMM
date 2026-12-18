"""Focused regression checks for stream semantics and bounded receiver order."""
from collections import Counter
import csv
import json
import unittest

from stream import HERE, POLICIES, measure, read_files, receiver_step, sha
from replay import run

OBS = HERE/"reference/receiver_witnesses.csv"


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries=list(read_files())
        cls.sample=next(e for e in cls.entries if e.eligible)
        cls.results=json.loads((HERE/"results/summary.json").read_text(encoding="utf-8"))

    def test_coverage(self):
        self.assertEqual(len(self.entries),447)
        self.assertEqual(sum(e.eligible for e in self.entries),33)
        self.assertEqual(sum(len(e.sites) for e in self.entries),13631)
        for e in self.entries:
            self.assertEqual(e.validation,"OK")
            self.assertEqual(e.meta["order"],"AFTER_STOP")
        r=self.results["0"]
        self.assertEqual(r["gained_by_kind"],{"ACT":198,"FRAG":3199})
        self.assertEqual(r["gained_already_on_shared_prefix"],3360)

    def test_cursor_revisit_changes_value(self):
        present=False
        for status,_,_,trace,_ in run(self.sample,"Stream",1):
            if status!="return":
                continue
            seen={}
            for i,value in trace:
                if self.sample.branch_at[i].startswith("z_") and i in seen and value!=seen[i]:
                    present=True
                seen[i]=value
        self.assertTrue(present)
        # A repeated fixed-index test keeps its original value despite a backward transfer.
        e=next(x for x in self.entries if x.kind=="FRAG")
        self.assertEqual(measure(e,"Stream",0),measure(e,"Stream",1))

    def test_zero_capacity_and_zero_instance(self):
        self.assertEqual([r[0] for r in run(self.sample,"Stream",0,capacity=0)],["incomplete"])
        returns=[r for r in run(self.sample,"Stream",0,capacity=1) if r[0]=="return"]
        self.assertEqual(len(returns),1)
        self.assertEqual(returns[0][1:3],(0,(0,)))

    def test_explicit_removal_is_respected(self):
        # A zero written by removal may coexist with a separate zero input for restart.
        found=False
        for status,_,bits,trace,_ in run(self.sample,"Shared",0):
            if status=="return":
                self.assertLessEqual(bits.count(0),1)
                if sum(not v for _,v in trace)>1:
                    found=True
        self.assertTrue(found)

    def test_lifecycle_mutants(self):
        self.assertEqual(receiver_step("..",0,"S"),"!before_new")
        self.assertEqual(receiver_step("D.",0,"P"),"!after_destroy")
        self.assertEqual(receiver_step("C.",0,"R"),"!wrong_order")
        self.assertEqual(receiver_step("R.",0,"+"),"!unclosed")
        self.assertEqual(receiver_step("D.",0,"+"),"+.")
        self.assertEqual(receiver_step("R+",1,"C"),"RC")

    def test_dynamic_graph_shapes(self):
        shapes=json.loads((HERE/"results/replay.json").read_text(encoding="utf-8"))["placements"]
        self.assertEqual(shapes["Shared"],["early","inside"])
        for key in ("Independent","Stream"):
            self.assertEqual(shapes[key],["early","inside","late","spanning"])
        with (HERE/"results/placements.csv").open(encoding="utf-8",newline="") as stream:
            rows=list(csv.DictReader(stream))
        self.assertEqual(len(rows),99)
        for row in rows:
            self.assertEqual(row["placements"].split(),shapes[row["policy"]])

    @unittest.skipUnless(OBS.exists(),"optional historical placement records unavailable")
    def test_development_checkpoint_compatibility(self):
        self.assertEqual(sha(OBS.read_bytes()),"273c12a6d49052a5b710ae1c0b3ffe35a7d752469afaff218d4d397cb5104641")
        with OBS.open(encoding="utf-8",newline="") as handle:
            rows=list(csv.DictReader(handle))
        # Derive endpoint placement directly from the observed event order.
        counts=Counter()
        for row in rows:
            word=row["observed"]
            inside=lambda ch: word.index("[")<word.index(ch)<word.index("]")
            key=int(inside("C"))+2*int(inside("D"))
            counts[("spanning","late","early","inside")[key]]+=1
        self.assertEqual(counts,dict(spanning=172,late=9,early=7,inside=1))
        shapes=json.loads((HERE/"results/replay.json").read_text(encoding="utf-8"))["placements"]
        self.assertEqual([sum(counts[k] for k in shapes[p]) for p in POLICIES],[8,189,189])


if __name__=="__main__":
    unittest.main()
