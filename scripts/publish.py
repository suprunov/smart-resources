"""Publish explicit catalog assets to this repository's Releases using Git Credential Manager.
No tokens are written to files, arguments or logs. Existing differing assets are never replaced.
"""
import argparse,hashlib,http.client,json,os,pathlib,subprocess,time,urllib.request,urllib.parse,concurrent.futures,socket
ROOT=pathlib.Path(__file__).resolve().parents[1]
REPO='suprunov/smart-resources'
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        while b:=f.read(4*1024*1024):h.update(b)
    return h.hexdigest()
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--catalog',default='catalog/resources.json');ap.add_argument('--files',default='packages');ap.add_argument('--workers',type=int,default=3,choices=range(1,5));ap.add_argument('--retry-incomplete',type=int,action='append',default=[],help='Explicit asset ID of a confirmed interrupted draft upload');a=ap.parse_args()
    manifest=json.loads((ROOT/a.catalog).read_text(encoding='utf-8'))
    if manifest['repository']!=REPO:raise ValueError('Wrong repository')
    for row in manifest['assets']:
        p=ROOT/a.files/row['file']
        if p.stat().st_size!=row['bytes'] or sha(p)!=row['sha256']:raise ValueError('Local asset mismatch: '+row['file'])
    cred=subprocess.run(['git','credential','fill'],input='protocol=https\nhost=github.com\n\n',text=True,capture_output=True,check=True,env={**os.environ,'GCM_INTERACTIVE':'never','GIT_TERMINAL_PROMPT':'0'})
    fields=dict(line.split('=',1) for line in cred.stdout.splitlines() if '=' in line)
    token=fields['password']
    headers={'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json','User-Agent':'SMart-resources-publisher','X-GitHub-Api-Version':'2022-11-28'}
    def api(method,path,value=None):
        data=None if value is None else json.dumps(value).encode()
        req=urllib.request.Request('https://api.github.com/repos/'+REPO+path,data=data,headers={**headers,'Content-Type':'application/json'},method=method)
        with urllib.request.urlopen(req,timeout=60) as response:
            return None if response.status==204 else json.load(response)
    repo=api('GET','')
    if repo['private'] or not repo['permissions']['push']:raise ValueError('Expected public repository with push access')
    releases=api('GET','/releases?per_page=100');tag=manifest['releaseTag']
    release=next((x for x in releases if x['tag_name']==tag),None)
    head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    if release is None:
        release=api('POST','/releases',{'tag_name':tag,'target_commitish':head,'name':manifest.get('title',tag),'body':manifest.get('notes','Pinned SMart resource packages. SHA-256 and licenses are in the master branch. No installers run automatically.'),'draft':True,'prerelease':manifest.get('prerelease',False),'make_latest':'false'})
    uploaded={x['name']:x for x in api('GET',f"/releases/{release['id']}/assets?per_page=100")}
    def upload_one(row):
        existing=uploaded.get(row['file'])
        if existing:
            if existing['state']=='uploaded':
                if existing['size']!=row['bytes'] or existing.get('digest')!='sha256:'+row['sha256']:raise ValueError('Existing Release asset differs; immutable assets not overwritten')
                print('Already verified '+row['file'],flush=True);return
            if (not release['draft'] or existing['state'] not in ['starter','open']
                or existing.get('digest') is not None or existing['size'] not in [0,row['bytes']]
                or existing['id'] not in a.retry_incomplete):
                raise ValueError('Interrupted draft asset requires explicit --retry-incomplete ID: '+str(existing['id'])+' '+row['file'])
            # A completed asset is never removed. Explicit IDs prevent racing another active upload.
            api('DELETE',f"/releases/assets/{existing['id']}")
            print('Retrying interrupted draft upload: '+row['file'],flush=True)
        upload=urllib.parse.urlsplit(release['upload_url'].split('{')[0])
        if upload.scheme!='https' or upload.hostname!='uploads.github.com':raise ValueError('Unexpected upload host')
        conn=http.client.HTTPSConnection(upload.hostname,timeout=300)
        try:
            # Windows' default 64 KiB send buffer throttles a long TLS upload on high-RTT links.
            conn.connect()
            conn.sock.setsockopt(socket.SOL_SOCKET,socket.SO_SNDBUF,4*1024*1024)
            url=upload.path+'?'+urllib.parse.urlencode({'name':row['file']})
            conn.putrequest('POST',url)
            for key,value in {**headers,'Content-Type':'application/octet-stream','Content-Length':str(row['bytes'])}.items():conn.putheader(key,value)
            conn.endheaders();sent=0;last=time.monotonic()
            with (ROOT/a.files/row['file']).open('rb') as f:
                while block:=f.read(1024*1024):
                    conn.send(block);sent+=len(block)
                    if time.monotonic()-last>20:print(f"Uploading {row['file']}: {sent}/{row['bytes']}",flush=True);last=time.monotonic()
            response=conn.getresponse();data=response.read()
            if response.status!=201:raise RuntimeError('Upload HTTP '+str(response.status))
            item=json.loads(data)
            if item['size']!=row['bytes'] or item.get('digest')!='sha256:'+row['sha256']:raise ValueError('Server asset digest mismatch')
            print('Uploaded and server SHA-256 verified: '+row['file'],flush=True)
        finally:conn.close()
    with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as pool:
        futures=[pool.submit(upload_one,row) for row in manifest['assets']]
        failures=[]
        for future in concurrent.futures.as_completed(futures):
            try:future.result()
            except Exception as error:failures.append(str(error))
        if failures:raise RuntimeError('; '.join(failures))
    final=api('PATCH',f"/releases/{release['id']}",{'draft':False,'prerelease':manifest.get('prerelease',False),'make_latest':'false','name':manifest.get('title',tag),'body':manifest.get('notes',release.get('body',''))})
    result={'status':'PASS','url':final['html_url'],'releaseId':final['id'],'assets':len(manifest['assets']),'bytes':sum(x['bytes'] for x in manifest['assets']),'verified':'GitHub server SHA-256 equals every local manifest hash'}
    (ROOT/'.local').mkdir(exist_ok=True);(ROOT/'.local'/f'published-{tag}.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result),flush=True)
if __name__=='__main__':main()
