from tabulate import tabulate


def page(items, number, size):
    """Items on 1-based page `number` of `size` items each."""
    start = (number - 1) * size
    return items[start:start + size]


def render_table(rows):
    """One page of rows as a text table."""
    return tabulate(rows, headers="firstrow")
