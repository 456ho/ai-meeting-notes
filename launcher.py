"""런처 — PyInstaller exe의 진입점. src/ 폴더의 .py를 직접 실행."""
import sys
import os

def main():
    if getattr(sys, 'frozen', False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.abspath(__file__))

    src = os.path.join(base, 'src')
    internal_src = os.path.join(base, '_internal', 'src')
    if os.path.isdir(src):
        sys.path.insert(0, src)
    elif os.path.isdir(internal_src):
        sys.path.insert(0, internal_src)

    import app
    app.main()

if __name__ == '__main__':
    main()
