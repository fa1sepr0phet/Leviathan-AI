"""Apply the three owner presets using the installed WebUI ORM while the web service is stopped."""
import asyncio
import json
import os
from pathlib import Path
import sqlite3
import sys
from open_webui.models.models import Models,ModelForm
from open_webui.models.users import Users

async def main():
    data=Path(os.environ['DATA_DIR'])
    with sqlite3.connect((data/'webui.db').as_uri()+'?mode=ro',uri=True) as db:
        owners=db.execute("select id from user where role='admin'").fetchall()
    if len(owners)!=1:
        raise ValueError('Expected one installation owner')
    for row in json.loads(Path(sys.argv[2]).read_text()):
        exists=await Models.get_model_by_id(row['id'])
        if sys.argv[1]=='install':
            if exists:
                raise ValueError('Preset id is already in use')
            if not await Models.insert_new_model(ModelForm(**row),owners[0][0]):
                raise RuntimeError('Model creation failed')
        elif exists:
            if exists.user_id!=owners[0][0] or exists.name!=row['name'] or exists.base_model_id!=row['base_model_id'] or exists.updated_at!=exists.created_at:
                raise RuntimeError('Preset was edited. Review it before rollback.')
            await Models.delete_model_by_id(row['id'])
asyncio.run(main())
