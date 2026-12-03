#!/usr/bin/env python3
"""Jede Kursseite als A4-PDF; aufklappbare Erklärungen vollständig ausgeben."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile

root=Path(__file__).resolve().parents[1]
target=root/'downloads/pdf';target.mkdir(parents=True,exist_ok=True)
env=os.environ.copy();env.setdefault('XDG_CACHE_HOME','/tmp/winterwald-quarto-cache')
with tempfile.TemporaryDirectory(prefix='winterwald-druck-') as td:
    stage=Path(td)
    for folder in ('assets','templates','config'):
        shutil.copytree(root/folder,stage/folder,ignore=shutil.ignore_patterns('local.json'))
    shutil.copyfile(root/'references.bib',stage/'references.bib')
    (stage/'_quarto.yml').write_text('''project:\n  type: default\nlang: de\nformat:\n  typst:\n    papersize: a4\n    fontsize: 10pt\n    mainfont: DejaVu Sans\n    toc: false\nexecute:\n  eval: false\n''')
    for source in [root/'index.qmd',*sorted((root/'pages').glob('*.qmd'))]:
        path=stage/source.relative_to(root);path.parent.mkdir(parents=True,exist_ok=True)
        text=source.read_text()
        if re.search(r'@(?:zellweger|vandewiele|heldens|meyer|wanner|exploratorien|slf|wsl|thuenen|rvr|fva|nrw)', text):
            relative = '../references.bib' if source.parent.name == 'pages' else 'references.bib'
            text=text.replace('---\n', '---\nbibliography: '+relative+'\n', 1)
        text=re.sub(r'<details>\s*<summary>(.*?)</summary>',lambda m:'\n\n### '+m[1]+'\n\n',text,flags=re.S)
        text=text.replace('</details>','')
        text=re.sub(r'\]\(([^):]+)\.qmd(#[^)]*)?\)',lambda m:']('+m[1]+'.html'+(m[2] or '')+')',text)
        path.write_text(text)
        subprocess.run(['quarto','render',str(path.relative_to(stage)),'--to','typst'],cwd=stage,env=env,check=True,stdout=subprocess.DEVNULL)
        pdf=path.with_suffix('.pdf');shutil.copyfile(pdf,target/(source.stem+'.pdf'))
        print('PDF:',target/(source.stem+'.pdf'))
