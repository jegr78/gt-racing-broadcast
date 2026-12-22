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
    def __init__(self,argv,payload,env,events=False,hold=False,error_line=None):
        """*hold* keeps stdin open after *payload* so release() can send one line later.
        A stderr line containing *error_line* (bytes) makes poll() report a failure."""
        self.proc=None;self.tree=None;self.closed=False;self._writer=None;self._errors=None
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
                    if hold:self.proc.stdin.write(payload);self.proc.stdin.flush()
                    else:
                        with self.proc.stdin as out:out.write(payload)
                except OSError:self.failed.set()
            thread=threading.Thread(target=write,daemon=True);self.threads.append(thread);thread.start()
            self._writer=thread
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

    def release(self):
        """Open a held capture's answer window (#1095): one line, then stdin closes."""
        if self._writer is not None:self._writer.join(1)
        try:self.proc.stdin.write(b'go\n');self.proc.stdin.close()
        except (OSError,ValueError):self.failed.set()

    def poll(self):
        rc=self.proc.poll()
        if rc is not None and self._errors is not None:self._errors.join(1)  # its last line may still be unread
        return 1 if self.failed.is_set() else rc

    def close(self):
        if self.closed:return
        if self.proc is not None:ai_jobs.terminate_tree(self.proc,self.tree)
        elif self.tree is not None:self.tree.close()
        for thread in self.threads:thread.join(1)
        if any(thread.is_alive() for thread in self.threads):raise ProviderError('cleanup_failed')
        if self.proc is not None:
            for stream in (self.proc.stdin,self.proc.stdout,self.proc.stderr):
                if stream is not None:stream.close()
        self.closed=True
