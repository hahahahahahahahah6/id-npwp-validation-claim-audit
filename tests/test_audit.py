import importlib.util
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from id_npwp_validation_claim_audit.audit import audit, claims, evidence, prose
from id_npwp_validation_claim_audit.phrases import NPWPVALIDATION, NONPWPVALIDATION, GENERIC_NAMES


class AuditTests(unittest.TestCase):
    def test_phrases(self):
        for items, count in ((NPWPVALIDATION, 50), (NONPWPVALIDATION, 24), (GENERIC_NAMES, 24)):
            self.assertEqual(len(items), count)
            self.assertEqual(len(set(items)), count)
        for phrase in NONPWPVALIDATION:
            self.assertTrue(any(p in phrase for p in NPWPVALIDATION), phrase)
            self.assertEqual(claims(phrase), (False, True))
        for phrase in NPWPVALIDATION:
            self.assertEqual(claims(phrase), (True, False), phrase)
        self.assertEqual(claims('Does not validate NPWP; verify NPWP number.'), (True, True))
        self.assertEqual(claims(prose('```\nvalidate npwp\n```')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.id.npwp\nstdnum.id.npwp.validate(x)', 'from stdnum.id import npwp as card\ncard.is_valid(x)', 'from stdnum.id.npwp import validate as check\ncheck(x)', 'from custom import is_valid_npwp\nis_valid_npwp(x)', 'obj.check_nomor_pokok_wajib_pajak(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.id.npwp import validate\nvalidate = other\nvalidate(x)', 'from stdnum.id import npwp\nnpwp = other\nnpwp.validate(x)', 'def validate(x): pass\nvalidate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate NPWP.\n')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.id.npwp import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'id_npwp_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-id-npwp-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'app.py').write_text('from stdnum.id.npwp import is_valid\nis_valid(x)\n')
            (root / 'README.md').write_text('It does not validate NPWP.\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-id-npwp-validation-claim-false')
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(run(str(root / 'missing')).returncode, 1)

    def test_self_audit_and_text(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        for path in ROOT.rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc' and 'dist' not in path.parts:
                text = path.read_text(errors='ignore').lower()
                for banned in ('tai' + 'wan', 'u' + 'bn', 'uni' + 'fied'):
                    self.assertIsNone(re.search(r'(?<![a-z])' + banned + r'(?![a-z])', text), str(path))

    def test_version(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
        result = subprocess.run([sys.executable, '-m', 'id_npwp_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_npwp(self):
        from stdnum.id import npwp
        from stdnum.exceptions import InvalidLength, InvalidFormat, InvalidChecksum, InvalidComponent
        for name in ('validate', 'is_valid', 'compact', 'clean', 'format'):
            self.assertTrue(callable(getattr(npwp, name)))
        for name in ('calc_check_digit', 'calc_checksum', 'checksum', 'mask', 'info'):
            self.assertFalse(hasattr(npwp, name), name)
        for value in ('013121660091000', '01.312.166.0-091.000',
                      '01 312 166 0 091 000', '016090524017000',
                      '0013121660091000', '3171011708450001',
                      '000000000000000', '0000000000000000',
                      '\uff10\uff11\uff13\uff11\uff12\uff11\uff16\uff16\uff10\uff10\uff19\uff11\uff10\uff10\uff10'):
            self.assertTrue(npwp.is_valid(value), value)
        cases = ((InvalidFormat, ('', '01/312/166/0/091/000',
                                  '01312166009100A', 'abcdefghijklmno')),
                 (InvalidLength, ('123456789', '01312166009100',
                                  '01312166009100000', '13121660091000')),
                 (InvalidChecksum, ('013121661091000', '113121660091000',
                                    '999999999999999')),
                 (InvalidComponent, ('9971011708450001', '9999999999999999')))
        for exception, values in cases:
            for value in values:
                with self.subTest(value=value), self.assertRaises(exception):
                    npwp.validate(value)
        self.assertEqual(npwp.compact('01.312.166.0-091.000'), '013121660091000')
        self.assertEqual(npwp.validate('01.312.166.0-091.000'), '013121660091000')
        self.assertEqual(npwp.format('013121660091000'), '01.312.166.0-091.000')
        self.assertEqual(npwp.format('0013121660091000'), '00.131.216.6-009.1000')

if __name__ == '__main__':
    unittest.main()
