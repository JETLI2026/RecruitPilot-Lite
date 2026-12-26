import tempfile,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from resume_source import load,configure,local_files
class ResumeSourceTests(unittest.TestCase):
    def test_both_modes_persist_and_list_only_local_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);work=root/"work";work.mkdir();(work/".recruitpilot-lite-sandbox").touch()
            inbox=root/"inbox";inbox.mkdir();(inbox/"sample.pdf").write_bytes(b"synthetic");(inbox/"empty.docx").touch();(inbox/"unsafe.exe").write_bytes(b"test");(inbox/"sub").mkdir();(inbox/"sub"/"hidden.pdf").write_bytes(b"test")
            self.assertEqual(load(work)["mode"],"unset")
            for mode in ("workbuddy-mail","local-files"):
                configure(work,mode,inbox);self.assertEqual(load(work)["mode"],mode);self.assertEqual(local_files(work)["files"],[str(inbox/"sample.pdf")])
            configure(work,"later");self.assertEqual(local_files(work)["files"],[])
            self.assertEqual((inbox/"sample.pdf").read_bytes(),b"synthetic")
    def test_invalid_dir_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            work=Path(tmp);(work/".recruitpilot-lite-sandbox").touch();configure(work,"later")
            with self.assertRaises(ValueError):configure(work,"local-files",work/"missing")
            self.assertEqual(load(work)["mode"],"later")
if __name__=="__main__":unittest.main()
