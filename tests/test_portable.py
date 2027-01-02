import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / 'video-transcript/scripts/read_video.py'
LINK='https://www.bilibili.com/video/BV1aBC23De45?p=2'
class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name); self.lib = self.root/'资料 & 库'
        self.sub = self.root/'旅行 & 记录.srt'
        self.sub.write_text('1\n00:00:01,000 --> 00:00:03,000\n原句仅留在文件里。\n', encoding='utf-8')
    def call(self,*args,ok=True):
        p=subprocess.run([sys.executable,str(CLI),'--output',str(self.lib),*map(str,args)],cwd=self.root,capture_output=True,encoding='utf-8',env={**os.environ,'PYTHONUTF8':'1'})
        self.assertEqual(p.returncode==0,ok,p.stderr); return p

class Portable(Fixture):
    def test_import_and_cache(self):
        p=self.call('--file',self.sub,'--link',LINK+'&t=99','--agent'); path=Path(p.stdout.strip())
        self.assertTrue(path.is_absolute()); self.assertEqual(p.stderr,''); self.assertIn('原句',path.read_text(encoding='utf-8'))
        self.assertIn('p=2&t=1',path.with_suffix('.md').read_text(encoding='utf-8'))
        self.assertTrue(path.with_suffix('.srt').is_file()); self.sub.unlink()
        self.assertEqual(self.call('--agent','--link',LINK,'--offline','--model','missing').stdout.strip(),str(path))
        self.assertTrue(json.loads(self.call('--link',LINK,'--offline').stdout)['cached'])
        self.call('--link',LINK.replace('p=2','p=3'),'--offline',ok=False)
        self.call('--file',self.sub,'--link',LINK,ok=False)
    def test_formats_and_invalid(self):
        for name,content,phrase in [('v.vtt','WEBVTT\n\n00:01.000 --> 00:02.500\n<c>小船靠岸。</c>','小船靠岸'),('j.json','{"transcription":[{"offsets":{"from":500,"to":2450},"text":"太阳落山。"}]}','太阳落山'),('n.txt','回家了。','回家了')]:
            f=self.root/name; f.write_text(content,encoding='utf-8'); data=json.loads(self.call('--file',f).stdout); self.assertIn(phrase,Path(data['txt']).read_text(encoding='utf-8')); self.assertEqual('srt' in data,name!='n.txt')
        for name,content in [('bad.srt','00:00:03,000 --> 00:00:02,000\n倒序。'),('bad.vtt','[00:01] 缺少结束时间'),('bad.json','no json')]:
            f=self.root/name; f.write_text(content,encoding='utf-8'); self.call('--file',f,ok=False)
    def test_offline_and_host_validation(self):
        p=self.call('--link',LINK,'--offline',ok=False); self.assertIn('未联网',p.stderr); self.assertFalse(self.lib.exists())
        self.call('--link','https://www.bilibili.com.evil.example/video/BV1aBC23De45','--offline',ok=False)
    def test_only_supported_cli(self):
        result=self.call('--help').stdout
        self.assertNotIn('--dot',result)
        self.assertNotIn('--authorized-online',result)
        self.assertIn('--agent',result)
    def test_quality_warning(self):
        f=self.root/'重复.txt'; f.write_text('Repeated sentence.\n'*4,encoding='utf-8')
        for i in range(2):
            p=self.call('--file',f,'--agent'); self.assertIn('连续重复',p.stderr); self.assertEqual(Path(p.stdout.strip()).read_text(encoding='utf-8').count('Repeated sentence.'),4)
    def test_install(self):
        target=self.root/'skills'; p=subprocess.run([sys.executable,str(ROOT/'install.py'),'--offline','--skills-dir',str(target)],capture_output=True,encoding='utf-8',env={**os.environ,'PYTHONUTF8':'1'})
        self.assertEqual(p.returncode,0,p.stderr); installed=target/'video-transcript'; self.assertTrue((installed/'SKILL.md').is_file()); self.assertTrue((installed/'scripts/read_video.py').is_file())
        self.assertEqual({f.name for f in (installed/'scripts').iterdir() if f.is_file()},{'read_video.py','pipeline.py','subtitles.py','project.py'})
        p=subprocess.run([sys.executable,str(installed/'scripts/read_video.py'),'--file',str(self.sub),'--output',str(self.lib)],capture_output=True,encoding='utf-8'); self.assertEqual(p.returncode,0,p.stderr)

class Library(Fixture):
    def test_reject_unversioned_record(self):
        folder=self.lib/'无效索引'; folder.mkdir(parents=True)
        (folder/'transcript.txt').write_text('[00:00] fixture',encoding='utf-8')
        (folder/'.record.json').write_text(json.dumps({'key':LINK,'saved':42,'txt':'/unavailable/transcript.txt','source':LINK}),encoding='utf-8')
        p=self.call('--agent','--link',LINK+'&t=9','--offline',ok=False)
        self.assertIn('未联网',p.stderr)
        self.assertTrue((folder/'transcript.txt').is_file())
        fresh=json.loads(self.call('--file',self.sub,'--link',LINK).stdout)
        self.assertEqual(fresh['schemaVersion'],1)
        self.assertNotEqual(Path(fresh['txt']),folder/'transcript.txt')
        self.assertEqual(self.call('--agent','--link',LINK,'--offline').stdout.strip(),fresh['txt'])
    def test_windows_safe_title(self):
        # CON is illegal on Windows; platform-neutral name generator is exercised directly.
        sys.path.insert(0,str(CLI.parent))
        from read_video import safe_name
        self.assertNotEqual(safe_name('CON'),'CON')
        self.assertNotRegex(safe_name('a:b?c*<d>'),r'[<>:"/\\|?*]')
    def test_concurrent_cache(self):
        cmd=[sys.executable,str(CLI),'--file',str(self.sub),'--output',str(self.lib),'--agent']
        children=[subprocess.Popen(cmd,cwd=self.root,stdout=subprocess.PIPE,stderr=subprocess.PIPE,encoding='utf-8',env={**os.environ,'PYTHONUTF8':'1'}) for _ in range(4)]
        results=[p.communicate(timeout=20) for p in children]
        for p,(_,err) in zip(children,results): self.assertEqual(p.returncode,0,err)
        self.assertEqual(len({out.strip() for out,_ in results}),1)
        self.assertEqual(len(list(self.lib.glob('*/.record.json'))),1)
    def test_douyin_short_alias(self):
        sys.path.insert(0,str(CLI.parent))
        from subtitles import source
        from read_video import existing
        short='https://v.douyin.com/-x2wxuv2uPY/'
        canonical='https://www.douyin.com/video/7722064203745479972'
        self.assertEqual(source('https://www.iesdouyin.com/share/video/7722064203745479972'),canonical)
        folder=self.lib/'抖音'; folder.mkdir(parents=True)
        (folder/'transcript.txt').write_text('原文',encoding='utf-8')
        (folder/'.record.json').write_text(json.dumps({'schemaVersion':1,'key':canonical,'aliases':[short],'saved':1}),encoding='utf-8')
        self.assertIsNotNone(existing(short,self.lib))
