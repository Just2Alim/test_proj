import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import rbi


class Portal(unittest.TestCase):
    def test_private_build(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(rbi, 'ROOT', tmp):
            root = Path(tmp)
            (root/'dashboard').mkdir()
            (root/'dashboard/template.html').write_text('/*DATA-START*//*DATA-END*/')
            (root/'config').mkdir()
            (root/'config/region.md').write_text('РЕГИОН: РК', encoding='utf8')
            (root/'data/daily').mkdir(parents=True)
            daily = root/'data/daily/observations.json'
            daily.write_text(json.dumps({'region':'Другой регион','day':'foreign'}))
            snap = {k:[] for k in ('indicators','actions','warnings','opportunities','competitors','gaps')}
            snap['region']='РК'
            latest=root/'data/latest.json'
            latest.write_text(json.dumps(snap))
            run=root/'data/runs/20261220-080000-weekly'
            run.mkdir(parents=True)
            (run/'snapshot.json').write_text(json.dumps(snap))
            (run/'report.md').write_text('</script><script>alert(1)</script>')
            with patch.object(rbi,'LATEST',str(latest)), patch.object(rbi,'status',return_value={}):
                rbi.build_dashboard()
                target=root/'dashboard/build/index.html'
                good=target.read_bytes()
                self.assertNotIn(b'foreign',good)
                self.assertNotIn(b'</script>',good)
                self.assertIn(b'20261220-080000-weekly',good)
                latest.write_text(json.dumps(dict(snap,region='Other')))
                with self.assertRaises(SystemExit):
                    rbi.build_dashboard()
                self.assertEqual(target.read_bytes(),good)
