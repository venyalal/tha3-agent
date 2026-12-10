"""The screen, on the mock model."""

import os

from streamlit.testing.v1 import AppTest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py")


def _app():
    return AppTest.from_file(APP, default_timeout=60).run()


def _run_example():
    app = _app()
    app.button(key="example_portfolio").click().run()
    return app


def _clean(app):
    assert not app.exception and not app.error


def test_loads():
    app = _app()
    _clean(app)
    assert any("promotion planner" in m.value for m in app.markdown)
    assert app.radio(key="mode").value == "Mock"


def test_normal_run():
    app = _run_example()
    _clean(app)
    assert any("Proposed plan" in m.value for m in app.markdown)
    assert len(app.metric) == 4
    assert app.button(key="approve") and app.button(key="reject")


def test_break_it_button():
    app = _run_example()
    app.button(key="break_drop_retailer").click().run()
    _clean(app)
    assert any("no longer available" in t.value for t in app.text)
    assert len(app.table) == 1


def test_no_download_before_approval():
    app = _run_example()
    assert not app.get("download_button")
    app.button(key="approve").click().run()
    _clean(app)
    assert len(app.get("download_button")) == 2
