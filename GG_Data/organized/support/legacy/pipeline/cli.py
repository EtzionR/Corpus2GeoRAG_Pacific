"""Small staging entrypoints. --describe reads configuration without importing stages."""
import json
import os
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parent.parent

def main(kind):
    args = sys.argv[1:]
    versions = json.loads((ROOT / 'config/current_versions.json').read_text(encoding='utf8'))
    module = versions[kind + '_driver']['module']
    if not args or args == ['--help'] or args == ['--describe']:
        print(json.dumps({'state':versions['state'], 'module':module,
            'usage': 'Pass the original driver arguments after --. Read docs/VALIDATION_TODO.md first.',
            'outputs':str(ROOT / 'runs'), 'data_roots':'config/resources.local.json'}, indent=2))
        return
    if args[0] != '--':
        raise SystemExit('Use --describe or pass driver arguments after --')
    args = args[1:]
    # This side copy must never write back to the advancing source run.
    for flag in ('--work', '--compute-root', '--snapshot-root', '--output'):
        if flag in args:
            output = Path(args[args.index(flag) + 1]).resolve()
            if not output.is_relative_to((ROOT / 'runs').resolve()):
                raise SystemExit(flag + ' must remain under this copy/runs')
    if kind == 'downstream' and '--recipe' not in args:
        args += ['--recipe', str(ROOT / 'config/downstream_recipe.json')]
    os.environ['PYTHONPATH'] = str(ROOT) + os.pathsep + os.environ.get('PYTHONPATH', '')
    sys.dont_write_bytecode = True
    sys.argv = [module, *args]
    runpy.run_module(module, run_name='__main__')
