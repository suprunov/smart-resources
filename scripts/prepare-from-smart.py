"""Create local payload and public metadata from an explicitly named SMart checkout."""
import argparse, pathlib, json, shutil, hashlib, zipfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
TAG='resources-2026.12.07'
BASE='https://github.com/suprunov/smart-resources/releases/download/'+TAG+'/'
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        while b:=f.read(4*1024*1024):h.update(b)
    return h.hexdigest()
def write(p,value):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def copy(src,dst):
    dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dst)
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--project',required=True);a=ap.parse_args();project=pathlib.Path(a.project).resolve()
    if not (project/'resources/forms/desktop-catalog.json').is_file():raise SystemExit('Not a SMart project')
    payload=ROOT/'payload';packages=ROOT/'packages';packages.mkdir(exist_ok=True)
    groups=['forms','ai','dependencies','pdf-sources','camera-fixtures','camera-sdk','labels']
    for group in groups:shutil.copytree(project/'resources'/group,payload/'resources'/group,dirs_exist_ok=True)
    for name in ['sm-logo.png','sm-logo.svg','smart-icon.png','smart-icon.svg','SMArtAgentLogo.png']:
        copy(project/'resources'/name,payload/'resources'/name)
    for p in (project/'resources/labels').iterdir():
        if p.is_file():copy(p,ROOT/'templates/labels'/p.name)
    for p in (project/'resources/ai/licenses').iterdir():copy(p,ROOT/'licenses/ai'/p.name)
    copy(project/'resources/dependencies/DigiCamControl-MIT.txt',ROOT/'licenses/DigiCamControl-MIT.txt')
    copy(project/'resources/dependencies/README.txt',ROOT/'licenses/DigiCamControl-NOTICE.txt')
    copy(project/'resources/pdf-sources/README.txt',ROOT/'licenses/PDF-FONT-SOURCE-NOTICE.txt')
    copy(project/'node_modules/pdfjs-dist/standard_fonts/LICENSE_LIBERATION',ROOT/'licenses/LICENSE_LIBERATION.txt')
    copy(project/'resources/camera-fixtures/NOTICE.txt',ROOT/'licenses/CAMERA-FIXTURE-NOTICE.txt')
    for name in ['catalog.json','desktop-catalog.json']:copy(project/'resources/forms'/name,ROOT/'catalog/clothing'/name)
    copy(project/'resources/ai/manifest.json',ROOT/'catalog/ai.json')
    original=json.loads((project/'resources/downloads/components.json').read_text(encoding='utf-8'))
    manifest=json.loads(json.dumps(original));manifest['baseUrl']=BASE
    manifest['allowedHosts']=['github.com','release-assets.githubusercontent.com','objects.githubusercontent.com']
    covered=set();assets=[]
    mounts={'clothing':'resources/forms','local-ai':'resources/ai','digicamcontrol':'resources/dependencies'}
    for component in manifest['components']:
        for part in component['parts']:
            part['url']=BASE+part['file'];src=project/'release/components-20261205'/part['file']
            if src.stat().st_size!=part['bytes'] or sha(src)!=part['sha256']:raise ValueError('Original package changed '+part['file'])
            copy(src,packages/part['file'])
            mount=mounts[component['id']]
            for member in part['files']:covered.add(mount+'/'+member['path'])
            assets.append({'file':part['file'],'bytes':part['bytes'],'sha256':part['sha256'],'url':part['url'],'kind':'development-package','mount':mount,'members':part['files']})
    write(ROOT/'catalog/components.json',manifest)
    extras=[]
    support=packages/'smart-support-2026.12.07.zip'
    with zipfile.ZipFile(support,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in sorted(payload.rglob('*')):
            if not p.is_file():continue
            rel=p.relative_to(payload).as_posix()
            if rel in covered:continue
            row={'path':rel,'bytes':p.stat().st_size,'sha256':sha(p)};extras.append(row)
            zi=zipfile.ZipInfo(rel,(2026,12,7,0,0,0));zi.compress_type=zipfile.ZIP_DEFLATED
            z.writestr(zi,p.read_bytes())
    assets.append({'file':support.name,'bytes':support.stat().st_size,'sha256':sha(support),'url':BASE+support.name,'kind':'development-package','mount':'.','members':extras})
    dcc=payload/'resources/dependencies/digiCamControlsetup_2.1.7.0.exe';copy(dcc,packages/dcc.name)
    assets.append({'file':dcc.name,'bytes':dcc.stat().st_size,'sha256':sha(dcc),'url':BASE+dcc.name,'kind':'installer','license':'MIT; vendor SDK terms remain in unchanged upstream installer','source':'https://sourceforge.net/projects/digicamcontrol/files/digiCamControlsetup_2.1.7.0.exe/download','authenticode':'NotSigned (upstream)'})
    # Portable labels available in Git and as a small convenient Release attachment.
    labelzip=packages/'smart-labels-60x60-60x40.zip'
    with zipfile.ZipFile(labelzip,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted((ROOT/'templates/labels').iterdir()):
            if p.is_file():z.write(p,p.name)
    assets.append({'file':labelzip.name,'bytes':labelzip.stat().st_size,'sha256':sha(labelzip),'url':BASE+labelzip.name,'kind':'templates'})
    write(ROOT/'catalog/resources.json',{'schemaVersion':1,'releaseTag':TAG,'repository':'suprunov/smart-resources','assets':assets})
    (ROOT/'SHA256SUMS.txt').write_text(''.join(f"{x['sha256']}  {x['file']}\n" for x in assets),encoding='utf-8')
    print(json.dumps({'packages':len(assets),'bytes':sum(x['bytes'] for x in assets),'public_git_metadata':'catalog, licenses, templates','payload':str(payload)}))
if __name__=='__main__':main()
