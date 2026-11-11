import unittest
from movesight import __version__


class BootstrapTests(unittest.TestCase):
    def test_version_is_explicit(self):
        self.assertEqual(__version__, "0.1.0")

    def test_module_boundaries_exist(self):
        import movesight.vision
        import movesight.motion
        import movesight.coaching
        import movesight.application


if __name__ == "__main__":
    unittest.main()
