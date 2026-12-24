"""Offline browser supplied with an in-memory page and bounded same-origin scripts."""
import json
import sys
from playwright.sync_api import sync_playwright
page_data=json.load(sys.stdin)
with sync_playwright() as p:
    browser=p.firefox.launch(headless=True,firefox_user_prefs={'app.update.auto':False,'network.dns.disablePrefetch':True})
    context=browser.new_context(service_workers='block',accept_downloads=False)
    def route(r):
        item=page_data['resources'].get(r.request.url)
        if item and r.request.method=='GET' and r.request.resource_type in ('document','script'):
            r.fulfill(status=200,content_type=item['type'],body=item['body'])
        else:
            r.abort()
    context.route('**/*',route)
    page=context.new_page()
    page.goto(page_data['url'],wait_until='domcontentloaded',timeout=5000)
    page.wait_for_timeout(650)
    result=page.evaluate("""() => (document.querySelector('main, article') || document.body).innerText.slice(0,3500)""")
    print(json.dumps(result))
    browser.close()
