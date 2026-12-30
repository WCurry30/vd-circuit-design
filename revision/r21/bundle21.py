"""Validate package paths, member contents and the separately copied offline ledger."""
from pathlib import Path
import sys,tarfile,sqlite3,json
root=Path(sys.argv[1]).resolve();stage=sys.argv[2];base=root/stage
con=sqlite3.connect((base/'replay.sqlite').as_uri()+'?mode=ro',uri=True)
pending={r[0] for r in con.execute("select response_id from raw where batch='revised21'")};con.close()
files=set();data={p.name for p in base.iterdir() if p.suffix in ('.csv','.sqlite','.json')}
with tarfile.open(root/('r21_'+stage+'.tar.gz'),'r|gz') as z:
    for m in z:
        p=Path(m.name);assert m.isfile() and not p.is_absolute() and '..' not in p.parts and m.name not in files and '.env' not in p.name
        files.add(m.name)
        if p.parts[:2]==('revised21',stage):
            with (base/p.name).open('rb') as f:
                content=z.extractfile(m)
                while b:=f.read(1024*1024):assert b==content.read(len(b)),p
                assert not content.read(1)
            data.remove(p.name)
        elif p.name=='upstream.json':pending.discard(json.load(z.extractfile(m))['id'])
        elif p.name in ('resumed.json','matrix.csv','selection_matrix.csv','aigc55.json') and len(p.parts)==2:
            assert z.extractfile(m).read()==(root/p.name).read_bytes()
assert not pending and not data,(len(pending),data)
print('Checked',len(files),'bundle entries')
