from agents.coding_agent import CodingAgent
from pathlib import Path
from agents.file_tools import update_file
from agents.terminal_executor import run_py_compile
import time, json

agent = CodingAgent()
base = Path('agent_projects') / f'repair_debug_{int(time.time()*1000)}'
base.mkdir(parents=True, exist_ok=True)
target = base / 'main.py'
broken = 'print("Hello World"\n'
target.write_text(broken, encoding='utf-8')
plan = [
    {"action": "update_file", "args": {"path": str(target), "content": target.read_text(encoding='utf-8')}, "fn": update_file},
    {"action": "verify_syntax", "args": {"file_path": str(target)}, "fn": run_py_compile},
]
records = agent.plan_executor.execute_plan(plan, repair_callback=agent.request_repair, max_retries=3)
print(json.dumps(records, indent=2, ensure_ascii=False))
print('final file:')
print(target.read_text())
