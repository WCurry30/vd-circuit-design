"""Print coverage, task stability and totals without modifying any files."""
import csv
import sys
from analyze_replication import tables

data = tables()["paper_table"]
writer = csv.DictWriter(sys.stdout, fieldnames=list(data[0]))
writer.writeheader()
writer.writerows(data)
