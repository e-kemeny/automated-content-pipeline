"""Private tools use controlled fixtures; no bundled binaries are executed."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import processing

class PrivateRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="runtime space \u7a7a-")
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        for name in ("ffmpeg.exe","ffprobe.exe"):(self.root/name).write_bytes(b"inert fixture")
        self.tools=processing.PrivateTools(self.root)
    def test_absolute_tool_arguments_preserve_unicode_and_options(self):
        with patch("processing.subprocess.run") as run:
            self.tools.run(["ffprobe","-of","json","video 空.mp4"],check=True)
            run.assert_called_once_with([str(self.root/"ffprobe.exe"),"-of","json","video 空.mp4"],check=True)
    def test_motion_popen_uses_private_binary(self):
        with patch("processing.subprocess.Popen") as popen:
            self.tools.Popen(["ffmpeg","-version"],stdout=processing.subprocess.PIPE)
            self.assertEqual(popen.call_args.args[0][0],str(self.root/"ffmpeg.exe"))
    def test_missing_private_binary_never_uses_global_fallback(self):
        (self.root/"ffmpeg.exe").unlink()
        with patch("processing.subprocess.run") as run:
            with self.assertRaises(ValueError):self.tools.run(["ffmpeg","-version"])
            run.assert_not_called()
    def test_shell_and_arbitrary_executables_rejected(self):
        for args,kw in [("ffmpeg -version",{}),(["cmd.exe"],{}),(["ffmpeg"],{"shell":True}),(["ffmpeg"],{"executable":"other"})]:
            with self.assertRaises(RuntimeError):self.tools.run(args,**kw)
    def test_packaged_dependency_binding_in_isolated_interpreter(self):
        import json, os, re, shutil, subprocess, sys
        repo=Path(__file__).resolve().parents[2]
        names=[Path(k).name for k,v in json.loads((repo/"desktop/src-tauri/tauri.conf.json").read_text())["bundle"]["resources"].items() if v.startswith("pipeline/")]
        pipeline=self.root/"pipeline";pipeline.mkdir()
        for name in names:shutil.copyfile(repo/name,pipeline/name)
        media=self.root/"runtime/media";media.mkdir(parents=True)
        for name in ("ffmpeg.exe","ffprobe.exe"):(media/name).write_bytes(b"inert")
        code="import sys; sys.path.insert(0,sys.argv[1]); import processing; processing.dependencies(); import motion, main, export_shorts; assert all(isinstance(m.subprocess,processing.PrivateTools) for m in (motion,main,export_shorts)); print('bound')"
        env=dict(os.environ,CONTENT_PIPELINE_ROOT=str(pipeline),CONTENT_PIPELINE_PACKAGED_ROOT=str(self.root))
        result=subprocess.run([sys.executable,"-I","-B","-c",code,str(Path(processing.__file__).parent)],env=env,cwd=self.root,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(result.stdout.strip(),"bound")
    def test_constants_and_exceptions_preserved(self):
        self.assertIs(self.tools.CalledProcessError,processing.subprocess.CalledProcessError)
        self.assertEqual(self.tools.PIPE,processing.subprocess.PIPE)
        with self.assertRaises(RuntimeError):self.tools.check_output

if __name__=="__main__":unittest.main()
