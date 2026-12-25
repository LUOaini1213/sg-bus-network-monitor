"""All speed-band snapshots as one matrix: snapshots x links, uint8 band (0 = no reading)."""
import subprocess,gzip,io,sys,glob,os,datetime as dt
import numpy as np
from common import DATA,RAW,ROOT
from concurrent.futures import ThreadPoolExecutor
R=str(ROOT); L=str(RAW/'speedbands'); DATA.mkdir(exist_ok=True)   # git: the branch data-collect; pc: snapshots kept on a computer
part=sys.argv[1]
def parse(raw):
    import pandas as pd
    d=pd.read_csv(io.BytesIO(raw),usecols=['LinkID','SpeedBand'],dtype={'LinkID':np.int64}); b=d.SpeedBand.fillna(0).to_numpy().astype(np.uint8); return d.LinkID.to_numpy(),b
if part=='git':
    names=sorted(n for n in subprocess.run(['git','-C',R,'ls-tree','-r','--name-only','origin/data-collect','data/raw/speedbands'],capture_output=True,text=True).stdout.split('\n') if '/sb_' in n)
    p=subprocess.Popen(['git','-C',R,'cat-file','--batch'],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    def read(n):
        p.stdin.write(f'origin/data-collect:{n}\n'.encode()); p.stdin.flush(); h=p.stdout.readline().split(); b=p.stdout.read(int(h[2])); p.stdout.read(1); return gzip.decompress(b)
else:
    names=sorted(glob.glob(L+'/sb_*.csv.gz')); read=lambda n: gzip.decompress(open(n,'rb').read())
ids=None; rows=[]; ts=[]
for n in names:
    try: i,b=parse(read(n))
    except Exception as e: print('bad',os.path.basename(n),type(e).__name__); continue
    if ids is None: ids=np.sort(i)
    if len(i)!=len(ids) or not np.array_equal(i,ids):
        o=np.argsort(i); i=i[o]; b=b[o]
        if not np.array_equal(i,ids): print('links differ',os.path.basename(n),len(i)); continue
    rows.append(b); ts.append(dt.datetime.strptime(os.path.basename(n)[3:16],'%Y%m%d_%H%M'))
np.savez_compressed(DATA/f'{part}.npz',band=np.array(rows),ids=ids,ts=np.array(ts,dtype='datetime64[m]')); print(part,len(rows),ids.size)
