import re
import unittest
from tests import test_ui_usability


class MenuCleanupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_ui_usability.UiTemplateTests.setUpClass()
        cls.fixture=test_ui_usability.UiTemplateTests()
        cls.app=cls.fixture.app

    def dashboard_fixture(self,admin=False):
        return self.fixture.dashboard_fixture(admin=admin)

    def test_general_entries_group_inspection_history_and_plans(self):
        html=self.dashboard_fixture(admin=True)
        nav=html.split('id="general-navigation">',1)[1].split('</nav>',1)[0]
        # The three inspection destinations belong to one top-level entry.
        top=re.sub(r'<details.*?</details>','',nav,flags=re.S)
        self.assertEqual(len(re.findall(r'<a\b',top)),3)
        self.assertEqual(nav.count('<summary>검사</summary>'),1)
        submenu=nav.split('<div class="sidebar-submenu">',1)[1].split('</div>',1)[0]
        self.assertEqual(re.findall(r'href="([^"]+)">([^<]+)</a>',submenu),[
            ('/inspections/yearly','연도별 검사 이력'),
            ('/inspections/process','공정별 검사 이력'),
            ('/inspection-plans','검사계획'),
        ])
        for text in ['JSON','사용자·권한','백업','Text-to-SQL','정비 관리','기본 설정','Excel']:
            self.assertNotIn(text,nav)

    def test_admin_settings_is_in_topbar_only_for_administrator(self):
        html=self.dashboard_fixture(admin=True)
        topbar=html.split('<header class="topbar">',1)[1].split('</header>',1)[0]
        for text in ['관리자 설정','사용자·권한 관리','백업 관리']:
            self.assertIn(text,topbar)
        for text in ['데이터 적재','JSON 로드','PDF·OCR 검토','품질·입력 현황','품질 이슈','데이터 입력 현황']:
            self.assertNotIn(text,topbar)
        for path in ['/imports','/imports/pdf-review','/quality-issues','/master-data/data-entry-status']:
            self.assertNotIn(f'href="{path}"',topbar)
        ordinary=self.dashboard_fixture(admin=False)
        self.assertNotIn('id="administrator-settings"',ordinary)
        self.assertIn('/settings/preferences', ordinary)

    def test_partial_permissions_hide_general_entries(self):
        with self.app.test_request_context('/'):
            html=self.app.jinja_env.get_template('general_navigation.html').render(
                can_screen=lambda key,*args:key=='INSPECTIONS')
        self.assertNotIn('열교환기 목록',html)
        self.assertNotIn('열교환기 분석',html)
        self.assertIn('검사 이력',html)
        self.assertIn('검사계획',html)

    def test_inspection_pages_open_group_and_mark_current_page(self):
        for path in ('/inspections/yearly','/inspections/process','/inspection-plans'):
            with self.subTest(path=path), self.app.test_request_context(path):
                html=self.app.jinja_env.get_template('general_navigation.html').render(
                    can_screen=lambda key,*args:key=='INSPECTIONS')
                self.assertIn('class="sidebar-group-menu inspection-menu" open',html)
                self.assertIn(f'aria-current=page href="{path}"',html)


if __name__=='__main__':
    unittest.main()
