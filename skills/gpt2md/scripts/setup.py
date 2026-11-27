#!/usr/bin/env python3
"""Create/reuse a cached environment; no page or account access."""
import os
from pathlib import Path
import subprocess
import venv


def main():
    root = Path(os.environ.get('XDG_CACHE_HOME', Path.home()/'.cache'))/'gpt2md'
    environment = root/'venv'
    python = environment/('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    if not python.exists():
        venv.EnvBuilder(with_pip=True).create(environment)
    requirements = Path(__file__).with_name('requirements.txt')
    marker = root/'requirements-installed.txt'
    wanted = requirements.read_text()
    if not marker.exists() or marker.read_text() != wanted:
        subprocess.run([str(python),'-m','pip','install','-r',str(requirements)],check=True)
        marker.write_text(wanted)
    subprocess.run([str(python),'-c','import bs4, playwright, PIL, markdownify, markdown_it'],check=True)
    print(python)


if __name__ == '__main__':
    main()
