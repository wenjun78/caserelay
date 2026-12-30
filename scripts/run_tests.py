"""Offline test suite. No service account or company inputs required."""
from pathlib import Path
import sys
import unittest

if __name__=='__main__':
    sys.dont_write_bytecode=True
    suite=unittest.defaultTestLoader.discover(str(Path(__file__).resolve().parent/'tests'))
    sys.exit(0 if unittest.TextTestRunner(verbosity=1).run(suite).wasSuccessful() else 1)
