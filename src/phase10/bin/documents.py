from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from zipfile import ZipFile
from localhttp import Handler,serve

class Extractor(Handler):
    def do_PUT(self):
        try:
            if self.path!='/tika/text':
                raise ValueError()
            body=self.read_body(8*1024*1024)
            with tempfile.TemporaryDirectory() as directory:
                source=Path(directory)/'input'
                source.write_bytes(body)
                if body.startswith(b'%PDF-'):
                    out=Path(directory)/'text'
                    subprocess.run(['/usr/bin/pdftotext','-enc','UTF-8',str(source),str(out)],check=True,
                                   timeout=25,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    with out.open('rb') as f:
                        content=f.read(1_000_001).decode('utf-8',errors='replace')
                elif body.startswith(b'PK'):
                    with ZipFile(source) as archive:
                        names=archive.namelist()
                        name=next((n for n in ('word/document.xml','content.xml') if n in names),None)
                        if not name or archive.getinfo(name).file_size>4_000_000:
                            raise ValueError()
                        root=ET.fromstring(archive.read(name))
                        content='\n'.join(''.join(p.itertext()) for p in root.iter() if p.tag.endswith('}p'))
                else:
                    content=body.decode('utf-8-sig')
                    if '\0' in content:
                        raise ValueError()
                if not content.strip() or len(content)>1_000_000:
                    raise ValueError()
                self.respond({'X-TIKA:content':content})
        except Exception:
            self.respond({'error':'Unsupported, oversized or empty text document'},422)
serve('/docs/extract.sock',Extractor)
