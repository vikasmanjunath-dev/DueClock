"""E13: data tables turn into blocks on a narrow screen on every page."""
from dueclock.core.polish import stack_tables


def test_a_data_table_gets_a_heading_row_of_its_own_and_labelled_cells():
    out = stack_tables('<table><tr><th>Buyer</th><th>Outstanding</th><th>Share</th></tr><tr><td>A</td><td>1</td><td>2</td></tr></table>')
    assert out.startswith('<table class="stack"><thead><tr><th>Buyer</th>') and '<td data-label="Share">2</td>' in out


def test_an_existing_thead_is_not_doubled_and_an_empty_row_keeps_its_span():
    out = stack_tables('<table><thead><tr><th>A</th><th>B</th><th>C</th></tr></thead><tbody><tr><td colspan=3>none</td></tr></tbody></table>')
    assert out.count("<thead>") == 1 and "<td colspan=3>none</td>" in out


def test_small_tables_row_headings_and_classed_tables_are_left_alone():
    for src in ('<table><tr><th>Reason</th><th>Count</th></tr><tr><td>x</td><td>1</td></tr></table>', '<table><tr><th>K</th><td>v</td></tr></table>',
                '<table class="pre"><tr><th>A</th><th>B</th><th>C</th></tr></table>', '<table><tr><th>A</th><th>B</th><th>C</th></tr><tr><th>row</th><td>1</td><td>2</td></tr></table>'):
        assert stack_tables(src) == src
