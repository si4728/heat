import importlib.util,json,sys,unittest
from pathlib import Path
from unittest.mock import patch,MagicMock
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT.parent))
spec=importlib.util.spec_from_file_location('iris2_launcher',ROOT/'server.py')
server=importlib.util.module_from_spec(spec);spec.loader.exec_module(server)

class ServerStartupTests(unittest.TestCase):
 def test_console_monitor_uses_config_unless_overridden(self):
  for configured, override, expected in [(True, [], True), (False, [], False),
                                        (True, ['--usage-monitor', 'off'], False),
                                        (False, ['--usage-monitor', 'on'], True)]:
   with self.subTest(configured=configured, override=override), patch.object(
       server, 'SERVER_USAGE_MONITOR', configured), patch.object(sys, 'argv',
       ['server.py', '--health-check', *override]), patch.object(server, 'create_app') as factory, patch('builtins.print'):
    factory.return_value.test_client.return_value.get.return_value.status_code = 200
    self.assertEqual(server.main(), 0)
    factory.assert_called_once_with({'CONSOLE_USAGE_MONITOR': expected}, initialize_database=False)

 def test_configured_health_check_skips_listener_and_database_startup(self):
  with patch.object(server, 'SERVER_HEALTH_CHECK', True), patch.object(sys, 'argv',
      ['server.py', '--start-mariadb']), patch.object(server, 'create_listener') as listener, patch.object(
      server.subprocess, 'run') as startup, patch.object(server, 'create_app') as factory, patch('builtins.print'):
   factory.return_value.test_client.return_value.get.return_value.status_code = 503
   self.assertEqual(server.main(), 1)
   listener.assert_not_called()
   startup.assert_not_called()

 def test_address_defaults_and_command_line_overrides(self):
  for override, expected in [([], ('127.0.0.2', 4825)),
                             (['--host', '127.0.0.1', '--port', '4826'], ('127.0.0.1', 4826))]:
   with self.subTest(override=override), patch.object(server, 'SERVER_HOST', '127.0.0.2'), patch.object(
       server, 'SERVER_PORT', 4825), patch.object(sys, 'argv',
       ['server.py', '--no-health-check', '--start-mariadb', *override]), patch.object(
       server, 'create_listener', side_effect=OSError) as listener, patch.object(
       server, 'existing_iris2_url', return_value='http://localhost'), patch.object(
       server.subprocess, 'run') as startup, patch('builtins.print'):
    self.assertEqual(server.main(), 0)
    listener.assert_called_once_with(*expected)
    startup.assert_not_called()

 def response(self,payload):
  opener=MagicMock()
  opener.open.return_value.__enter__.return_value.read.return_value=json.dumps(payload).encode()
  return opener
 def test_healthy_duplicate_success(self):
  opener=self.response({'application':'iris2','backend':'mariadb','status':'ok'})
  with patch.object(server,'build_opener',return_value=opener):
   self.assertEqual(server.existing_iris2_url('0.0.0.0',4824),'http://127.0.0.1:4824')
  with patch.object(server,'create_app'),patch.object(server,'create_listener',side_effect=OSError()),patch.object(server,'existing_iris2_url',return_value='http://127.0.0.1:4824'),patch.object(sys,'argv',['server.py']):
   self.assertEqual(server.main(),0)
 def test_other_service_and_unhealthy_are_not_accepted(self):
  for payload in [{'status':'ok','backend':'mariadb'},{'application':'iris2','backend':'mariadb','status':'error'},[]]:
   with self.subTest(payload=payload),patch.object(server,'build_opener',return_value=self.response(payload)):
    self.assertIsNone(server.existing_iris2_url('127.0.0.1',4824))
 def test_unavailable_listener_keeps_error_exit(self):
  with patch.object(server,'create_app'),patch.object(server,'create_listener',side_effect=OSError()),patch.object(server,'existing_iris2_url',return_value=None),patch.object(sys,'argv',['server.py']):
   with self.assertRaises(SystemExit) as caught: server.main()
   self.assertEqual(caught.exception.code,2)
 def test_probe_failure_is_safe(self):
  opener=MagicMock();opener.open.side_effect=TimeoutError()
  with patch.object(server,'build_opener',return_value=opener):
   self.assertIsNone(server.existing_iris2_url('::',4824))
if __name__=='__main__':unittest.main()
