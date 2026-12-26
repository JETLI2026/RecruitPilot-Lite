import tempfile
from pathlib import Path
import sys, unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from gateway import read_once
from test_lite import RECOMMEND

class GatewayTests(unittest.TestCase):
    def test_protected_adapter_no_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); scripts=root/"scripts"; scripts.mkdir()
            work=root/"isolate"; work.mkdir()
            (work/".recruitpilot-lite-sandbox").touch()
            (root/"fixture.txt").write_text(RECOMMEND,encoding="utf-8")
            (scripts/"preflight-card.sh").write_text("exit 0\n")
            (scripts/"throttle.sh").write_text("printf '%s\\n' \"$*\" >> trace.txt; exit 0\n")
            (scripts/"boss-exec.sh").write_text("""[ "$#" -eq 3 ] && [ "$3" = recommend ] || exit 91
cat fixture.txt > "$2"
""")
            r=read_once(root,"bash",work/"read.log","recommend","示例岗位 _ 测试市")
            self.assertEqual(len(r["cards"]),2)
            trace=(root/"trace.txt").read_text()
            self.assertIn("lock acquire lite-reader-",trace)
            self.assertIn("lock release lite-reader-",trace)
            with self.assertRaises(ValueError):read_once(root,"bash",work/"write.log","greet","")
if __name__ == "__main__": unittest.main()
