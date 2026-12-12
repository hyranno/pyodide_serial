# Installed as etc/ipython/startup/50-pyodide-serial.py, which IPython runs when it starts,
# so that the notebooks of a JupyterLite site need no extra line. No effect outside Pyodide.
__import__("pyodide_serial").activate()
