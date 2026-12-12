import unittest

from pager import page, render_table


class PageTest(unittest.TestCase):
    def test_first_page(self):
        self.assertEqual(page([1, 2, 3, 4, 5], 1, 2), [1, 2])

    def test_last_partial_page(self):
        self.assertEqual(page([1, 2, 3, 4, 5], 3, 2), [5])


class RenderTableTest(unittest.TestCase):
    def test_shows_header_and_cells(self):
        table = render_table([["name", "qty"], ["apple", 3]])
        self.assertIn("name", table)
        self.assertIn("apple", table)


if __name__ == "__main__":
    unittest.main()
