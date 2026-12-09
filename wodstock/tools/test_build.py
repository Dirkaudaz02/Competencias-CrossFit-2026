import copy
import json
import tempfile
import unittest
from pathlib import Path
import build as b

def get(n):
    return json.loads((b.ROOT/"data"/n).read_text())

class GuardTests(unittest.TestCase):
    def setUp(self):
        self.agenda=get("cronograma.json")
        self.roster=get("heats.json")
        self.scores=get("puntajes.json")
        self.base={**self.agenda, "athletes": self.roster["athletes"], "assignments":[]}

    def feed(self,*entries,day=12):
        self.roster["days"]=[dict(day=day,source="Fixture de prueba, no publicable",athletes=list(entries))]
        return b.checked(self.agenda,self.roster,self.scores)

    def test_real_unmodified(self):
        out,_,_=b.checked(self.agenda,self.roster,self.scores)
        self.assertEqual((len(out),len(self.roster["athletes"]),len(self.agenda["schedule"])),(0,619,203))

    def test_time_change_and_canonical_name(self):
        out,slots,_=self.feed(dict(name="fabian rubio",heat=12,lane=14))
        self.assertEqual(out,[dict(day=12,name="Fabián Rubio",heat=12,lane=14)])
        ch=b.note_changes(self.base,{"assignments":out},slots)
        self.assertEqual([(x["fromTime"],x["toTime"],x["fromConfirmed"]) for x in ch],
                         [("09:28","09:42",False),("11:56","12:13",False)])

    def test_lane_collision(self):
        other=next(a["name"] for a in self.roster["athletes"] if a["heat"]==12)
        with self.assertRaisesRegex(ValueError,"Carril duplicado"):
            self.feed(dict(name="Fabián Rubio",heat=12,lane=4),dict(name=other,heat=12,lane=4))

    def test_unknown_name(self):
        with self.assertRaisesRegex(ValueError,"sin coincidencia única"):
            self.feed(dict(name="Nombre de prueba inexistente",heat=12,lane=14))

    def test_wrong_category(self):
        with self.assertRaisesRegex(ValueError,"Cambio de categoría"):
            self.feed(dict(name="Fabián Rubio",heat=1,lane=4))

    def test_duplicate_name(self):
        x=dict(name="Fabián Rubio",heat=12,lane=14)
        with self.assertRaisesRegex(ValueError,"Participante duplicado"):
            self.feed(x,{**x,"lane":15})

    def test_cross_venue_overlap_same_athlete(self):
        first,second=[s for s in self.agenda["schedule"] if s["day"]==12 and s["heat"]==12]
        self.agenda["schedule"]=[s for s in self.agenda["schedule"] if not
            (s["day"]==12 and s["venue"]==second["venue"] and s["time"] in
             ("09:34","09:51"))]
        second["time"]=first["time"]
        with self.assertRaisesRegex(ValueError,"Cruce horario para Fabián Rubio"):
            self.feed(dict(name="Fabián Rubio",heat=12,lane=14))

    def test_without_lane_only_omits_lane(self):
        out,_,_=self.feed(dict(name="Fabián Rubio",heat=12))
        self.assertNotIn("lane",out[0])

    def test_verified_assignment_not_silently_removed(self):
        self.base["assignments"]=[dict(day=12,name="Fabián Rubio",heat=12,lane=14)]
        with self.assertRaisesRegex(ValueError,"elimina asignaciones oficiales"):
            b.note_changes(self.base,{"assignments":[]},{})

    def test_ambiguous_friday_names(self):
        other=next(a for a in self.roster["athletes"] if a["heat"]==12)
        other["name"]="Fabian Rubio"
        with self.assertRaisesRegex(ValueError,"Nombre ambiguo"):
            self.feed(dict(name="Fabián Rubio",heat=12,lane=14))

    def test_invalid_data_keeps_existing_html(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)
            self.roster["days"]=[dict(day=12,source="fixture",athletes=[dict(name="Fabián Rubio",heat=100)])]
            for n,data in zip(("cronograma.json","heats.json","puntajes.json"),(self.agenda,self.roster,self.scores)):
                (p/n).write_text(json.dumps(data))
            output=p/"index.html"
            output.write_text("previous")
            with self.assertRaises(ValueError):
                b.build(b.ROOT,p,output,p/"no-baseline",True)
            self.assertEqual(output.read_text(),"previous")

if __name__=="__main__":
    unittest.main()
