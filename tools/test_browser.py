"""Optional end-to-end smoke test. Playwright and Chromium are developer tools only."""
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sys
import tempfile
import threading

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import desk


def check(browser, url, live, phone):
    page = browser.new_page(viewport=dict(width=390, height=844) if phone else dict(width=1410, height=1040))
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.set_default_timeout(12000)

    def ready():
        page.locator('body[aria-busy]').wait_for(state='detached', timeout=30000)
        assert not errors, errors
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), 'page overflow'

    def click(action, value=None):
        selector = f'[data-act="{action}"]'
        if value:
            selector += f'[data-val="{value}"]'
        page.locator(selector).first.click()
        ready()

    def screenshot(name):
        directory = os.environ.get('CASERELAY_SCREENSHOTS')
        if directory and live == (name != 'queue'):
            page.locator("#alert:empty").wait_for(state="attached")
            page.screenshot(path=Path(directory) / (name + ('-m' if phone else '') + '.png'))

    try:
        page.goto(url)
        page.locator('[data-act="demo-start"]').wait_for()
        ready()
        screenshot('queue')
        click('open-day', 'quiet')
        assert 'OPS-144' in page.locator('#dailyBody').inner_text()
        click('list')
        click('demo-start')
        screenshot('lead')
        assert 'next question' in page.locator('#main').inner_text().lower()
        if live:
            click('discussion')
            assert 'Verification' in page.locator('#dialogContent').inner_text()
            click('close')
        click('resolve')
        page.locator('#remarks').fill('Add instruction: Check the completed release manifest.')
        click('revise')
        click('run-replay')
        if live:
            page.locator('.compareCase summary').filter(has_text='OPS-104').first.click()
            assert 'Recorded check' in page.locator('.compareCase[open]').inner_text()
        screenshot('replay')
        assert 'Gained' in page.locator('#main').inner_text()
        click('ask-wiki')
        click('chat-scope', 'all')
        click('ask', 'C-018')
        assert 'OPS-143' in page.locator('#chat').inner_text()
        assert page.locator('#chat').evaluate(
            'p => p.lastElementChild.getBoundingClientRect().top >= p.getBoundingClientRect().top - 2')
        screenshot('lookup')
        click('ask', 'ERP pricer')
        assert 'Yuna Lim' in page.locator('#chat').inner_text()
        click('ask', 'SQL workshop.component_cost')
        assert 'demo_catalog' in page.locator('#chat').inner_text()
        if live:
            click('review')
            click('review-procedures')
            click('write-procedure')
            fields = dict(title='Missing component cost', scope='MY ERP',
                          check='Compare the assembly amount against the release manifest.',
                          exception='Escalate if the component should be billed separately.',
                          owner='Pricing operations', reference='Pricing handbook, section 4',
                          expires=(datetime.now(timezone.utc).date() + timedelta(days=120)).isoformat(),
                          reason='Checked the current handbook.')
            for name, value in fields.items():
                page.locator(f'#procedureForm [name="{name}"]').fill(value)
            page.locator('[name="independent"]').check()
            page.locator('#procedureForm [type="submit"]').click()
            ready()
            for mode in ['approve', 'apply']:
                click('procedure_' + mode)
                page.locator('#procedureDecision [name="reason"]').fill('Confirmed handbook scope.')
                page.locator('#procedureDecision [type="submit"]').click()
                ready()
            click('wiki')
            click('open-procedure')
            assert 'section 4' in page.locator('#dialogContent').inner_text()
            click('close')
            click('ask-wiki')
            assert 'demo_catalog' not in page.locator('#chat').inner_text()
            click('ask', 'component cost')
            assert 'Procedure' in page.locator('#chat').inner_text()
        click('lang', 'zh')
        click('list')
        assert '工单' in page.locator('#main').inner_text()
        print('PASS', 'Python desk' if live else 'offline', 'mobile' if phone else 'desktop', flush=True)
    finally:
        page.close()


def main():
    with sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=os.environ.get('CHROMIUM_EXECUTABLE'))
        for phone in (False, True):
            check(browser, (ROOT / 'references/desk-demo.html').as_uri(), False, phone)
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                (root / 'rehearsal-only').touch()
                desk.rehearsal(root)
                server, url = desk.make_server(desk.Desk(root, True, True))
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    check(browser, url, True, phone)
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join()
        browser.close()


if __name__ == '__main__':
    main()
