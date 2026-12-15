import urllib.request as u, json,concurrent.futures as c,pathlib
def check(name):
 try:
  p='https://api.github.com/repos/'+name
  def fetch(url):return json.load(u.urlopen(u.Request(url,headers={'User-Agent':'source-review'}),timeout=15))
  meta=fetch(p)
  br=meta['default_branch']
  data=fetch(p+'/git/trees/'+br+'?recursive=1')
  pathlib.Path(name.split('/')[-1]+'.json').write_text(json.dumps(data))
  print(name,br,meta['pushed_at'],data['sha'],len(data['tree']),data['truncated'])
 except Exception as e:print(name,e)
with c.ThreadPoolExecutor(4) as pool:list(pool.map(check,['iola1999/hackios-xnu-kernel','iola1999/hackios-redmi-k90-annibale','GIT-LINCC/nx789j-hakios-ios26','iola1999/hackios-ios26']))
