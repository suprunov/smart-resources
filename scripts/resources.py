"""Download pinned public resources and optionally restore a SMart development checkout.
Python 3.12+, standard library only. Never runs installers or changes printer settings.
"""
import argparse, hashlib, json, os, pathlib, re, tempfile, urllib.request, zipfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
HOSTS={'github.com','release-assets.githubusercontent.com','objects.githubusercontent.com'}
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        while block:=f.read(4*1024*1024):h.update(block)
    return h.hexdigest()
def matches(p,row):return p.is_file() and p.stat().st_size==row['bytes'] and sha(p)==row['sha256']
def safe_path(root,relative):
    if not isinstance(relative,str) or '\\' in relative or ':' in relative or relative.startswith('/'):
        raise ValueError('Unsafe relative path')
    parts=relative.split('/')
    if any(not p or p in ['.','..'] or p.endswith(('.', ' ')) for p in parts):raise ValueError('Unsafe path segment')
    target=root.joinpath(*parts)
    for p in [root,*target.parents,target]:
        if p.exists() and (p.is_symlink() or p.is_junction()):raise ValueError('Linked destination denied')
    if not target.resolve().is_relative_to(root.resolve()):raise ValueError('Outside destination')
    return target
def check_url(url):
    from urllib.parse import urlsplit
    u=urlsplit(url)
    if u.scheme!='https' or u.hostname not in HOSTS or u.username or u.password or u.port not in [None,443]:
        raise ValueError('Unexpected download origin')
class Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        check_url(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)
def download(row,cache):
    p=safe_path(cache,row['file'])
    if matches(p,row):return p
    if p.exists():raise ValueError('Existing package has another hash: '+str(p))
    check_url(row['url']);p.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix=p.name+'.',suffix='.partial',dir=p.parent)
    try:
        count=0;h=hashlib.sha256()
        request=urllib.request.Request(row['url'],headers={'User-Agent':'SMart-Resources/1.0'})
        with os.fdopen(fd,'wb') as out,urllib.request.build_opener(Redirects()).open(request,timeout=60) as response:
            while b:=response.read(1024*1024):
                count+=len(b)
                if count>row['bytes']:raise ValueError('Download exceeds pinned size')
                h.update(b);out.write(b)
            out.flush();os.fsync(out.fileno())
        if count!=row['bytes'] or h.hexdigest()!=row['sha256']:raise ValueError('Downloaded hash mismatch')
        os.replace(tmp,p)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    return p
def validate_package(archive,row):
    if not matches(archive,row):raise ValueError('Archive hash mismatch: '+row['file'])
    expected={x['path']:x for x in row['members']}
    if len(expected)!=len(row['members']):raise ValueError('Duplicate manifest member')
    with zipfile.ZipFile(archive) as z:
        infos=z.infolist()
        if len(infos)!=len(expected) or {x.filename for x in infos}!=set(expected):raise ValueError('Unexpected ZIP member')
        for info in infos:
            if info.is_dir() or info.file_size!=expected[info.filename]['bytes'] or (info.external_attr>>16)&0o170000==0o120000:raise ValueError('Invalid ZIP member')
            h=hashlib.sha256()
            with z.open(info) as src:
                while b:=src.read(1024*1024):h.update(b)
            if h.hexdigest()!=expected[info.filename]['sha256']:raise ValueError('ZIP member hash mismatch')
def restore(rows,cache,project):
    # Validate every archive and every target before writing any project file.
    targets=[];seen=set()
    for row in rows:
        validate_package(cache/row['file'],row)
        for member in row['members']:
            rel=member['path'] if row['mount']=='.' else row['mount']+'/'+member['path']
            if not rel.startswith('resources/'):raise ValueError('Only resources/ destinations are permitted')
            p=safe_path(project,rel);key=str(p).casefold()
            if key in seen:raise ValueError('Duplicate destination')
            seen.add(key)
            if p.exists() and not matches(p,member):raise ValueError('Local changes preserved; move aside explicitly before restoring: '+str(p))
            targets.append((row,member,p))
    copied=0
    for row in rows:
        with zipfile.ZipFile(cache/row['file']) as z:
            for _,member,p in [t for t in targets if t[0] is row]:
                if matches(p,member):continue
                p.parent.mkdir(parents=True,exist_ok=True);safe_path(project,p.relative_to(project).as_posix())
                fd,tmp=tempfile.mkstemp(prefix=p.name+'.',suffix='.partial',dir=p.parent)
                try:
                    with os.fdopen(fd,'wb') as out,z.open(member['path']) as src:
                        while b:=src.read(1024*1024):out.write(b)
                        out.flush();os.fsync(out.fileno())
                    if not matches(pathlib.Path(tmp),member):raise ValueError('Extracted hash mismatch')
                    os.replace(tmp,p);copied+=1
                finally:
                    if os.path.exists(tmp):os.unlink(tmp)
    return copied
def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('action',choices=['download','verify','restore']);ap.add_argument('--project',type=pathlib.Path);ap.add_argument('--cache',type=pathlib.Path,default=ROOT/'packages');ap.add_argument('--offline',action='store_true');a=ap.parse_args()
    manifest=json.loads((ROOT/'catalog/resources.json').read_text(encoding='utf-8'))
    if manifest['schemaVersion']!=1:raise ValueError('Unsupported manifest')
    rows=[r for r in manifest['assets'] if r['kind']=='development-package'];a.cache.mkdir(parents=True,exist_ok=True)
    for row in rows:
        if not re.fullmatch('[a-f0-9]{64}',row['sha256']) or not 0<row['bytes']<2*1024**3:raise ValueError('Invalid manifest size/hash')
        safe_path(a.cache,row['file'])
        if a.action!='verify' and not a.offline:download(row,a.cache)
        validate_package(a.cache/row['file'],row);print('Verified '+row['file'],flush=True)
    if a.action=='restore':
        if a.project is None:raise ValueError('--project is required')
        print('Restored files: '+str(restore(rows,a.cache,a.project.resolve())))
    print('PASS')
if __name__=='__main__':main()
