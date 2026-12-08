"""Headless phone test of the built app. usage: python3 test_app.py DIST PASSWORD SHOT_DIR"""
import sys, os, subprocess, time, json
from playwright.sync_api import sync_playwright

DIST, PW, SHOTS = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(SHOTS, exist_ok=True)
srv = subprocess.Popen([sys.executable, '-m', 'http.server', '8765', '-d', DIST], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1)
errors, results = [], []


def ok(name, cond, info=''):
    results.append(('PASS' if cond else 'FAIL', name, info))


try:
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--autoplay-policy=no-user-gesture-required'])
        ctx = b.new_context(viewport={'width': 412, 'height': 860}, device_scale_factor=2, is_mobile=True, has_touch=True)
        pg = ctx.new_page()
        pg.on('console', lambda m: errors.append(f'console.{m.type}: {m.text}') if m.type in ('error', 'warning') else None)
        pg.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))
        pg.goto('http://localhost:8765/')
        pg.wait_for_selector('#pw')
        pg.screenshot(path=f'{SHOTS}/01-lock.png')
        pg.fill('#pw', 'wrong'); pg.click('#lf button'); pg.wait_for_function("document.querySelector('#lerr').textContent==='Wrong password'", timeout=20000)
        ok('wrong password rejected', True)
        pg.fill('#pw', PW); pg.click('#lf button')
        pg.wait_for_selector('#go', timeout=20000)
        ok('unlock + home', True)
        pg.wait_for_function("document.querySelector('#net').textContent.includes('offline ✓')", timeout=90000)
        ok('service worker ready', 'offline ✓' in pg.inner_text('#net'), pg.inner_text('#net'))
        pg.screenshot(path=f'{SHOTS}/02-home.png')
        # dialogue
        pg.goto('http://localhost:8765/#/dlg/1'); pg.wait_for_selector('#lines .line')
        n = pg.locator('#lines .line[data-s]').count(); ok('dialogue lines ch1', n > 40, str(n))
        pg.locator('#lines [data-p]').first.click(); time.sleep(1.2)
        st = pg.evaluate("(() => { const a = [...document.querySelectorAll('audio')]; return null })()")
        playing = pg.evaluate("window.__p = (typeof player !== 'undefined') ? {src: player.src.slice(0,5), t: player.currentTime, paused: player.paused} : null; window.__p")
        ok('dialogue audio plays', playing and playing['src'] == 'blob:' and playing['t'] > 0.2, json.dumps(playing))
        pg.locator('.w').first.click(); time.sleep(0.4)
        ok('word popup', pg.is_visible('#sheet') and len(pg.inner_text('#sheet')) > 3, pg.inner_text('#sheet')[:60])
        pg.screenshot(path=f'{SHOTS}/03-dialogue.png')
        # today: sentences
        pg.goto('http://localhost:8765/#/today'); pg.wait_for_selector('#show')
        pg.screenshot(path=f'{SHOTS}/04-review-front.png')
        for k in range(3):
            pg.click('#show'); pg.wait_for_selector('#rates [data-g="3"]')
            if k == 0: pg.screenshot(path=f'{SHOTS}/05-review-back.png')
            pg.click('#rates [data-g="3"]'); time.sleep(0.3)
        cards = pg.evaluate("Object.keys(JSON.parse(localStorage.getItem('nl.progress')).cards).length")
        ok('review saves progress', cards == 3, str(cards))
        # grammar
        pg.goto('http://localhost:8765/#/gram/g02-order'); pg.wait_for_selector('#prac')
        pg.screenshot(path=f'{SHOTS}/06-grammar.png')
        pg.click('#prac'); pg.wait_for_selector('.card .mode')
        seen = set()
        for k in range(11):
            if pg.locator('.opts button').count():
                pg.locator('.opts button').first.click(); seen.add('choice')
            elif pg.locator('#ans').count():
                pg.fill('#ans', 'Vandaag ben ik jarig.'); pg.click('#chk'); seen.add('type')
            elif pg.locator('#pool .tile').count():
                if 'order' not in seen: pg.screenshot(path=f'{SHOTS}/07-order.png')
                for _ in range(pg.locator('#pool .tile').count()):
                    pg.locator('#pool .tile:not(.used)').first.click()
                pg.click('#chk'); seen.add('order')
            pg.wait_for_selector('#fb:not([hidden])')
            pg.click('#nx'); time.sleep(0.15)
        ok('grammar exercise types', seen == {'choice', 'type', 'order'}, str(seen))
        ok('grammar results page', 'correct' in pg.inner_text('#view'), pg.inner_text('#view')[:40])
        # drills
        pg.goto('http://localhost:8765/#/drill/2'); pg.wait_for_selector('#start'); pg.click('#start')
        pg.wait_for_selector('#chk'); pg.screenshot(path=f'{SHOTS}/08-drill.png')
        pg.click('#chk'); pg.wait_for_selector('#yes'); pg.screenshot(path=f'{SHOTS}/09-drill-answer.png'); pg.click('#no'); time.sleep(0.3)
        due = pg.evaluate("Object.values(JSON.parse(localStorage.getItem('nl.progress')).drills).length")
        ok('drill result saved', due == 1, str(due))
        # role play
        pg.goto('http://localhost:8765/#/role/1'); pg.wait_for_selector('[data-sp]')
        pg.locator('[data-sp="Susy"]').click()
        pg.wait_for_selector('#ck', timeout=60000)
        pg.screenshot(path=f'{SHOTS}/10-roleplay.png')
        pg.click('#ck'); pg.wait_for_selector('#nx'); pg.click('#nx')
        ok('role-play turn', True)
        # chapter + progress + settings pages render
        for r in ('ch/2', 'sent/1', 'rv/1', 'review', 'progress', 'settings'):
            pg.goto(f'http://localhost:8765/#/{r}'); time.sleep(0.4)
            ok(f'page {r}', len(pg.inner_text('#view')) > 30)
        pg.goto('http://localhost:8765/#/ch/1'); time.sleep(0.3); pg.screenshot(path=f'{SHOTS}/11-chapter.png')
        # chapters 3-4
        pg.goto('http://localhost:8765/#/dlg/4'); pg.wait_for_selector('#lines .line')
        ok('dialogue lines ch4', pg.locator('#lines .line[data-s]').count() > 45, str(pg.locator('#lines .line[data-s]').count()))
        pg.goto('http://localhost:8765/#/role/3'); pg.wait_for_selector('[data-sp]')
        sps = [pg.locator('[data-sp]').nth(i).get_attribute('data-sp') for i in range(pg.locator('[data-sp]').count())]
        ok('ch3 roles split', 'Andres' in sps and not any(' en ' in x for x in sps), str(sps))
        pg.locator('[data-sp="Andres"]').click(); pg.wait_for_selector('#ck', timeout=60000); pg.click('#ck'); pg.wait_for_selector('#nx')
        ok('ch3 role-play turn', True)
        pg.goto('http://localhost:8765/#/gram/g04-dayparts'); pg.wait_for_selector('#prac'); pg.click('#prac'); pg.wait_for_selector('.card .mode')
        ok('ch4 grammar opens', pg.locator('.card .mode').count() == 1)
        # chapters 5-6
        pg.goto('http://localhost:8765/#/dlg/6'); pg.wait_for_selector('#lines .line')
        ok('dialogue lines ch6', pg.locator('#lines .line[data-s]').count() > 45, str(pg.locator('#lines .line[data-s]').count()))
        pg.goto('http://localhost:8765/#/role/6'); pg.wait_for_selector('[data-sp]')
        pg.locator('[data-sp="Christine"]').click(); pg.wait_for_selector('#ck', timeout=60000); pg.click('#ck'); pg.wait_for_selector('#nx')
        ok('ch6 role-play turn', True)
        pg.goto('http://localhost:8765/#/sent/5/l'); time.sleep(0.5)
        ok('ch5 listening list', pg.locator('#view .card').count() >= 13, str(pg.locator('#view .card').count()))
        # chapters 7+ (generic checks)
        later = pg.evaluate("C.chapters.filter(c=>c.n>=7).map(c=>({n:c.n, d:c.dialogue.filter(id=>!C.s[id].n).length, sp:c.speakers, g:c.grammar, l:c.listening.length}))")
        for c in later:
            n = c['n']
            pg.goto(f'http://localhost:8765/#/dlg/{n}'); pg.wait_for_selector('#lines .line')
            cnt = pg.locator('#lines .line[data-s]').count()
            ok(f'ch{n} dialogue lines', cnt == c['d'], f"{cnt}/{c['d']}")
            pg.goto(f'http://localhost:8765/#/role/{n}'); pg.wait_for_selector('[data-sp]')
            sp = c['sp'][1] if len(c['sp']) > 1 else c['sp'][0]
            pg.locator(f'[data-sp="{sp}"]').click(); pg.wait_for_selector('#ck', timeout=90000); pg.click('#ck'); pg.wait_for_selector('#nx')
            ok(f'ch{n} role-play turn', True, sp)
            for gid in c['g']:
                pg.goto(f'http://localhost:8765/#/gram/{gid}'); pg.wait_for_selector('#prac'); pg.click('#prac'); pg.wait_for_selector('.card .mode')
            ok(f'ch{n} grammar opens', len(c['g']) >= 1, ','.join(c['g']))
            pg.goto(f'http://localhost:8765/#/sent/{n}/l'); time.sleep(0.5)
            ok(f'ch{n} listening list', pg.locator('#view .card').count() >= c['l'], f"{pg.locator('#view .card').count()}/{c['l']}")
            pg.goto(f'http://localhost:8765/#/drill/{n}'); time.sleep(0.4)
            ok(f'ch{n} drill page', len(pg.inner_text('#view')) > 30)
        pg.goto(f'http://localhost:8765/#/dlg/{later[-1]["n"]}' if later else 'http://localhost:8765/#/dlg/6'); time.sleep(0.5)
        pg.screenshot(path=f'{SHOTS}/20-last-dialogue.png')
        # offline reload
        ctx.set_offline(True)
        pg.goto('http://localhost:8765/#/dlg/2'); pg.wait_for_selector('#lines .line', timeout=20000)
        pg.locator('#lines [data-p]').nth(3).click(); time.sleep(1.2)
        playing = pg.evaluate("({src: player.src.slice(0,5), t: player.currentTime})")
        ok('offline: app + audio work', playing['src'] == 'blob:' and playing['t'] > 0.2, json.dumps(playing))
        b.close()
finally:
    srv.terminate()

for r in results:
    print(*r)
print('console/page errors:', len(errors))
for e in errors[:15]:
    print('  ', e[:200])
