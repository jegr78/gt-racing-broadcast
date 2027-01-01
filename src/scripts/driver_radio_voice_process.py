"""Owned long-lived native workers and players with bounded private IPC."""
import json
import os
import queue
import subprocess
import threading

import ai_jobs
import simulation
from driver_radio_process import ProviderError


class Owned:
    def __init__(self,argv,payload,env,events=False,commands=False,error_line=None):
        """*commands* keeps stdin open after *payload* for the lines of send().
        A stderr line containing *error_line* (bytes) makes poll() report a failure."""
        self.proc=None;self.tree=None;self.closed=False;self._errors=None
        self._lines=queue.Queue() if commands else None
        self.failed=threading.Event();self.events=queue.Queue(maxsize=8)
        self.threads=[]
        try:
            self.tree=ai_jobs.WindowsTree()
            flags={'creationflags':0x08000204} if os.name=='nt' else {'start_new_session':True}
            self.proc=subprocess.Popen(simulation.guard_python_argv(argv,env),stdin=subprocess.PIPE,stdout=subprocess.PIPE if events else subprocess.DEVNULL,
                                       stderr=subprocess.PIPE if error_line else subprocess.DEVNULL,env=env,**flags)
            self.tree.attach(self.proc)
            def write():
                try:
                    with self.proc.stdin as out:
                        out.write(payload)
                        while self._lines is not None:
                            out.flush();line=self._lines.get()
                            if line is None:break
                            out.write(line)
                except (OSError,ValueError):self.failed.set()
            thread=threading.Thread(target=write,daemon=True);self.threads.append(thread);thread.start()
            if error_line:
                def errors():
                    try:
                        while line:=self.proc.stderr.readline(4096):
                            if error_line in line:self.failed.set()
                    except (OSError,ValueError):self.failed.set()
                thread=threading.Thread(target=errors,daemon=True);self.threads.append(thread);thread.start()
                self._errors=thread
            if events:
                def read():
                    try:
                        while line:=self.proc.stdout.readline(4097):
                            if len(line)>4096:raise ValueError('Oversized native event')
                            event=json.loads(line)
                            if not isinstance(event,dict):raise ValueError('Invalid native event')
                            self.events.put_nowait(event)
                    except (OSError,ValueError,RecursionError,queue.Full):self.failed.set()
                thread=threading.Thread(target=read,daemon=True);self.threads.append(thread);thread.start()
        except Exception:
            self.close();raise

    def read(self):
        result=[]
        for _ in range(8):
            try:result.append(self.events.get_nowait())
            except queue.Empty:break
        return result

    def send(self,command):
        """Queue one JSON line for the process; never blocks on a process that still starts."""
        self._lines.put(json.dumps(command).encode()+b'\n')

    def feed(self,data):
        """Queue raw bytes for the process; needs *commands*."""
        self._lines.put(data)

    def finish(self):
        """Close stdin after everything queued."""
        self._lines.put(None)

    def poll(self):
        rc=self.proc.poll()
        if rc is not None and self._errors is not None:self._errors.join(1)  # its last line may still be unread
        return 1 if self.failed.is_set() else rc

    def close(self):
        if self.closed:return
        if self.proc is not None:ai_jobs.terminate_tree(self.proc,self.tree)
        elif self.tree is not None:self.tree.close()
        if self._lines is not None:self._lines.put(None)
        for thread in self.threads:thread.join(1)
        if any(thread.is_alive() for thread in self.threads):raise ProviderError('cleanup_failed')
        if self.proc is not None:
            for stream in (self.proc.stdin,self.proc.stdout,self.proc.stderr):
                if stream is not None:stream.close()
        self.closed=True
