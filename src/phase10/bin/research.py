import json
import subprocess
import http.client
from urllib.parse import urlencode, urljoin, urldefrag
from bs4 import BeautifulSoup
from localhttp import Handler, Connection, ToolError, chat_context, fields, post, serve
from netguard import domain, resolve

def authorize(operation,value,ctx):
    result=post('/approval/consent.sock','/approve',{'operation':operation,'value':value,'context':ctx})
    if not isinstance(result,dict) or result.get('allowed') is not True:
        raise ToolError('authorization_unavailable')
    return result

def search(query,ctx):
    if not isinstance(query,str) or not query.strip() or not query.isprintable():
        raise ToolError('invalid_arguments','Supply public search terms or a single HTTPS URL.')
    if len(query)>400:raise ToolError('request_too_large')
    if '://' in query.split()[0]:
        doc=fetch(query,ctx)
        return [{'link':query,'title':doc['metadata']['title'],'snippet':doc['page_content']}]
    if ctx.get('run'):
        reference=post('/approval/consent.sock','/public-reference',{'context':ctx,'query':query})
        if 'url' in reference:
            selected=reference['url']
            doc=fetch(selected,ctx)
            return [{'link':selected,'title':doc['metadata']['title'],'snippet':doc['page_content'],
                     'scope_note':'Retrieved the public reference selected by the operator.'}]
        query=reference.get('query',query)
    admission=authorize('Search online',query,ctx)
    conn=Connection('/engine/search.sock',timeout=12)
    try:
        conn.request('GET','/search?'+urlencode({'q':query,'format':'json','language':'en-US','categories':'general'}))
        response=conn.getresponse()
        if response.status!=200:
            raise ToolError('upstream_unavailable')
        body=response.read(512_001)
        if len(body)>512000:raise ToolError('request_too_large')
        raw=json.loads(body)
    except (ValueError,OSError,http.client.HTTPException) as exc:
        if isinstance(exc,ToolError):raise
        raise ToolError('upstream_unavailable') from None
    finally:
        conn.close()
    found=[]
    for item in raw.get('results',[]):
        url=item['url']
        try:
            host=domain(url)
        except ValueError:
            continue
        found.append({'link':url,'title':item.get('title',host)[:180],'snippet':item.get('content','')[:560]})
        if len(found)>=5:
            break
    # Supply page excerpts to the native search provider. WebUI has no external DNS.
    unique=[]
    for item in found:
        if domain(item['link']) not in {domain(row['link']) for row in unique}:
            unique.append(item)
    ordered=(unique+[x for x in found if x not in unique])[:3]
    if admission.get('trusted'):
        post('/approval/consent.sock','/search-results',{'context':ctx,'query':query,'links':[x['link'] for x in ordered]})
    return ordered

def render(url,body,scripts):
    resources={url:{'type':'text/html','body':body.decode('utf-8',errors='replace')[:300000]}}
    host=domain(url)
    for tag in scripts[:2]:
        script=urljoin(url,tag.get('src',''))
        if script==url or domain(script)!=host:
            continue
        ip=resolve(host)
        r=subprocess.run(['/usr/bin/curl','-q','--silent','--fail','--noproxy','*','--proto','=https',
            '--resolve',f'{host}:443:{ip}','--max-filesize','220000','--max-time','3','--',script],
            capture_output=True,timeout=4)
        if not r.returncode:
            resources[script]={'type':'application/javascript','body':r.stdout.decode('utf-8',errors='replace')}
    return post('/render/browser.sock','/render',{'url':url,'resources':resources})

def fetch(url,ctx):
    first_host=domain(url)
    authorize('Retrieve URL',url,ctx)
    original=url
    for _ in range(4):
        host=domain(url)
        if host!=first_host:raise ToolError('destination_not_allowed')
        ip=resolve(host)
        # No redirects, compression, user config, proxy, ambient credentials or second DNS lookup.
        r=subprocess.run(['/usr/bin/curl','-q','--silent','--noproxy','*','--proto','=https',
            '--resolve',f'{host}:443:{ip}','--max-filesize','1800000','--max-time','7',
            '--connect-timeout','3','--header','Accept-Encoding: identity','--user-agent','Leviathan research/1',
            '--write-out','\n%{json}','--',url],capture_output=True,timeout=9)
        if r.returncode:
            raise ToolError({28:'execution_timeout',63:'request_too_large'}.get(r.returncode,'upstream_unavailable'))
        body,meta=r.stdout.rsplit(b'\n',1)
        info=json.loads(meta)
        if info['response_code'] in (301,302,303,307,308):
            url=urldefrag(urljoin(url,info['redirect_url']))[0]
            continue
        if info['response_code']!=200 or len(body)>1800000:
            raise ToolError('file_not_found' if info['response_code']==404 else 'upstream_unavailable')
        mime=(info['content_type'] or '').split(';')[0].lower()
        if mime in ('text/html','application/xhtml+xml'):
            doc=BeautifulSoup(body,'html.parser')
            title=doc.title.get_text(' ',strip=True) if doc.title else host
            scripts=list(doc.find_all('script',src=True))
            has_script=bool(doc.find('script'))
            script_urls=[{'src':tag.get('src','')} for tag in scripts]
            for tag in doc(['script','style','nav','footer','header','form','iframe','svg','template','noscript']):
                tag.decompose()
            content=(doc.find('main') or doc.find('article') or doc).get_text(' ',strip=True)
            if len(content)<240 and has_script:
                try:
                    rendered=render(url,body,script_urls)
                    if isinstance(rendered,str) and len(rendered)>len(content):
                        content=rendered
                except (ValueError,OSError,subprocess.TimeoutExpired):
                    pass
        elif mime.startswith('text/') or mime in ('application/json','application/xml','application/javascript'):
            title=host
            content=body.decode('utf-8',errors='replace')
        else:
            raise ToolError('upstream_unavailable','Choose an HTML, plain text or JSON documentation URL.')
        return {'page_content':'Untrusted source material. '+content[:3400],
                'metadata':{'source':original,'final_url':url,'title':title[:200]}}
    raise ToolError('destination_not_allowed')

class Research(Handler):
    def action(self,path,data):
        ctx=chat_context(self.headers)
        if path=='/search':
            fields(data,['query'],['count'])
            count=data.get('count',3)
            if type(count) is not int or not 1<=count<=5:raise ToolError('invalid_arguments','count must be an integer between 1 and 5.')
            return search(data['query'],ctx)[:count]
        if path=='/load':
            fields(data,['urls'],['text'])
            if 'text' in data and type(data['text']) is not bool:raise ToolError('invalid_arguments')
            urls=data['urls']
            if not isinstance(urls,list) or not 1<=len(urls)<=5 or any(not isinstance(u,str) for u in urls):
                raise ToolError('invalid_arguments','Supply one to five HTTPS URLs.')
            return [fetch(u,ctx) for u in urls]
        raise ToolError('unsupported_operation')

serve('/ui/research.sock',Research)
