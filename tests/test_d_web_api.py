import unittest
try:
    from fastapi.testclient import TestClient
    from movesight.application.web_api import app
except ModuleNotFoundError as exc:
    if exc.name not in ('fastapi', 'httpx', 'starlette', 'pydantic'):
        raise
    raise unittest.SkipTest('Install requirements-web.txt to run D HTTP tests') from exc


class WebApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_capabilities_and_static(self):
        response = self.client.get('/api/v1/capabilities')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['live'])
        self.assertEqual(response.json()['schema_version'], '2.0.0')
        for path in ('/', '/css/app.css', '/js/app.js', '/js/backend.js', '/assets/hero.jpg'):
            self.assertEqual(self.client.get(path).status_code, 200, path)

    def test_invalid_exercise(self):
        self.assertEqual(self.client.post('/api/v1/diagnostics/bc', json={'exercise':'deadlift'}).status_code, 422)

    def test_real_bc_engines_on_synthetic_input(self):
        for exercise in ('squat', 'pushup'):
            for scenario in ('complete', 'shallow', 'stop_midway'):
                with self.subTest(exercise=exercise, scenario=scenario):
                    r = self.client.post('/api/v1/diagnostics/bc', json={'exercise':exercise,'scenario':scenario})
                    self.assertEqual(r.status_code, 200, r.text)
                    result = r.json()
                    self.assertTrue(result['synthetic'])
                    self.assertFalse(result['actual_audio_played'])
                    expected = 'aborted' if scenario == 'stop_midway' else 'completed'
                    self.assertEqual(result['counts'][expected], 1)
                    self.assertEqual(len(result['final_quality']), 1)
                    self.assertEqual(result['final_quality'][0]['overall'], 'not_scored' if scenario == 'stop_midway' else 'unknown')


if __name__ == '__main__':
    unittest.main()
