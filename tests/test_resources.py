import importlib.util, pathlib, tempfile, unittest, zipfile, hashlib
spec=importlib.util.spec_from_file_location('smart_resources',pathlib.Path(__file__).resolve().parents[1]/'scripts/resources.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class RestoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.temp.name);self.cache=self.root/'cache';self.cache.mkdir();self.project=self.root/'project'
    def tearDown(self):self.temp.cleanup()
    def package(self,member='example.txt'):
        p=self.cache/'asset.zip';data=b'fixture only'
        with zipfile.ZipFile(p,'w') as z:z.writestr(member,data)
        return {'file':p.name,'bytes':p.stat().st_size,'sha256':m.sha(p),'mount':'resources/test','members':[{'path':member,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}]}
    def test_verified_restore_is_idempotent(self):
        row=self.package();self.assertEqual(m.restore([row],self.cache,self.project),1);self.assertEqual(m.restore([row],self.cache,self.project),0)
    def test_corrupt_archive_writes_nothing(self):
        row=self.package();(self.cache/row['file']).write_bytes(b'corrupt')
        with self.assertRaises(ValueError):m.restore([row],self.cache,self.project)
        self.assertFalse(self.project.exists())
    def test_traversal_writes_nothing(self):
        row=self.package('../../outside.txt')
        with self.assertRaises(ValueError):m.restore([row],self.cache,self.project)
        self.assertFalse(self.project.exists())
    def test_existing_changes_are_preserved(self):
        row=self.package();p=self.project/'resources/test/example.txt';p.parent.mkdir(parents=True);p.write_text('local changes')
        with self.assertRaises(ValueError):m.restore([row],self.cache,self.project)
        self.assertEqual(p.read_text(),'local changes')
    def test_case_aliases_rejected_before_writing(self):
        row=self.package();second={**row,'mount':'resources/TEST'}
        with self.assertRaises(ValueError):m.restore([row,second],self.cache,self.project)
        self.assertFalse(self.project.exists())
    def test_download_origin_rejected(self):
        for url in ['http://github.com/a','https://evil.example/a','https://user:pass@github.com/a','https://github.com:444/a']:
            with self.assertRaises(ValueError):m.check_url(url)
if __name__=='__main__':unittest.main()
