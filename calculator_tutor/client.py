"""Bounded private worker client. No sockets, GUI, or shell commands."""
import os
from pathlib import Path
import queue
import subprocess
import threading
import time

from .protocol import MAX_BYTES, decode, encode, response


def allow_child_foreground(pid):
    """Foreground GUI grants only its directly owned worker activation rights."""
    if type(pid) is not int or not 0 < pid < 2**32 - 1:
        return False
    import ctypes
    function = ctypes.windll.user32.AllowSetForegroundWindow
    function.argtypes, function.restype = [ctypes.c_uint32], ctypes.c_int
    return bool(function(pid))


class WorkerClient:
    def __init__(self, worker_python, package_root, journal, allow_input=False,
                 popen=subprocess.Popen, clock=time.monotonic, foreground_grant=allow_child_foreground, start_step=1):
        if type(start_step) is not int or not 1 <= start_step <= 5:
            raise ValueError('INVALID_START_STEP')
        self.worker_python, self.package_root, self.journal = worker_python, package_root, journal
        self.allow_input, self.popen, self.clock = allow_input, popen, clock
        self.process = None
        self.messages = queue.Queue(maxsize=4)
        self.sequence = 0
        self.pending = None
        self.stopping = False
        self.stop_deadline = None
        self.error = False
        self.foreground_grant = foreground_grant
        self.last_foreground_grant = None
        self.start_step = start_step

    def start(self):
        if self.process is not None:
            raise RuntimeError('ALREADY_STARTED')
        command = [str(self.worker_python), '-E', '-s', '-B', '-m', 'calculator_tutor.worker',
                   '--approved-gui', '--calculator-package-root', str(self.package_root),
                   '--journal', str(self.journal), '--start-step', str(self.start_step)]
        if self.allow_input:
            command.append('--approved-demo-input')
        env = os.environ.copy()
        env.update(ANONYMIZED_TELEMETRY='false', DO_NOT_TRACK='1', OTEL_SDK_DISABLED='true')
        env.pop('PYTHONPATH', None)
        env.pop('PYTHONHOME', None)
        self.process = self.popen(command, cwd=Path(__file__).resolve().parents[1], env=env,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        threading.Thread(target=self._read, name='tutor-worker-output', daemon=True).start()

    def _read(self):
        try:
            while True:
                data = self.process.stdout.readline(MAX_BYTES + 1)
                if not data:
                    return
                message = response(decode(data))
                self.messages.put_nowait(message)
        except Exception:
            self.error = True

    def send(self, op, confirmed=False):
        if self.stopping or self.process is None or self.pending is not None:
            raise RuntimeError('WORKER_BUSY_OR_STOPPED')
        self.sequence += 1
        if op == 'show' and self.process.poll() is None:
            # Called synchronously by the user's Show click while our Tk GUI
            # owns foreground. Never ASFW_ANY or permission for another app PID.
            self.last_foreground_grant = self.foreground_grant(self.process.pid)
        message = dict(v=1, id=self.sequence, op=op, confirmed=confirmed)
        self.process.stdin.write(encode(message))
        self.process.stdin.flush()
        self.pending = (self.sequence, self.clock() + (12 if op == 'show' else 3))

    def poll(self):
        results = []
        while True:
            try:
                message = self.messages.get_nowait()
            except queue.Empty:
                break
            if not self.stopping and self.pending and message['id'] == self.pending[0]:
                self.pending = None
                results.append(message)
            elif not self.stopping:
                self.error = True  # Never accept unsolicited/stale results.
        if self.process is not None and not self.stopping:
            if self.error or self.process.poll() is not None or (self.pending and self.clock() > self.pending[1]):
                self.error = True
                self.stop()
        if self.stopping and self.process is not None and self.process.poll() is None:
            if self.clock() >= self.stop_deadline:
                self.process.terminate()  # This client directly owns this worker only.
                self.error = True
        if self.closed and self.process is not None:
            for stream in (self.process.stdin, self.process.stdout):
                if stream is not None and not stream.closed:
                    stream.close()
        return results

    def stop(self):
        if self.stopping:
            return
        self.stopping, self.pending = True, None
        self.stop_deadline = self.clock() + 1.5
        if self.process is not None and self.process.poll() is None:
            try:
                self.sequence += 1
                self.process.stdin.write(encode(dict(v=1, id=self.sequence, op='stop', confirmed=False)))
                self.process.stdin.flush()
            except (OSError, ValueError):
                self.error = True

    @property
    def closed(self):
        return self.process is None or self.process.poll() is not None
