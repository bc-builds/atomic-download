import json,re,struct,urllib.request
def baja(u):
    with urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/140.0 Safari/537.36'}),timeout=20) as r:return r.read(),r.headers.get('content-type')
def busca(o,r=''):
    if isinstance(o,dict):
        for k,v in o.items():yield from busca(v,f'{r}.{k}')
    elif isinstance(o,list):
        for i,v in enumerate(o[:3]):yield from busca(v,f'{r}[{i}]')
    elif isinstance(o,str) and ('image' in o or 'scdn' in o or 'spotifycdn' in o) and 'mp3' not in o:yield r,o
print('INICIO')
for u in ('track/4cOdK2wGLETKBW3PvgPWqT','track/6b5P51m8xx2XA6U7sdNZ5E','album/4yP0hdKOZPNshxUOjY0cZj','album/4MQnUDGXmHOvnsWCpzeqWT'):
    h=baja('https://open.spotify.com/embed/'+u)[0].decode();e=json.loads(re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>',h,re.S)[1])['props']['pageProps']['state']['data']['entity']
    print('==',u,json.dumps(e['visualIdentity'].get('image')));[print('  ',*x) for x in busca(e)]
    for i in e['visualIdentity'].get('image') or []:
        b,c=baja(i['url']);print('   baja',len(b),c,b[:3])
    o=json.loads(baja('https://open.spotify.com/oembed?url=https://open.spotify.com/'+u)[0]);print('   oembed',o.get('thumbnail_url'),o.get('thumbnail_width'))
print('FIN')
