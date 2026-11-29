import json
import sys
from pathlib import Path

# Ensure workspace root is importable
ROOT = str(Path(__file__).resolve().parents[1])
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from agents.coding_agent import CodingAgent

agent = CodingAgent()
request = "Alex, bana basit bir Python hesap makinesi projesi oluştur. Toplama, çıkarma, çarpma ve bölme yapsın. Dosyaları kendin oluştur, kodu yaz, test et, hata varsa düzelt ve VS Code'da aç."
project_dir = str(Path('agent_projects') / 'coding_agent_e2e' / 'calculator_demo')
# Clear recent operation state to allow idempotent file operations during testing
ops_file = Path(__file__).resolve().parents[1] / 'memory' / 'operation_state.json'
try:
    if ops_file.exists():
        ops_file.write_text('{"operations": []}', encoding='utf-8')
except Exception:
    pass

res = agent.handle_request(request, project_dir=project_dir)
print(json.dumps(res, indent=2, ensure_ascii=False))
if res.get('ok'):
    exit(0)
else:
    exit(2)
