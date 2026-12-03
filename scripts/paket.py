#!/usr/bin/env python3
"""Exposé als Word-Datei und lesbares Kurspaket erzeugen."""
from pathlib import Path
import os
import shutil
import subprocess
import zipfile

root=Path(__file__).resolve().parents[1]
out=root/'export';out.mkdir(exist_ok=True)
env=os.environ.copy();env.setdefault('XDG_CACHE_HOME','/tmp/winterwald-quarto-cache')
# Außerhalb des Websiteprojekts rendern; relative Abbildungen bleiben gültig.
stage=out/'quelle';stage.mkdir(exist_ok=True)
shutil.copytree(root/'assets',stage/'assets',dirs_exist_ok=True)
source=(root/'pages/expose.qmd').read_text().replace('../assets/','assets/')
import re
source=re.sub(r'\]\(([a-z]+)\.qmd\)',r'](pages/\1.html)',source)
source=source.replace('---\ntitle: "Exposé"\n---', '---\ntitle: "Exposé"\nbibliography: references.bib\n---',1)
(stage/'expose.qmd').write_text(source);shutil.copyfile(root/'references.bib',stage/'references.bib')
subprocess.run(['quarto','render','expose.qmd','--to','docx'],cwd=stage,env=env,check=True)
shutil.copyfile(stage/'expose.docx',out/'expose.docx')
(root/'downloads').mkdir(exist_ok=True)
shutil.copyfile(out/'expose.docx',root/'downloads/expose.docx')
subprocess.run([os.sys.executable,str(root/'scripts/druck.py')],cwd=root,env=env,check=True)
subprocess.run(['quarto','render'],cwd=root,env=env,check=True)
with zipfile.ZipFile(out/'winterwald-palm-kurs.zip','w',zipfile.ZIP_DEFLATED) as z:
    for p in (root/'docs').rglob('*'):
        if p.is_file():z.write(p,'winterwald-palm/'+str(p.relative_to(root/'docs')))
    z.write(out/'expose.docx','winterwald-palm/expose.docx')
print(out/'expose.docx');print(out/'winterwald-palm-kurs.zip')
