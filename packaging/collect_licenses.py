"""Include notices shipped by runtime packages in the distribution."""
import importlib.metadata
import shutil
import sys
from pathlib import Path

out = Path(sys.argv[1])
shutil.copytree(Path(__file__).parent / 'licenses', out / 'licenses', dirs_exist_ok=True)
shutil.copy2(Path(__file__).parent / 'THIRD_PARTY.md', out)
versions = []
for name in ['PySide6', 'PySide6_Essentials', 'shiboken6', 'zstandard', 'pyinstaller']:
    distribution = importlib.metadata.distribution(name)
    versions.append(f'{name}=={distribution.version}')
    for file in distribution.files or []:
        if any(word in str(file).upper() for word in ['LICENSE', 'COPYING']) and '.dist-info/' in str(file):
            target = out / 'licenses' / name / Path(str(file)).name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(distribution.locate_file(file), target)
(out / 'BUILD-DEPENDENCIES.txt').write_text('\n'.join(versions) + '\n', encoding='utf-8')
