# Installed to /etc/ipython/ by Pyodide (the wheel's .data/data), where IPython reads it at
# kernel start. This activates the prototype without any line in the user's notebook.
c.InteractiveShellApp.exec_lines.append(  # noqa: F821
    "import webserial_proto as _webserial_proto; _webserial_proto.activate(); del _webserial_proto"
)
