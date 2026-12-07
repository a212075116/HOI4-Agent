"""The reader must not switch to another session's global stdin while blocked."""
import importlib.util
import inspect
import io
from pathlib import Path
import queue
import sys
import threading

root = Path(__file__).resolve().parents[1]
source = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else root / 'tools/player_session.py'
sys.path.insert(0, str(root / 'tools'))
sys.path.insert(0, str(source.parent))
spec = importlib.util.spec_from_file_location('stdin_isolation_fixture', source)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class Stream(io.StringIO):
    def __init__(self, value):
        super().__init__(value);self.second_read = threading.Event();self.reads = 0
    def readline(self, size=-1):
        value = super().readline(size);self.reads += 1
        if self.reads == 2:self.second_read.set()
        return value

for _ in range(20):
    original = sys.stdin;first_stream = Stream('A1\nA2\n');other_stream = io.StringIO('B1\n')
    inbox = queue.Queue(maxsize=1);stop = threading.Event();sys.stdin = first_stream
    args = (inbox,) if len(inspect.signature(module.stdin_reader).parameters) == 1 else (inbox, first_stream, stop)
    worker = threading.Thread(target=module.stdin_reader, args=args, daemon=True);worker.start()
    try:
        if not first_stream.second_read.wait(5):raise SystemExit('STDIN_READER_FIXTURE_TIMEOUT')
        sys.stdin = other_stream
        values = [inbox.get(timeout=5) for _ in range(3)]
        if values != ['A1\n', 'A2\n', '']:
            print('STDIN_READER_STREAM_MIXED fixture_only=1')
            raise SystemExit(1)
    finally:
        stop.set();sys.stdin = original
        while not inbox.empty():inbox.get_nowait()
        worker.join(timeout=1)
print('STDIN_READER_ISOLATION_OK cases=20 fixture_only=1')
