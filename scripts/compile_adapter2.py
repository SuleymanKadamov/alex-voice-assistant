import py_compile
try:
    py_compile.compile('actions/telegram_webdriver.py', doraise=True)
    print('compiled')
except Exception as e:
    print('compile_error', e)
