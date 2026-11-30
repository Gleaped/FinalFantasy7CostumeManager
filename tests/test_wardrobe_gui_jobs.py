import queue
import types
import unittest
from unittest import mock

import wardrobe_gui


class Button:
    def __init__(self, state):
        self.state = state

    def __getitem__(self, key):
        return self.state

    def __setitem__(self, key, value):
        self.state = value


class WardrobeGuiJobTests(unittest.TestCase):
    def _app(self):
        return types.SimpleNamespace(q=queue.Queue(), jobs=0, _busy_buttons=set())

    def test_disabled_optional_button_does_not_block_job(self):
        app = self._app()
        action = Button("normal")
        unavailable = Button("disabled")

        with mock.patch.object(wardrobe_gui.threading, "Thread") as thread:
            wardrobe_gui.App.job(app, lambda log: None, None, [action, unavailable], mock.Mock())

        thread.assert_called_once()
        thread.return_value.start.assert_called_once()
        self.assertEqual(app.jobs, 1)
        self.assertEqual(action.state, "disabled")
        self.assertEqual(unavailable.state, "disabled")

    def test_control_already_owned_by_another_job_prevents_overlap(self):
        app = self._app()
        busy = Button("disabled")
        other = Button("normal")
        app._busy_buttons.add(busy)

        with mock.patch.object(wardrobe_gui.threading, "Thread") as thread:
            wardrobe_gui.App.job(app, lambda log: None, None, [busy, other], mock.Mock())

        thread.assert_not_called()
        self.assertEqual(app.jobs, 0)
        self.assertEqual(other.state, "normal")

    def test_completion_releases_busy_controls(self):
        app = self._app()
        button = Button("disabled")
        app._busy_buttons.add(button)
        app.jobs = 1
        app.pump = lambda: None
        app.after = lambda *_args: None
        progress = mock.Mock()
        app.q.put(("end", ([button], progress, None, None), None))

        wardrobe_gui.App.pump(app)

        self.assertNotIn(button, app._busy_buttons)
        self.assertEqual(button.state, "normal")
        self.assertEqual(app.jobs, 0)
        progress.stop.assert_called_once()


if __name__ == "__main__":
    unittest.main()
