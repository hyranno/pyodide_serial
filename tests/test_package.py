import pyodide_serial


def test_version_is_defined():
    assert isinstance(pyodide_serial.__version__, str)
