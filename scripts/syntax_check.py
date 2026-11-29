import py_compile
import sys

files=[
 'agents/coding_agent.py',
 'agents/file_tools.py',
 'agents/plan_executor.py',
 'agents/error_parser.py',
 'actions/telegram.py',
 'main.py',
 'tool_defs.py',
]
errors=[]
for f in files:
    try:
        py_compile.compile(f, doraise=True)
        print('COMPILED:', f)
    except Exception as e:
        errors.append((f,str(e)))

if errors:
    print('\n--- ERRORS ---')
    for f,e in errors:
        print(f, e)
    sys.exit(1)
else:
    print('\nAll compiled successfully')
