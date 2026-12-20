"""런처 — PyInstaller exe의 진입점. src/ 폴더의 .py를 직접 실행."""
import sys
import os
import importlib.util

def main():
    if getattr(sys, 'frozen', False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.abspath(__file__))

    src = os.path.join(base, 'src')
    internal_src = os.path.join(base, '_internal', 'src')
    if os.path.isdir(src):
        src_dir = src
    elif os.path.isdir(internal_src):
        src_dir = internal_src
    else:
        src_dir = base

    sys.path.insert(0, src_dir)

    app_path = os.path.join(src_dir, 'app.py')
    spec = importlib.util.spec_from_file_location("app", app_path)
    app = importlib.util.module_from_spec(spec)
    sys.modules['app'] = app
    spec.loader.exec_module(app)
    app.main()

if __name__ == '__main__':
    main()
