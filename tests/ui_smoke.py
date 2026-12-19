"""Run against the loopback-only preview. Never sends commands to Steam."""
import json
import os
from pathlib import Path
import shutil
import urllib.request

from playwright.sync_api import sync_playwright, expect

URL = "http://127.0.0.1:32921"
SHOTS = os.environ.get("DROPDESK_SHOTS")


def capture(page, name):
    if SHOTS:
        path = Path(SHOTS) / (name + ".png")
        path.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(path), full_page=True)


def demo_page(browser, errors):
    page = browser.new_page(viewport={"width": 1280, "height": 810})
    page.set_default_timeout(5000)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(URL, wait_until="networkidle")
    assert page.locator(".profileRow").count() >= 5
    assert page.is_visible("#demoBanner")
    assert page.is_disabled(".playOne")
    capture(page, "accounts-demo")
    page.locator("[data-op=add]").first.click()
    page.fill("#form [name=name]", "Проверка <HTML>")
    page.fill("#form [name=id]", "76561198000003654")
    page.click("#form button[type=submit]")
    target = page.locator('#profiles [data-id="76561198000003654"]')
    target.wait_for()
    assert "Проверка <HTML>" in target.inner_text()
    page.click("[data-tab=queue]")
    page.wait_for_selector(".queueRow")
    entry = page.locator('.queueRow[data-key="76561198000003654"]')
    entry.locator("[data-act=xp]").click()
    page.click("#form summary")
    page.fill("#ocrText", "Текущий опыт: 1 852. Вам доступны бесплатные награды.")
    page.click("#extract")
    assert page.input_value("#bookXP") == "1852"
    assert page.is_checked("#bookReady")
    page.click("#form [type=submit]")
    page.wait_for_selector("dialog[open]", state="detached")
    assert "Доступен" in entry.inner_text()
    count = page.locator(".queueRow").count()
    for target_pos in reversed(range(count - 1)):
        entry.locator("[data-act=up]").click()
        expect(page.locator(".queueRow").nth(target_pos)).to_have_attribute("data-key","76561198000003654")
    assert page.locator(".queueRow").first.get_attribute("data-key") == "76561198000003654"
    page.click('#queue [data-act=start]')
    page.wait_for_selector(".queueCurrent")
    assert "Проверка <HTML>" in page.locator(".queueCurrent").inner_text()
    page.click('#queue [data-act=pause]')
    page.wait_for_selector('#queue [data-act=start]:enabled')
    page.click('#queue [data-act=start]')
    page.wait_for_selector('#queue [data-act=pause]:enabled')
    entry.locator("[data-act=items]").click()
    page.locator(".itemName").first.fill("Киловатт")
    expect(page.locator("#suggest0 option").first).to_have_attribute("value", "Kilowatt Case")
    page.click("#example")
    page.locator(".itemPrice").nth(2).fill("")
    page.click("#bestPair")
    assert "нужны" in page.inner_text("#suggestion")
    page.click("#example")
    page.click("#bestPair")
    expect(page.locator("#suggestion")).to_contain_text("56,55")
    assert page.locator(".itemSelect:checked").count() == 2
    assert page.locator(".itemSelect").nth(3).is_checked()
    assert not page.locator(".itemSelect").nth(1).is_checked()
    page.check('#form [name=confirm]')
    page.click("#form button[type=submit]")
    page.wait_for_selector("dialog[open]", state="detached")
    assert "Получен" in entry.inner_text()
    assert "Проверка <HTML>" not in page.locator(".queueCurrent").inner_text()
    before_skip = page.locator(".queueCurrent").get_attribute("data-key")
    page.click('#queue [data-act=skip]')
    expect(page.locator(".queueCurrent")).not_to_have_attribute("data-key", before_skip)
    page.click('#queue [data-act=stop]')
    page.wait_for_selector('#queue [data-act=stop]:disabled')
    page.click('[data-tab=history]')
    page.wait_for_selector(".record")
    record = page.locator(".record").first
    assert "Gallery Case" in record.inner_text() and "Fever Case" in record.inner_text()
    record.locator('[data-act=sale]').first.click()
    page.fill('#form [name=amount]', "10,52")
    page.click("#form button[type=submit]")
    page.wait_for_selector("dialog[open]", state="detached")
    assert "24,52" in page.locator(".numbers").inner_text()
    record.locator('[data-act=undo]').click()
    page.click("#form button[type=submit]")
    page.wait_for_selector("dialog[open]", state="detached")
    assert "14,00" in page.locator(".numbers").inner_text()
    page.click('[data-tab=profiles]')

    target.locator("[data-op=edit]").click()
    page.click("#deleteAccount")
    page.click("#form button[type=submit]")
    target.wait_for(state="detached")
    page.click("[data-tab=log]")
    page.locator(".entry").first.wait_for()
    page.click("[data-tab=settings]")
    page.locator("#preferences").wait_for()
    page.click("[data-tab=practice]")
    assert page.is_visible("#install")
    page.click("[data-tab=arena]")
    page.click("#play")
    page.wait_for_timeout(360)
    page.click("#pause")
    page.click("[data-tab=profiles]")
    assert page.is_visible("#officialDM")
    page.close()


