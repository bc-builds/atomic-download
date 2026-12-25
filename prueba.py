import json,re,time,urllib.request
from concurrent.futures import ThreadPoolExecutor
UA={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36','Accept-Language':'es'}
def baja(u):
    with urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=20) as r:return r.status,r.read().decode('utf-8','replace')
def entidad(ruta):
    e,h=baja('https://open.spotify.com/embed/'+ruta)
    m=re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>',h,re.S)
    if not m:return print(' sin datos',e,len(h),h[:200])
    d=json.loads(m[1]);p=d['props']['pageProps']
    if 'state' not in p:return print(' sin state',json.dumps(p)[:300])
    return p['state']['data']['entity']
C={}
for n,r in {'cancion':'track/4cOdK2wGLETKBW3PvgPWqT','disco':'album/4yP0hdKOZPNshxUOjY0cZj','disco2':'album/4MQnUDGXmHOvnsWCpzeqWT','lista oficial':'playlist/37i9dQZF1DXcBWIGoYBM5M','lista oficial larga':'playlist/37i9dQZF1DX4o1oenSJRJd','lista usuario 1':'playlist/78Lg6HmUqlTnmipvNxc536','lista usuario 2':'playlist/5LkNhFidYyyjRWwnkcMbQs','no existe':'playlist/0000000000000000000000'}.items():
    print('==',n,r)
    try:
        t=time.time();e=entidad(r)
        if not e:continue
        l=e.get('trackList');print(' ',e.get('type'),'|',e.get('name') or e.get('title'),'|',e.get('subtitle'),'| canciones',l and len(l),'| claves',list(e),f'{time.time()-t:.1f}s')
        if l:print('  1a:',json.dumps(l[0],ensure_ascii=False)[:500])
        else:print('  ',json.dumps(e,ensure_ascii=False)[:900])
        C[n]=l or [e]
    except Exception as x:print('  FALLA',repr(x)[:300])
for u in ('https://open.spotify.com/oembed?url=https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT','https://open.spotify.com/playlist/37i9dQZF1DX4o1oenSJRJd'):
    try:
        e,h=baja(u);print('==',u,e,len(h),re.findall(r'<meta (?:property|name)="(?:og:title|og:description|music:song_count)"[^>]*>',h) or h[:300])
    except Exception as x:print('==',u,'FALLA',repr(x)[:200])
import yt_dlp
def busca(c):
    ar=c.get('subtitle') or ', '.join(a['name'] for a in c.get('artists') or []);q=f"{ar} {c.get('title') or c.get('name')}".replace('\xa0',' ');d=c['duration']/1000
    try:
        with yt_dlp.YoutubeDL({'quiet':True,'extract_flat':True,'no_warnings':True}) as y:es=y.extract_info('ytsearch8:'+q,download=False)['entries']
    except Exception as x:return f'{q} FALLA {x!r}'[:200]
    return f'{q} [{d:.0f}s]\n'+'\n'.join(f"     {(e.get('duration') or 0)-d:+6.0f}s {e.get('channel')} | {e['title']}" for e in es[:5])
v=[c for n,k in (('cancion',1),('disco',4),('lista oficial',6),('lista usuario 1',5),('lista usuario 2',5),('lista oficial larga',5)) for c in C.get(n,[])[:k] if c.get('duration')]
t=time.time()
with ThreadPoolExecutor(4) as x:
    for r in x.map(busca,v):print('YT',r)
print('buscar',len(v),f'{time.time()-t:.1f}s')
