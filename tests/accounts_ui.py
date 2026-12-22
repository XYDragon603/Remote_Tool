from playwright.sync_api import sync_playwright
import secrets

def check(root,base,admin,friend):
    with sync_playwright() as p:
        browser=p.chromium.launch(channel='chrome',headless=True)
        ctx=browser.new_context(locale='zh-CN')
        errors=[]
        def serve(route):
            url=route.request.url
            if not url.startswith(base+'/'):
                return route.abort()
            path=url[len(base):].split('?')[0]
            if path.startswith('/api/'):
                return route.continue_()
            if path in ('/account','/login','/'):
                path=('/index' if path=='/' else path)+'.html'
            file=(root/'web'/path[1:]).resolve()
            if not file.is_relative_to(root/'web') or not file.is_file():
                return route.abort()
            return route.fulfill(path=file,content_type={'.js':'text/javascript','.css':'text/css','.html':'text/html; charset=UTF-8'}.get(file.suffix))
        ctx.route('**/*',serve)
        page=ctx.new_page()
        page.set_default_timeout(6500)
        page.on('pageerror',lambda e:errors.append(type(e).__name__))
        def login(user):
            page.goto(base+'/login')
            page.fill('#email',user['email'])
            page.fill('#password',user['password'])
            page.check('#agree')
            page.click('#login-submit')
            page.wait_for_selector('#devices .empty,#devices .device')
        login(admin)
        page.click('#provision summary')
        page.click('.lang-toggle')
        assert page.inner_text('#create-account button')=='Create account'
        page.set_viewport_size({'width':390,'height':844})
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.click('.lang-toggle')
        new=dict(email='created@example.invalid',username='FriendNew',password=secrets.token_hex(16))
        page.fill('#new-email',friend['email'])
        page.fill('#new-name',new['username'])
        page.fill('#new-password',new['password'])
        page.fill('#new-repeat','mismatch-12345')
        def submit(msg):
            page.click('#create-account button')
            page.wait_for_selector('output[data-key="admin.'+msg+'"]')
        submit('mismatch')
        page.fill('#new-repeat',new['password'])
        submit('duplicate')
        page.fill('#new-email',new['email'])
        submit('done')
        assert not page.input_value('#new-password')
        page.click('#logout')
        page.wait_for_url(base+'/')
        login(new)
        assert page.locator('#provision').is_hidden()
        assert page.inner_text('#account-name')==new['username']
        page.click('#logout')
        page.wait_for_url(base+'/')
        assert not errors,errors
        print('PASS browser admin form, bilingual, 390px, mismatch, duplicate, create, new account login, hidden admin, logout')
        browser.close()
