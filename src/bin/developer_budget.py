"""Count the actual templated prompt while the authenticated router owns its inference slot."""
import json

MAX_OUTPUT = 16384

async def admit(client,body,context):
    count_url='http://localhost/v1/chat/completions/input_tokens'
    async with client.post(count_url,json=body,allow_redirects=False) as r:
        if r.status!=200:return None,'The local tokenizer could not validate this chat request.'
        size=(await r.json()).get('input_tokens')
    if type(size)!=int or size<0:return None,'The local tokenizer returned no valid input count.'
    requested=body.pop('max_completion_tokens',body.get('max_tokens',MAX_OUTPUT))
    if requested in (None,-1):requested=MAX_OUTPUT
    if type(requested)!=int or requested<=0:return None,'Supply a positive output-token budget.'
    available=context-size-8
    if available<min(requested,4096):
        return None,'Context budget exhausted before generation. The saved chat and checkout are intact. Start a shorter continuation using the saved requirements and task checkpoint, or shorten the input.'
    body['max_tokens']=min(MAX_OUTPUT,requested,available)
    return (size,body['max_tokens']),None