def simulated_bridge(browser, errors):
    # Test the view contract separately from the native Windows integration.
    # This fixture is never bundled into the application.
    req = urllib.request.Request(URL + "/demo/snapshot", b"{}",
                                 headers={"Content-Type": "application/json", "Origin": URL})
    with urllib.request.urlopen(req, timeout=3) as response:
        fixture = json.load(response)
    fixture["demo"] = False
    fixture["live"].update(steam=True, gameDir="C:\\CS2", listening=True, id=fixture["accounts"][1]["id"])
    page = browser.new_page(viewport={"width": 1100, "height": 720})
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.set_default_timeout(5000)
    page.add_init_script("window.fixture=" + json.dumps(fixture) + ";" + r"""
      window.launches=[];
      window.go={main:{App:{Call:async(op,raw)=>{
        const v=window.fixture;
        if(op==='servers'){
          const row={gs_ip:'104.128.48.8:27115',gs_map:'de_mirage',
              gs_type:'Headshot only',gs_region:'North America',gs_location:'Chicago'};
          const live={humans:12,bots:1,capacity:22,seen:Math.floor(Date.now()/1000)-12};
          return JSON.stringify([
             {...row,online:live},
             {...row,gs_ip:'104.128.48.8:27215',online:{...live,humans:0,bots:6}},
             {...row,gs_ip:'104.128.48.8:27315',online:{...live,humans:22,bots:0}},
             {...row,gs_ip:'104.128.48.8:27415',online:{...live,seen:1234}},
             {...row,gs_ip:'104.128.48.8:27515'}
          ]);
        }
        if(op==='play'){
          const request=JSON.parse(raw);
          window.launches.push(request);
          v.play={...request,phase:request.watch?'dm':'verify',note:'Проверка интерфейса'};
        }
        if(op==='cancelPlay')v.play={};
        return JSON.stringify(v);
      }}}};
    """)
    page.goto(URL, wait_until="networkidle")
    assert page.get_attribute("#officialDM", "aria-pressed") == "true"
    assert not page.is_visible("#serverAddress")
    page.select_option("#dmGroup", "mg_casualdelta")
    page.locator(".playOne").first.click()
    page.wait_for_selector("[data-op=cancelPlay]")
    req = page.evaluate("window.launches[0]")
    assert req["id"] == fixture["accounts"][0]["id"]
    assert req["target"] == {"kind": "official", "group": "mg_casualdelta"}
    assert "options" not in req and req["gsi"]
    page.click("[data-op=cancelPlay]")
    page.click("#publicDM")
    page.click("#chooseServer")
    assert page.locator("#serverList label").count() == 1
    assert "12 / 22" in page.locator("#serverList").inner_text()
    page.uncheck("#hasRoom")
    assert page.locator("#serverList label").count() == 2
    page.uncheck("#hasPlayers")
    assert page.locator("#serverList label").count() == 5
    capture(page, "directory-fixture")
    page.check("#hasPlayers")
    page.check("#hasRoom")
    page.fill("#filterServer", "mirage")
    page.click("#serverList label")
    page.click("#form [type=submit]")
    assert page.input_value("#serverAddress") == "104.128.48.8:27115"
    capture(page, "community-fixture")
    page.uncheck("#dmGSI")
    page.locator(".playOne").nth(1).click()
    page.wait_for_selector("[data-op=cancelPlay]")
    req = page.evaluate("window.launches[1]")
    assert req["target"] == {"kind": "community", "address": "104.128.48.8:27115"}
    assert not req["gsi"]
    page.evaluate("""() => {
      const v=window.fixture;
      v.live.gamePID=111;
      v.live.telemetry={id:v.live.id,stats:{kills:23,deaths:15,assists:3,score:101}};
    }""")
    page.click("[data-op=cancelPlay]")
    page.locator(".playOne").nth(1).click()
    page.wait_for_selector("[data-op=cancelPlay]")
    assert page.evaluate("window.launches[2]") == {"watch": True, "id": fixture["accounts"][1]["id"]}
    page.evaluate("window.fixture.play.gsi=true")
    page.wait_for_selector(".matchStats")
    assert "23" in page.locator(".matchStats").inner_text()
    capture(page, "match-fixture")
    page.click("[data-op=cancelPlay]")
    for w in [920, 1024, 1280, 1536]:
        page.set_viewport_size({"width": w, "height": 720})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM") or shutil.which("chromium"),
                                     headless=True, args=["--enable-unsafe-swiftshader"])
        failures = []
        demo_page(browser, failures)
        simulated_bridge(browser, failures)
        browser.close()
        assert not failures, failures
        print("PASS demo, queue, XP, recommendations, drop, sale, undo, account editing, official request, community chooser, tracking and viewport widths")
