"""Which road segments belong to which stretch between two bus stops, as in src/priority.py."""
import duckdb
from common import DATA, DB, RAW  # also puts src/ on the path

import priority

priority.RAW = RAW
match, stretches = priority.match(duckdb.connect(str(DB), read_only=True))
match.to_parquet(DATA / "match.parquet")
stretches.to_parquet(DATA / "links.parquet")
print(len(match), "segments on", len(stretches), "stretches")
