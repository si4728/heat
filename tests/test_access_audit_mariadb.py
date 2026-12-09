"""Writable audit checks use a disposable iris2-only MariaDB schema, never business rows."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import sys
import time
import unittest
from unittest.mock import patch
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from werkzeug.security import generate_password_hash
from iris2 import services
from iris2 import database
from iris2.app import create_app
from iris2.application.access_audit import AccessAuditEvent, audit_rows, append_events
from iris2.db_config import load_database_config
from iris2.iris_v2_models import AppUser, UserScreenPermission, SchemaVersion
from iris2.migration.access_audit import apply_migration, VERSION
from iris2.migration.migrate_all import engine_for


class AccessAuditMariaDBTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            admin=load_database_config(admin=True)
            settings=load_database_config()
        except ValueError:
            raise unittest.SkipTest('Private local MariaDB configuration is required')
        cls.schema='iris2_test_access_audit_'+uuid.uuid4().hex[:12]
        assert re.fullmatch('iris2_test_access_audit_[0-9a-f]{12}',cls.schema)
        cls.admin=engine_for(admin,'mysql')
        cls.runtime_user=settings['user']
        cls.granted_hosts=[]
        with cls.admin.begin() as c:
            c.exec_driver_sql(f'CREATE DATABASE `{cls.schema}` CHARACTER SET utf8mb4')
        cls.addClassCleanup(cls.drop_schema)
        cls.engine=engine_for(admin,cls.schema)
        for table in [AppUser.__table__,UserScreenPermission.__table__,SchemaVersion.__table__]:
            table.create(cls.engine)
        apply_migration(cls.engine)
        apply_migration(cls.engine)
        with cls.admin.begin() as c:
            for host in ('localhost','127.0.0.1'):
                if c.exec_driver_sql('SELECT COUNT(*) FROM mysql.user WHERE User=%s AND Host=%s',(settings['user'],host)).scalar():
                    c.exec_driver_sql(f'GRANT SELECT,INSERT,UPDATE,DELETE ON `{cls.schema}`.* TO %s@%s',(settings['user'],host))
                    cls.granted_hosts.append(host)
        with Session(cls.engine) as s:
            s.add_all([AppUser(user_id=i,username=f'audit{i}@example.com',display_name=f'Audit {i}',
                password_hash=generate_password_hash('Audit-test-only-924!'),is_admin=i==1,is_active=True) for i in (1,2)])
            s.add(UserScreenPermission(user_id=2,screen_key='DASHBOARD',can_view=True,can_edit=False))
            s.commit()
        settings['name']=cls.schema
        cls.patches=[patch('iris2.database.load_database_config',return_value=settings),
            patch('iris2.services.initialize'),
            patch('iris2.services.active_theme_data',return_value=dict(preset_key='DEFAULT',background_color='#f4f7f7',label_color='#52616a')),
            patch('iris2.web.security.organization_catalog',return_value=dict(entries=[],labels={}))]
        for p in cls.patches:
            p.start();cls.addClassCleanup(p.stop)
        database.get_engine.cache_clear()
        cls.app=create_app(dict(TESTING=True,AUTH_DISABLED=False,CSRF_ENABLED=True,ACCESS_AUDIT_ENABLED=True))
        cls.app.view_functions['dashboard']=lambda:'dashboard'

    @classmethod
    def drop_schema(cls):
        database.get_engine().dispose()
        database.get_engine.cache_clear()
        if hasattr(cls,'engine'):cls.engine.dispose()
        if not re.fullmatch('iris2_test_access_audit_[0-9a-f]{12}',cls.schema):
            raise RuntimeError('Refusing cleanup outside disposable audit schema')
        with cls.admin.begin() as c:
            for host in cls.granted_hosts:
                c.exec_driver_sql(f'REVOKE SELECT,INSERT,UPDATE,DELETE ON `{cls.schema}`.* FROM %s@%s',(cls.runtime_user,host))
            c.exec_driver_sql(f'DROP DATABASE `{cls.schema}`')
        cls.admin.dispose()

    def client(self,uid=None):
        client=self.app.test_client()
        if uid:
            with client.session_transaction() as s:
                s.update(user_id=uid,auth_stamp=services.user_access_profile(uid)['auth_stamp'],last_activity_at=time.time(),csrf_token='audit-test-csrf')
        return client

    def test_actual_login_and_every_access_persist_without_secrets(self):
        c=self.client()
        c.get('/login')
        with c.session_transaction() as s:token=s['csrf_token']
        bad=c.post('/login?token=do-not-store-query',data=dict(username='audit1@example.com',password='do-not-store-password',csrf_token=token))
        self.assertEqual(bad.status_code,200)
        ok=c.post('/login',data=dict(username='audit1@example.com',password='Audit-test-only-924!',csrf_token=token))
        self.assertEqual(ok.status_code,302)
        self.assertEqual(ok.headers['X-Audit-Recorded'],'1')
        self.assertEqual(c.get('/').status_code,200)
        with database.get_engine().connect() as conn:
            events=[dict(r) for r in conn.execute(select(AccessAuditEvent.__table__)).mappings()]
            last_login=conn.scalar(select(AppUser.last_login_at).where(AppUser.user_id==1))
        self.assertIsNotNone(last_login)
        success=next(r for r in events if r['event_type']=='LOGIN_SUCCESS')
        accesses=[r for r in events if r['audit_session_id']==success['audit_session_id'] and r['event_type']=='ACCESS']
        self.assertGreaterEqual(len(accesses),2)
        self.assertTrue(any(r['event_type']=='LOGIN_FAILURE' for r in events))
        for secret in ('do-not-store-query','do-not-store-password',token,'Audit-test-only-924!'):
            self.assertNotIn(secret,repr(events))

    def test_admin_filters_export_and_nonadmin_denial(self):
        c=self.client(1)
        self.assertEqual(c.get('/settings/access-logs').status_code,200)
        view=c.get('/settings/access-logs?event=ACCESS&path=/settings/access-logs')
        self.assertEqual(view.status_code,200)
        self.assertIn('로그온·화면 접근 이력',view.get_data(as_text=True))
        export=c.get('/settings/access-logs/export.csv?event=ACCESS')
        self.assertEqual(export.status_code,200)
        self.assertTrue(export.data.startswith(b'\xef\xbb\xbf'))
        self.assertIn('일시(KST)',export.get_data(as_text=True))
        for path in ['/settings/access-logs','/settings/access-logs/export.csv']:
            self.assertEqual(self.client(2).get(path).status_code,403)
        self.assertEqual(c.get('/settings/access-logs?start=wrong').status_code,400)
        with database.get_engine().connect() as conn:
            count=conn.scalar(select(text('COUNT(*)')).select_from(AccessAuditEvent).where(AccessAuditEvent.result=='DENIED'))
        self.assertGreaterEqual(count,2)

    def test_text_to_sql_audit_queries_are_admin_only_and_use_real_events(self):
        from io import BytesIO
        from openpyxl import load_workbook

        admin, reader = self.client(1), self.client(2)
        for key in ('TEXT_TO_SQL', 'INSPECTIONS'):
            with Session(self.engine) as session:
                session.add(UserScreenPermission(user_id=2,screen_key=key,can_view=True,can_edit=False))
                session.commit()
            self.addCleanup(self.remove_audit_permission, key)
        admin.get('/')
        admin.get('/')
        with patch('iris2.web.routes.text_to_sql.analysis.catalog', return_value=[]):
            page = admin.get('/inspections/text-to-sql')
            self.assertIn('사용자별 화면 접근 건수',page.get_data(as_text=True))
            self.assertNotIn('사용자별 화면 접근 건수',
                             reader.get('/inspections/text-to-sql').get_data(as_text=True))
        prefix = '/inspections/text-to-sql/'
        headers = {'X-CSRF-Token':'audit-test-csrf'}
        question = '오늘 audit1@example.com 사용자별 화면 접근 건수'
        denied = reader.post(prefix+'generate',json=dict(question=question),headers=headers)
        self.assertEqual(denied.status_code,403,denied.json)
        preview = admin.post(prefix+'generate',json=dict(question=question),headers=headers)
        self.assertEqual(preview.status_code,200,preview.json)
        payload = preview.json
        self.assertNotIn('audit1@example.com',payload['proposal']['sql'])
        self.assertIn('audit1@example.com',payload['proposal']['parameters'])
        token = payload['token']
        self.assertEqual(reader.post(prefix+'execute',json=dict(token=token),headers=headers).status_code,403)
        executed = admin.post(prefix+'execute',json=dict(token=token),headers=headers)
        self.assertEqual(executed.status_code,200,executed.json)
        result = executed.json['result']
        self.assertEqual(result['columns'],['username','event_count'])
        self.assertEqual(result['rows'][0]['username'],'audit1@example.com')
        self.assertGreaterEqual(result['rows'][0]['event_count'],2)
        export_key = result['export_key']
        exported = admin.post(prefix+'export',json=dict(key=export_key),headers=headers)
        self.assertEqual(exported.status_code,200)
        workbook = load_workbook(BytesIO(exported.data))
        self.assertEqual(workbook.active['A10'].value,'audit1@example.com')
        detail = admin.post(prefix+'generate',json=dict(question='오늘 audit1@example.com 화면 접근 이력'),
                            headers=headers)
        self.assertEqual(detail.status_code,200,detail.json)
        detail_result = admin.post(prefix+'execute',json=dict(token=detail.json['token']),headers=headers)
        self.assertEqual(detail_result.status_code,200,detail_result.json)
        row = detail_result.json['result']['rows'][0]
        self.assertEqual(row['event_type'],'화면·API 접근')
        self.assertTrue(row['occurred_at'].endswith('+09:00'))
        self.assertNotIn('client_ip',row)
        self.assertNotIn('audit_session_id',row)
        for question, column in (
            ('최근 7일 가장 많이 사용하는 메뉴는?', 'menu'),
            ('최근 7일 가장 많이 사용하는 사용자는?', 'username'),
            ('최근 7일 사용 시간대 순위를 보여줘', 'hour'),
        ):
            preview = admin.post(prefix+'generate',json=dict(question=question),headers=headers)
            self.assertEqual(preview.status_code,200,preview.json)
            response = admin.post(prefix+'execute',json=dict(token=preview.json['token']),headers=headers)
            self.assertEqual(response.status_code,200,response.json)
            rows = response.json['result']['rows']
            self.assertTrue(rows)
            self.assertTrue(all(set(row) == {column, 'event_count'} for row in rows))
            self.assertEqual([row['event_count'] for row in rows],
                             sorted((row['event_count'] for row in rows), reverse=True))
            if column == 'menu':
                self.assertIn('대시보드',[row['menu'] for row in rows])
            if column == 'hour':
                self.assertRegex(rows[0]['hour'],r'^\d\d:00–\d\d:59$')
        permission = admin.post(prefix+'generate',json=dict(question='audit2@example.com의 권한을 조회해 줘'),
                                headers=headers)
        self.assertEqual(permission.status_code,200,permission.json)
        self.assertNotIn('password_hash',permission.json['proposal']['sql'])
        permission_token = permission.json['token']
        permissions = admin.post(prefix+'execute',json=dict(token=permission_token),headers=headers)
        self.assertEqual(permissions.status_code,200,permissions.json)
        permission_row, = permissions.json['result']['rows']
        self.assertEqual(permission_row['username'],'audit2@example.com')
        self.assertEqual(permission_row['account_status'],'활성')
        self.assertIn('대시보드',permission_row['view_screens'])
        self.assertIsNone(permission_row['edit_screens'])
        self.assertEqual(reader.post(prefix+'generate',json=dict(question='사용자별 권한 조회'),
                                     headers=headers).status_code,403)
        self.assertEqual(reader.post(prefix+'execute',json=dict(token=permission_token),
                                     headers=headers).status_code,403)
        profile = services.user_access_profile(1)
        profile.update(is_admin=False,permissions={
            key:dict(can_view=True,can_edit=False) for key in ('TEXT_TO_SQL','INSPECTIONS')})
        with patch('iris2.services.user_access_profile',return_value=profile):
            self.assertEqual(admin.post(prefix+'execute',json=dict(token=token),headers=headers).status_code,403)
            self.assertEqual(admin.post(prefix+'export',json=dict(key=export_key),headers=headers).status_code,403)

    def remove_audit_permission(self, key):
        with self.engine.begin() as connection:
            connection.execute(UserScreenPermission.__table__.delete().where(
                UserScreenPermission.user_id==2,UserScreenPermission.screen_key==key))

    def test_append_only_guards_and_idempotent_migration(self):
        self.client(1).get('/')
        with database.get_engine().connect() as conn:
            identifier=conn.scalar(select(AccessAuditEvent.audit_event_id).limit(1))
            self.assertEqual(conn.scalar(select(text('COUNT(*)')).select_from(SchemaVersion).where(SchemaVersion.version==VERSION)),1)
        for statement in ['UPDATE access_audit_event SET username=:value WHERE audit_event_id=:id',
                          'DELETE FROM access_audit_event WHERE audit_event_id=:id']:
            with self.assertRaises(DBAPIError):
                with database.get_engine().begin() as conn:conn.execute(text(statement),dict(id=identifier,value='tampered'))

    def test_kst_day_boundaries_literal_search_and_pagination(self):
        now=datetime.now(timezone.utc).replace(tzinfo=None)
        base=dict(created_at=now,request_id=uuid.uuid4().hex,audit_session_id=None,user_id=None,
            username='literal%_user',event_type='ACCESS',result='ALLOWED',reason='',method='GET',
            path='/pagination-test',endpoint='test',screen_key='TEST',status_code=200,
            client_ip='127.0.0.1',user_agent='test',duration_ms=1)
        append_events([dict(base,request_id=uuid.uuid4().hex) for _ in range(53)])
        first=audit_rows(dict(user='%_user'),page=1)
        second=audit_rows(dict(user='%_user'),page=2)
        self.assertEqual(first['total'],53)
        self.assertEqual(len(first['rows']),50)
        self.assertEqual(len(second['rows']),3)
        self.assertTrue({r['audit_event_id'] for r in first['rows']}.isdisjoint(r['audit_event_id'] for r in second['rows']))

if __name__=='__main__':unittest.main()
