"""Adapt verified local export receipts to Open WebUI 0.14's inline external-tool result."""
from functools import wraps
from html import escape
import inspect
import re

from open_webui.main import app
from open_webui.models.files import Files
from open_webui.utils import middleware

original = middleware.process_tool_result
if tuple(inspect.signature(original).parameters) != ('request','tool_function_name','tool_result','tool_type','metadata','user','truncate'):
    raise RuntimeError('Review the WebUI receipt adapter for this WebUI version.')

async def card_for(record, user, chat_id):
    if not isinstance(record,dict) or not isinstance(record.get('view_url'),str):
        return None
    match=re.fullmatch(r'/api/v1/files/([0-9a-f-]{36})/content',record['view_url'])
    if not match or record.get('download_url')!=record['view_url']+'?attachment=true':return None
    file=await Files.get_file_by_id(match[1])
    if not file or file.user_id!=user.id or file.meta.get('chat_id')!=chat_id or file.hash!=record.get('sha256') or not re.fullmatch(r'[a-f0-9]{64}',file.hash or ''):
        return None
    if file.filename!=record.get('filename') or file.meta.get('size')!=record.get('bytes'):return None
    # All markup is local. The file itself never enters the embed.
    path=record['view_url'];safe=escape(file.filename)
    return (f'<section><strong>{safe}</strong> · {int(record["bytes"]):,} bytes<br>'
            f'<a target="_blank" rel="noopener noreferrer" href="{path}">View {safe}</a> · '
            f'<a target="_blank" rel="noopener noreferrer" href="{path}?attachment=true">Download {safe}</a>'
            f'<br><small>SHA-256 <code>{file.hash}</code></small></section>')

@wraps(original)
async def process_receipt(request,tool_function_name,tool_result,tool_type,metadata=None,user=None,truncate=True):
    names=('export_file','export_archive','export_project','list_deliveries')
    if tool_function_name in names and tool_type=='external' and user and isinstance(tool_result,tuple) and isinstance(tool_result[0],dict):
        receipt=tool_result[0]
        records=receipt.get('deliveries',[]) if tool_function_name=='list_deliveries' else [receipt] if receipt.get('delivered') is True else []
        cards=[]
        for r in records[:50]:
            card=await card_for(r,user,(metadata or {}).get('chat_id'))
            if card:
                cards.append(card)
        if cards:
            html=('<!doctype html><meta charset="utf-8"><meta name="referrer" content="no-referrer">'
                  '<style>body{font:15px system-ui;color-scheme:light dark;overflow-wrap:anywhere}section{padding:.65em}a{color:LinkText}</style>'+''.join(cards))
            context=dict(receipt)
            context['display']='WebUI displays authenticated View and Download controls in the tool receipt. Direct the operator to these controls. Never supply an external hostname.'
            # Give the model complete loopback URLs as well. The native card always
            # resolves URLs against the user's current WebUI origin (including localhost).
            def local_links(item):
                return dict(item,view_url='http://127.0.0.1:3000'+item['view_url'],download_url='http://127.0.0.1:3000'+item['download_url'])
            if receipt.get('delivered') is True:context=local_links(context)
            else:context['deliveries']=[local_links(r) for r in records if isinstance(r,dict) and str(r.get('view_url','')).startswith('/api/v1/files/')]
            tool_result=([html,context],{'Content-Disposition':'inline','Content-Type':'text/html'})
    return await original(request,tool_function_name,tool_result,tool_type,metadata,user,truncate)

middleware.process_tool_result=process_receipt

# Register ahead of the SPA catch-all mount.
from leviathan_workspace_view import router as workspace_router
mount=next((i for i,r in enumerate(app.router.routes) if getattr(r,'path',None)==''),len(app.router.routes))
original_routes=len(app.router.routes)
app.include_router(workspace_router)
added=app.router.routes[original_routes:]
del app.router.routes[original_routes:]
app.router.routes[mount:mount]=added
