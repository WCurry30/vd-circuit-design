"""Screen explicit pin counts and the C alias across the archived study; do not remap hits."""
import re
from collections import Counter
from archive import FINAL, read, write


def dimension(q):
    if q=='C':return 'C',2
    if not re.search(r'conn|header|terminal|jst|pin',q,re.I):return None,None
    grid=re.search(r'(?<!\d)(\d{1,2})\s*[xX×]\s*(\d{1,2})(?!\d)',q)
    count=re.search(r'(?<!\d)(\d{1,2})[ -]*pins?\b',q,re.I)
    n=int(grid[1])*int(grid[2]) if grid else int(count[1]) if count else 0
    if n<2:return None,None
    return ('connector' if re.search(r'conn|header|terminal|jst',q,re.I) else 'other'),n
