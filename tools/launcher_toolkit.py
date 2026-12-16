"""Select the HTTP processing for a single isolated launcher worker.

The original clients bind their Toolkit constants at import time. Keep that
binding local to the job process. Never change it in the threaded HTTP server.
"""
from contextlib import contextmanager


@contextmanager
def selected_toolkit(name, client=None):
    if not name.startswith('mcp-toolkit-'):
        yield
        return
    from exam_bench import mcp_toolkit as toolkit
    from tools.prepare_native_harnesses import descriptor
    doc = descriptor(name)
    if doc.get('probe') != 'toolkit' or name != 'mcp-toolkit-' + doc['version']:
        raise ValueError('Invalid Toolkit descriptor')

    def configure(selected, ws, runtime, run):
        if selected != name:
            raise ValueError('Unexpected Toolkit version')
        harness, config = toolkit.configure(ws, runtime, run, client)
        harness['version'] = doc['version']
        if client == 'codex':
            config = harness.pop('codex_config')
        return harness, config

    previous = toolkit.NAME
    if client:
        from exam_bench import codex, claude
        worker = {'codex': codex, 'claude': claude}[client]
        original = worker.TOOLKIT, worker.configure
        worker.TOOLKIT, worker.configure = name, configure
    toolkit.NAME = name
    try:
        yield
    finally:
        toolkit.NAME = previous
        if client:
            worker.TOOLKIT, worker.configure = original
