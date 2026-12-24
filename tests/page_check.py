# Copyright 2026 Joe Glenn
"""Checks of the live page in a real browser. Run through Hermes' browser tool, which supplies js, cdp and the rest:

    BASE = "http://127.0.0.1:8621"; exec(open("tests/page_check.py").read())

The server must be using a database prepared by page_seed.py, with GITHUB_LOGIN and INFERENCE_URL set.
"""
import json
import time

results = []


def ok(name, passed, info=""):
    results.append((bool(passed), name, info))


def size(w, h, mobile):
    cdp("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=mobile)


def ev(code):
    return json.loads(js("JSON.stringify((()=>{const q=s=>document.querySelector(s),qa=s=>[...document.querySelectorAll(s)];" + code + "})())") or "null")


def click(sel):
    ev(f"q({json.dumps(sel)}).click()")
    time.sleep(.35)


def go(page):
    click(f"nav [data-pg={page}]" if page != "settings" else ".gear")
    time.sleep(.2)


def reload():
    js("location.reload()")
    time.sleep(1.2)


PAGES = ["today", "discover", "engines", "stars", "saved", "settings"]
WIDE = "return document.documentElement.scrollWidth-document.documentElement.clientWidth"
SMALL = """return qa('button,select,input,summary').filter(b=>b.offsetParent&&b.getBoundingClientRect().height<43.5).map(b=>b.textContent.trim().slice(0,20)+' '+Math.round(b.getBoundingClientRect().height))"""
SIDEWAYS = """return qa('main *').filter(e=>e.scrollWidth>e.clientWidth+1&&['auto','scroll'].includes(getComputedStyle(e).overflowX)&&e.tagName!='TEXTAREA').length"""

size(412, 915, True)
new_tab(BASE + "/")
wait_for_load()
size(412, 915, True)
js("localStorage.clear()")
reload()

for machine in ("halo", "cuda"):
    click(f"[data-do=machine][data-v={machine}]")
    for p in PAGES:
        go(p)
        ok(f"{machine} {p} 412: no sideways scroll", ev(WIDE) == 0 and ev(SIDEWAYS) == 0, ev(WIDE))
        ok(f"{machine} {p} 412: targets are 44px", not ev(SMALL), ev(SMALL)[:4])
    go("today")
    ok(f"{machine} today: everything important above the nav",
       ev("const n=q('nav').getBoundingClientRect().top;return qa('.big .ver,.big .act,.news').every(e=>e.getBoundingClientRect().bottom<=n+1)"),
       ev("return [q('nav').getBoundingClientRect().top,...qa('.big .ver,.big .act,.news').map(e=>Math.round(e.getBoundingClientRect().bottom))]"))
    ok(f"{machine}: dark background", ev("return getComputedStyle(document.body).backgroundColor.match(/\\d+/g).every(x=>x<40)"))
looks = {}
for machine in ("halo", "cuda"):
    click(f"[data-do=machine][data-v={machine}]")
    looks[machine] = ev("return [getComputedStyle(document.body).backgroundColor,getComputedStyle(q('h1')).fontFamily,getComputedStyle(q('.btn')).borderRadius,q('h1').textContent]")
ok("the themes and the content differ", all(a != b for a, b in zip(looks["halo"], looks["cuda"])), looks)
reload()
ok("the chosen machine is remembered", ev("return document.documentElement.dataset.machine") == "cuda")
click("[data-do=machine][data-v=halo]")

go("today")
ok("what changed: watch, update, stars", ev("return qa('.news b').map(b=>b.textContent.split(' ')[0])") == ["garden-map", "Gufo", "43"], ev("return qa('.news b').map(b=>b.textContent)"))
go("stars")
ok("stars: two repos fully visible", ev("const n=q('nav').getBoundingClientRect().top;return qa('article').filter(a=>a.getBoundingClientRect().bottom<=n).length") >= 2)
ok("stars: 16 category options", ev("return q('#ca').options.length") == 16)

# Saving, shelves, notes and moving survive a reload
go("discover")
first = ev("return q('[data-do=save]').dataset.id")
ev("qa('article')[3].scrollIntoView()")
y = ev("return Math.round(scrollY)")
ev("qa('article')[3].querySelector('[data-do=save]').click()")
time.sleep(.4)
ok("saving keeps the scroll position", abs(ev("return Math.round(scrollY)") - y) <= 2)
ok("keyboard focus stays on the card", ev("return !!document.activeElement.dataset.id||document.activeElement===document.body"))
kept = ev("return qa('article')[3].querySelector('[data-do=shelf]').dataset.id")
ev("[...qa('article')[3].querySelectorAll('[data-do=shelf]')].find(b=>b.dataset.v=='Try').click()")
time.sleep(.3)
go("saved")
ev("const t=q('[data-note]');t.value='try this on Friday';t.dispatchEvent(new Event('input',{bubbles:true}))")
time.sleep(2.2)  # a background tab runs timers late
reload()
go("saved")
ok("save, shelf and note survive a reload", ev("return [q('[data-note]').value,q('[data-do=shelf][aria-pressed=true]').dataset.v,q('[data-note]').dataset.id]") == ["try this on Friday", "Try", kept])
click("[data-do=unsave]")
ok("removed", ev("return qa('[data-note]').length") == 0)
click("#toast button")
time.sleep(.4)
reload()
go("saved")
ok("undoing a removal brings back shelf and note", ev("return [q('[data-note]')?.value,q('[data-do=shelf][aria-pressed=true]')?.dataset.v]") == ["try this on Friday", "Try"])

go("discover")
order = ev("return qa('article h3').slice(0,4).map(h=>h.textContent)")
ev("qa('[data-do=hide]')[1].click()")
time.sleep(.4)
ok("not for me removes the card", ev("return qa('article h3').slice(0,4).map(h=>h.textContent)") != order)
click("#toast button")
ok("undo puts it back in the same place", ev("return qa('article h3').slice(0,4).map(h=>h.textContent)") == order)

go("stars")
name = ev("return q('[data-do=move]').dataset.id")
was = ev("return q('article .end p').textContent.split('.')[0]")
click("[data-do=move]")
ev("const s=q('[data-move]');s.value='14';s.dispatchEvent(new Event('change',{bubbles:true}))")
time.sleep(.4)
reload()
go("stars")
ok("a moved star stays moved", ev("return q('article .end p').textContent").startswith("Other (you chose this)"), name)
click("[data-do=move]")
ev("const s=q('[data-move]');s.value='3';s.dispatchEvent(new Event('change',{bubbles:true}))")
time.sleep(.4)
ok("moved again", "Self-hosting" in ev("return q('article .end p').textContent"))
ev("const i=q('#q');i.focus();i.value='zzzzqq';i.dispatchEvent(new Event('input',{bubbles:true}))")
time.sleep(.2)
ok("search with no match explains itself", "No stars match" in ev("return q('main').textContent") and ev("return document.activeElement.id") == "q")
click("[data-do=clear]")

# Advice: taste, comparisons, speeds, results and replacements
go("discover")
ok("taste explains itself", "Moved up because you save" in ev("return q('main').textContent"))
click("[data-do=seg][data-v=models]")
text = ev("return q('main').textContent")
ok("a likely upgrade is named", "Likely better than what you have" in text and "3 of 4 shared tests" in text)
ok("own speed first, then the maker's with a link", "80 tokens per second in your test on Dec 21. Crucible reports 93" in text and ev("return !!q('a[href=\"https://github.com/x/y\"]')"))
click("[data-do=seg][data-v=repos]")
go("saved")
ev("const s=q('[data-result]');s.value='works';s.dispatchEvent(new Event('change',{bubbles:true}))")
time.sleep(.4)
ev("const s=q('[data-speed]');s.value='58.5';s.dispatchEvent(new Event('change',{bubbles:true}))")
time.sleep(.4)
ok("result fields fit a phone", ev(WIDE) == 0 and not ev(SMALL), ev(SMALL))
click("[data-do=unsave]")
reload()
go("saved")
click("[data-do=shelfview][data-v=Tried]")
ok("a result outlives the saved item", "works, but not for me, 58.5 tokens per second" in ev("return q('main').textContent"), ev("return q('main').textContent"))
go("stars")
ev("const s=q('#sh');s.value='swap';s.dispatchEvent(new Event('change',{bubbles:true}))")
time.sleep(.3)
ok("a replacement is shown as text", ev("return [qa('main article').length,q('main article').textContent.includes('Possible replacement: better <b>Maintained</b>')]") == [1, True], ev("return q('main article')?.textContent"))
click("[data-do=clear]")

# Hostile text, history, Back, errors
go("discover")
ok("text from the internet is shown, not run", ev("return [q('main').textContent.includes('<img src=x'),window.pwned===undefined,qa('main img').length]") == [True, True, 0])
click("[data-do=seg][data-v=models]")
ok("a failed source says so", "Models" in ev("return q('.note')?.textContent||''"), ev("return q('.note')?.textContent"))
go("engines")
ev("scrollTo(0,700)")
time.sleep(.2)
go("stars")
js("history.back()")
time.sleep(.6)
ok("back returns to the same place", ev("return [location.hash,Math.abs(scrollY-700)<3]") == ["#engines", True], ev("return [location.hash,scrollY]"))
click("#day")
ok("two days of history", ev("return qa('.days button').length") == 2)
ev("qa('.days button')[1].click()")
time.sleep(.5)
ok("a past day can't be changed", ev("return qa('main [data-do=save],main [data-do=hide]').length") == 0 and "looking at" in ev("return q('.note').textContent"))
click(".note button")
ok("back to today", ev("return qa('main [data-do=save]').length") > 0)

ev("window.realFetch=fetch;window.fetch=(u,o)=>o&&o.method!='GET'?Promise.reject(new TypeError('x')):realFetch(u,o)")
go("discover")
click("[data-do=seg][data-v=repos]")
n = ev("return qa('[data-do=save]').length")
click("[data-do=save]")
ok("a failed save is undone and explained", ev("return qa('[data-do=save]').length") == n and "the server" in ev("return q('#toast').textContent"), ev("return q('#toast').textContent"))
ev("window.fetch=realFetch")

go("settings")
time.sleep(.6)
ok("settings lists the Inference Provider's models", ev("return [q('#summary_model').disabled,q('#summary_model').options.length>1]") == [False, True])

size(1240, 900, False)
reload()
for machine in ("halo", "cuda"):
    click(f"[data-do=machine][data-v={machine}]")
    for p in PAGES:
        go(p)
        ok(f"{machine} {p} 1240: no sideways scroll", ev(WIDE) == 0)
go("stars")
ok("desktop has a category list, not a dropdown", ev("return [getComputedStyle(q('.side')).display,getComputedStyle(q('#ca')).display]") == ["block", "none"])
for bad in [r for r in results if not r[0]]:
    print("FAIL", bad[1], bad[2])
print(sum(r[0] for r in results), "of", len(results), "passed")
