"""Run with Python Playwright and local Chrome. All pages and exports stay offline."""
import math
from pathlib import Path
from time import perf_counter
from playwright.sync_api import sync_playwright


DEMO = Path(__file__).resolve().parents[1] / 'CourtEdge.html'


def download(page, expected_name):
    with page.expect_download() as save:
        page.locator('#export').click()
    assert save.value.suggested_filename == expected_name
    text = save.value.path().read_text(encoding='utf-8')
    assert len(text.splitlines()) == 253
    return text


def paused(page):
    page.wait_for_selector('.frame.ready')
    assert page.locator('#film').evaluate('v => v.paused && !v.seeking && v.readyState >= 2')


def exercise(page, width):
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.set_default_timeout(5000)
    page.goto(DEMO.as_uri())
    page.wait_for_function('document.querySelector("#film").readyState >= 2')
    raw = download(page, 'court-kalman.csv')
    snapshot = page.evaluate('JSON.stringify(rows)')
    page.locator('#exercise').click()
    paused(page)
    assert '092 / 252' in page.locator('#counter').inner_text()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.locator('#hideBall').click()
    page.keyboard.press('ArrowRight')
    paused(page)
    assert '588.8 px' in page.locator('#readout').inner_text()

    # Simulate the same tap at different viewport sizes.
    box = page.locator('.frame').bounding_box()
    page.mouse.click(box['x'] + 711 * box['width'] / 1280, box['y'] + 365 * box['height'] / 720)
    assert page.locator('#now').inner_text() == 'Manual'
    point = page.evaluate('curr(idx)')
    assert abs(point[0] - 711) <= 5 and abs(point[1] - 365) <= 5
    page.locator('#editX').fill('711')
    page.locator('#editY').fill('365')
    page.locator('#editY').press('Enter')
    assert page.locator('#hit').inner_text() == '93.8%'
    assert page.locator('#a').inner_text() == '237'
    assert page.locator('#ticks .edited').count() == 2

    expected = raw.splitlines()
    expected[92:94] = ['91,3.03333,,,hidden', '92,3.06667,711,365,manual']
    reviewed = download(page, 'court-kalman-reviewed.csv')
    assert reviewed == '\n'.join(expected)
    for method, name in [('2', 'path'), ('3', 'peak'), ('1', 'kalman')]:
        page.locator('#method').select_option(method)
        exported = download(page, f'court-{name}-reviewed.csv')
        assert exported.splitlines()[92:94] == expected[92:94]
        assert page.locator('#ticks .edited').count() == 2

    page.locator('#restore').click()
    assert page.locator('#now').inner_text() == 'Observed'
    page.locator('#undo').click()
    paused(page)
    assert page.locator('#now').inner_text() == 'Manual'
    # Racing an uncompleted seek must never edit the stale image.
    page.evaluate("""() => {
        seek(117);
        seek(50);
        document.querySelector('.frame').click();
    }""")
    paused(page)
    assert page.locator('#ticks .edited').count() == 2
    for _ in range(3):
        if page.locator('#undo').is_disabled():
            break
        page.locator('#undo').click()
        paused(page)
    assert '092 / 252' in page.locator('#counter').inner_text()
    assert page.locator('#undo').is_disabled()
    assert page.locator('#ticks .edited').count() == 0
    assert raw == download(page, 'court-kalman.csv')
    assert page.evaluate('JSON.stringify(rows)') == snapshot

    # Both raw points here say observed. Only the second is flagged.
    page.locator('#flagNext').click()
    paused(page)
    assert '093 / 252' in page.locator('#counter').inner_text()
    assert '16 px' in page.locator('#reason').inner_text()
    assert '23' in page.locator('#flagNext').inner_text()
    page.locator('#method').select_option('3')
    assert '22' in page.locator('#flagNext').inner_text()
    page.evaluate('seek(251)')
    paused(page)
    page.locator('#flagNext').click()
    paused(page)
    assert '001 / 252' in page.locator('#counter').inner_text()
    assert 'No estimate' in page.locator('#reason').inner_text()

    page.locator('#play').click()
    page.wait_for_function('!document.querySelector("#film").paused')
    page.wait_for_selector('#editor', state='hidden')
    page.locator('.frame').click()
    page.locator('#play').click()
    assert page.locator('#ticks .edited').count() == 0
    assert not errors, errors
    print(f'{width}px | two reviewed rows, all other rows unchanged, undo restored original CSV')


def timed_repairs(page):
    """Isolate UI overhead. A script already knows every bad frame and the correct answer."""
    page.reload()
    page.wait_for_function('document.querySelector("#film").readyState >= 2')
    expected = download(page, 'court-kalman.csv').splitlines()
    repairs = {}
    for frame, (target, guess, _, _) in enumerate(page.evaluate('rows')):
        if target and (not guess or math.dist(target, guess[:2]) > 8):
            repairs[frame] = target
        elif not target and guess:
            repairs[frame] = None
    assert len(repairs) == 24
    start = perf_counter()
    page.locator('#repair').click()
    for frame, target in repairs.items():
        page.locator('#scrub').evaluate("""(el, frame) => {
            el.value = frame;
            el.dispatchEvent(new Event('input'));
        }""", frame)
        paused(page)
        prefix = expected[frame + 1].split(',')[:2]
        if target:
            x, y = map(str, target)
            page.locator('#editX').fill(x)
            page.locator('#editY').fill(y)
            page.locator('#place').click()
            suffix = [x, y, 'manual']
        else:
            page.locator('#hideBall').click()
            suffix = ['', '', 'hidden']
        expected[frame + 1] = ','.join(prefix + suffix)
    page.locator('#repair').click()
    result = download(page, 'court-kalman-reviewed.csv')
    duration = perf_counter() - start
    assert result.splitlines() == expected
    assert page.locator('#sessionTime').is_visible()
    assert page.locator('#hit').inner_text() == '93.8%'
    print(f'{duration:.2f} s | 24 scripted repairs through CSV download, excludes human review')


if __name__ == '__main__':
    with sync_playwright() as pw:
        with pw.chromium.launch(channel='chrome', headless=True) as browser:
            for width in (320, 390, 820, 1360):
                page = browser.new_page(viewport={'width': width, 'height': 850}, offline=True)
                exercise(page, width)
                if width == 1360:
                    print('Chrome', browser.version)
                    for _ in range(3):
                        timed_repairs(page)
                page.close()
