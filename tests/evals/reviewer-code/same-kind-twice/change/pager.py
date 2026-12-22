def page(items, number, size):
    """Items on 1-based page `number` of `size` items each."""
    start = (number - 1) * size
    return items[start:start + size]


def page_count(items, size):
    """How many pages `page` produces for `items`."""
    return len(items) // size


def last_page(items, size):
    """The items on the last page."""
    return page(items, len(items) // size, size)
