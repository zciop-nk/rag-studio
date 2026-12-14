# Excel two-sheet calculation

Select the base sheet and a distinct visible lookup sheet, the header row on each, and an explicit exact key for each. The lookup key must be unique among nonblank values. Unmatched and blank base keys are excluded and their count is reported. Repeated base keys are supported; a lookup amount is counted once for each matching base row. No formulas, hidden sheets, merged cells, fuzzy joins or many-to-many joins.

Columns are namespaced as left.<column> and right.<column>. Existing count/sum/avg/min/max, filters and optional grouping are supported by the API. The UI exposes keys, operations, grouping and source-cell evidence; filter controls for joined data are not yet exposed. Both original key cells, aggregation cells and the source revision hash are returned. The source remains read-only. Synthetic regression tests cover duplicate/blank keys and isolation. Public independent workbook validation is still required.

The existing UCI Dry Bean public audit additionally constructs a two-sheet derived workbook from all 13,611 original rows and seven independently counted classes, checking five grouped aggregate operations and both key-cell coordinates. This is a real-data-derived join stress test, not an independent relational dataset. Results remain pending until CI executes it.
