from pathlib import Path

import pytest

import pyodide_serial

SITE = Path(__file__).parents[1] / "site"


@pytest.mark.parametrize("name", ["jupyter-lite.json", "jupyter_lite_config.json"])
def test_site_uses_this_version(name):
    wheel = f"/pyodide_serial-{pyodide_serial.__version__}-py3-none-any.whl"
    assert wheel in (SITE / name).read_text()
