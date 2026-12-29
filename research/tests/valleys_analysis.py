
"""Analytic sinusoids and noise to test off-partial measurement."""
import sys
from pathlib import Path
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import valleys


def probe(added, gain=1., lead=.16):
    rate = 48000
    t = np.maximum(0., np.arange(3*rate)/rate-lead)
    b = .0007
    n = np.arange(1, 10)
    f = 444*n*np.sqrt((1+b*n*n)/(1+b))
    y = np.sin(2*np.pi*t[:, None]*f)@(1./n)
    y += added*np.sin(2*np.pi*t*1710)
    y *= .32*np.exp(-t*1.6)
    return valleys.analyze(rate, gain*np.column_stack((y, y*.8)), 69)


class Valleys(unittest.TestCase):
    def test_interleaved(self):
        pure = probe(0)
        plus = probe(.12)
        self.assertAlmostEqual(pure['B'], .0007, delta=.00002)
        a, b = (p['bands'][3][2]['outside'] for p in (pure, plus))
        self.assertGreater(b-a, 45)
        self.assertLess(b, -16)
        self.assertGreater(b, -40)
        self.assertIsNotNone(pure['preroll'])

    def test_scaling(self):
        a, b = probe(.01), probe(.01, gain=.3)
        for w1, w2 in zip(a['bands'], b['bands'], strict=True):
            for row1, row2 in zip(w1, w2, strict=True):
                for key, value in row1.items():
                    if value is not None:
                        self.assertAlmostEqual(value, row2[key], places=4)

    def test_preroll(self):
        signal = probe(.06, lead=.01)
        self.assertIsNone(signal['preroll'])
        summary = valleys.summarize([dict(real=signal, synth=signal)])
        sample = summary['outside'][3][2]
        self.assertEqual(sample['full']['n'], 1)
        self.assertEqual(sample['full']['mae'], 0.)
        self.assertEqual(sample['above']['n'], 0)


if __name__ == '__main__':
    unittest.main()
