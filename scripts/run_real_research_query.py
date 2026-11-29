import asyncio
import sys
from pathlib import Path
ROOT = str(Path(__file__).resolve().parents[1])
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from main import JarvisLive

class DummyUI:
    def __init__(self):
        self.muted = False
    def set_state(self, s): pass
    def play_success_sfx(self): pass
    def write_log(self, s): pass
    def write_debug(self, s, level='INFO'): pass

class FC:
    def __init__(self, name, args, fc_id='research-test'):
        self.name = name
        self.args = args
        self.id = fc_id

async def run_query(q):
    live = JarvisLive(DummyUI())
    fc = FC('web_research', {'query': q, 'max_sources': 3}, fc_id='web-research-1')
    resp = await live._execute_tool(fc)
    print('Tool response:', resp.response)
    print('Tool outcome:', resp.response.get('tool_outcome'))

if __name__ == '__main__':
    q = ' '.join(sys.argv[1:]) if len(sys.argv) > 1 else 'OpenAI hakkında'
    asyncio.run(run_query(q))
