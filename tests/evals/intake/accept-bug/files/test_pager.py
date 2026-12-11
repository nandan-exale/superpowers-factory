import unittest

from pager import page, page_count


class PageTest(unittest.TestCase):
    def test_first_page(self):
        self.assertEqual(page([1, 2, 3, 4, 5], 1, 2), [1, 2])

    def test_last_partial_page(self):
        self.assertEqual(page([1, 2, 3, 4, 5], 3, 2), [5])


class PageCountTest(unittest.TestCase):
    def test_exact_multiple(self):
        self.assertEqual(page_count([1, 2, 3, 4], 2), 2)


if __name__ == "__main__":
    unittest.main()
