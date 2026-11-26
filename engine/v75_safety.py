"""Windows media guard: fail closed on unavailable telemetry, own only our child tree.
No GPU work or OS changes on import. The guard is used from V7.4B onward.
"""
from __future__ import annotations
import csv
import ctypes as C
from ctypes import wintypes as W
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

LIMIT=82.0
CADENCE=2.0
# A sleeping laptop GPU may need several seconds to initialize before any work.
# Keep the live polling deadline short; only prelaunch queries get more time.
STARTUP_TIMEOUT=10.0
LIVE_TIMEOUT=1.5
class SafetyStop(RuntimeError):pass


def run_smi(exe,*args,timeout=LIVE_TIMEOUT):
    try:
        p=subprocess.run([str(exe),*args],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=timeout,check=True)
        return p.stdout.strip()
    except (OSError,subprocess.SubprocessError) as e:raise SafetyStop('nvidia-smi telemetry unavailable: '+str(e)) from e


def parse_temperature(text):
    try:
        value=float(text.strip())
        if not math.isfinite(value) or not 0<=value<=120:raise ValueError()
    except (TypeError,ValueError):raise SafetyStop('Invalid GPU temperature reading: '+repr(text))
    if value>=LIMIT:raise SafetyStop(f'THERMAL_STOP: GPU {value:.1f} C reaches {LIMIT:.0f} C limit')
    return value


class Telemetry:
    def __init__(self):
        self.exe=shutil.which('nvidia-smi')
        if not self.exe:raise SafetyStop('nvidia-smi not found; no media render started')
        listing=run_smi(self.exe,'--query-gpu=index,uuid,name','--format=csv,noheader,nounits',timeout=STARTUP_TIMEOUT)
        rows=[tuple(x.strip() for x in row) for row in csv.reader(listing.splitlines())]
        match=[r for r in rows if len(r)==3 and 'RTX 4060' in r[2]]
        if len(match)!=1:raise SafetyStop('Cannot identify exactly one RTX 4060; no media render started')
        self.index,self.uuid,self.name=match[0]
        if not self.uuid.startswith('GPU-'):raise SafetyStop('GPU UUID unavailable')
    def temperature(self,*,timeout=LIVE_TIMEOUT):
        return parse_temperature(run_smi(self.exe,'-i',self.uuid,'--query-gpu=temperature.gpu','--format=csv,noheader,nounits',timeout=timeout))
    def check_idle(self):
        # Only compute contexts on this GPU. Do not close unrelated processes.
        output=run_smi(self.exe,'-i',self.uuid,'--query-compute-apps=pid,process_name','--format=csv,noheader,nounits',timeout=STARTUP_TIMEOUT)
        if output.strip() and output.strip().lower() not in ('no running processes found','no running processes found.'):
            raise SafetyStop('GPU compute contexts active or unverified. Close other generation jobs yourself; no process was killed.')
    def preflight(self):
        self.check_idle();return self.temperature(timeout=STARTUP_TIMEOUT)


# Win32 structures are declared with pointer-sized types, not 32-bit handle assumptions.
class IO_COUNTERS(C.Structure):
    _fields_=[(x,C.c_uint64) for x in ('ReadOperationCount','WriteOperationCount','OtherOperationCount','ReadTransferCount','WriteTransferCount','OtherTransferCount')]
class BASIC_LIMIT(C.Structure):
    _fields_=[('PerProcessUserTimeLimit',C.c_int64),('PerJobUserTimeLimit',C.c_int64),('LimitFlags',W.DWORD),('MinimumWorkingSetSize',C.c_size_t),('MaximumWorkingSetSize',C.c_size_t),('ActiveProcessLimit',W.DWORD),('Affinity',C.c_size_t),('PriorityClass',W.DWORD),('SchedulingClass',W.DWORD)]
class EXTENDED_LIMIT(C.Structure):
    _fields_=[('BasicLimitInformation',BASIC_LIMIT),('IoInfo',IO_COUNTERS),('ProcessMemoryLimit',C.c_size_t),('JobMemoryLimit',C.c_size_t),('PeakProcessMemoryUsed',C.c_size_t),('PeakJobMemoryUsed',C.c_size_t)]
class STARTUPINFO(C.Structure):
    _fields_=[('cb',W.DWORD),('lpReserved',W.LPWSTR),('lpDesktop',W.LPWSTR),('lpTitle',W.LPWSTR),('dwX',W.DWORD),('dwY',W.DWORD),('dwXSize',W.DWORD),('dwYSize',W.DWORD),('dwXCountChars',W.DWORD),('dwYCountChars',W.DWORD),('dwFillAttribute',W.DWORD),('dwFlags',W.DWORD),('wShowWindow',W.WORD),('cbReserved2',W.WORD),('lpReserved2',C.c_void_p),('hStdInput',W.HANDLE),('hStdOutput',W.HANDLE),('hStdError',W.HANDLE)]
class PROCESS_INFORMATION(C.Structure):
    _fields_=[('hProcess',W.HANDLE),('hThread',W.HANDLE),('dwProcessId',W.DWORD),('dwThreadId',W.DWORD)]


def winapi():
    if os.name!='nt':raise SafetyStop('Windows Job Object required for media mode')
    k=C.WinDLL('kernel32',use_last_error=True)
    sigs={
        'CreateJobObjectW':([C.c_void_p,W.LPCWSTR],W.HANDLE),
        'SetInformationJobObject':([W.HANDLE,C.c_int,C.c_void_p,W.DWORD],W.BOOL),
        'AssignProcessToJobObject':([W.HANDLE,W.HANDLE],W.BOOL),
        'CreateProcessW':([W.LPCWSTR,W.LPWSTR,C.c_void_p,C.c_void_p,W.BOOL,W.DWORD,C.c_void_p,W.LPCWSTR,C.POINTER(STARTUPINFO),C.POINTER(PROCESS_INFORMATION)],W.BOOL),
        'ResumeThread':([W.HANDLE],W.DWORD),
        'TerminateJobObject':([W.HANDLE,W.UINT],W.BOOL),
        'TerminateProcess':([W.HANDLE,W.UINT],W.BOOL),
        'WaitForSingleObject':([W.HANDLE,W.DWORD],W.DWORD),
        'GetExitCodeProcess':([W.HANDLE,C.POINTER(W.DWORD)],W.BOOL),
        'CloseHandle':([W.HANDLE],W.BOOL),
        'OpenProcess':([W.DWORD,W.BOOL,W.DWORD],W.HANDLE),
        'IsProcessInJob':([W.HANDLE,W.HANDLE,C.POINTER(W.BOOL)],W.BOOL),
        'GetCurrentProcess':([],W.HANDLE),
    }
    for name,(args,res) in sigs.items():
        fn=getattr(k,name);fn.argtypes=args;fn.restype=res
    return k


def must(ok,operation):
    if not ok:raise SafetyStop(f'{operation} failed (Win32 {C.get_last_error()}); no unowned child work allowed')


class OwnedJob:
    """Assign suspended primary process to kill-on-close job before any Python executes."""
    def __init__(self,cmd,cwd):
        self.k=winapi();self.job=self.k.CreateJobObjectW(None,None);self.pi=PROCESS_INFORMATION();self.closed=False
        must(self.job,'CreateJobObjectW')
        try:
            info=EXTENDED_LIMIT();info.BasicLimitInformation.LimitFlags=0x2000 # KILL_ON_JOB_CLOSE, no breakaway
            must(self.k.SetInformationJobObject(self.job,9,C.byref(info),C.sizeof(info)),'SetInformationJobObject')
            si=STARTUPINFO();si.cb=C.sizeof(si)
            args=C.create_unicode_buffer(subprocess.list2cmdline([str(x) for x in cmd]))
            must(self.k.CreateProcessW(str(cmd[0]),args,None,None,False,0x00000004|0x00000200,None,str(cwd),C.byref(si),C.byref(self.pi)),'CreateProcessW suspended')
            must(self.k.AssignProcessToJobObject(self.job,self.pi.hProcess),'AssignProcessToJobObject')
            must(self.k.ResumeThread(self.pi.hThread)!=0xffffffff,'ResumeThread')
        except BaseException:
            if self.pi.hProcess:
                self.k.TerminateProcess(self.pi.hProcess,3);self.k.WaitForSingleObject(self.pi.hProcess,5000)
            self.close();raise
    def wait(self,ms):
        result=self.k.WaitForSingleObject(self.pi.hProcess,ms)
        if result==258:return None
        must(result==0,'WaitForSingleObject');code=W.DWORD();must(self.k.GetExitCodeProcess(self.pi.hProcess,C.byref(code)),'GetExitCodeProcess');return int(code.value)
    def terminate(self,code):
        must(self.k.TerminateJobObject(self.job,code),'TerminateJobObject');self.wait(5000)
    def close(self):
        if self.closed:return
        self.closed=True
        if self.job:self.k.CloseHandle(self.job) # terminates all remaining owned descendants
        for h in (self.pi.hThread,self.pi.hProcess):
            if h:self.k.CloseHandle(h)
    def __enter__(self):return self
    def __exit__(self,*args):self.close()


def require_owned_worker():
    k=winapi();inside=W.BOOL();must(k.IsProcessInJob(k.GetCurrentProcess(),None,C.byref(inside)),'IsProcessInJob')
    if not inside.value or os.environ.get('V74_OWNED_WORKER')!='1':raise SafetyStop('Media worker must be launched by the guarded entry point')


def monitor(job,telemetry,cadence=CADENCE,clock=time.monotonic):
    next_check=clock()+cadence
    try:
        while True:
            code=job.wait(200)
            if code is not None:return code
            if clock()>=next_check:
                telemetry.temperature();next_check=clock()+cadence
    except KeyboardInterrupt:
        job.terminate(130);return 130
    except SafetyStop:
        job.terminate(3);raise


def guarded_run(cmd,root):
    telemetry=Telemetry();temp=telemetry.preflight()
    print(f'GPU preflight: {telemetry.name}, {temp:.1f} C; limit {LIMIT:.0f} C',flush=True)
    old=os.environ.get('V74_OWNED_WORKER');os.environ['V74_OWNED_WORKER']='1'
    try:
        with OwnedJob(cmd,root) as job:return monitor(job,telemetry)
    finally:
        if old is None:os.environ.pop('V74_OWNED_WORKER',None)
        else:os.environ['V74_OWNED_WORKER']=old


def self_test():
    """Actual Windows job membership/termination check with harmless sleeping child."""
    if os.name!='nt':raise SafetyStop('Windows ownership self-test must run on Windows')
    with tempfile.TemporaryDirectory() as tmp:
        marker=Path(tmp)/'pid.txt';cmd=[sys.executable,'-c',"import pathlib,subprocess,sys,time; p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']);f=pathlib.Path(sys.argv[1]);q=f.with_suffix('.tmp');q.write_text(str(p.pid));q.replace(f);time.sleep(60)",str(marker)]
        with OwnedJob(cmd,tmp) as job:
            deadline=time.monotonic()+8
            while not marker.exists() and time.monotonic()<deadline:time.sleep(.1)
            if not marker.exists():raise SafetyStop('Grandchild did not start in self-test')
            pid=int(marker.read_text());h=job.k.OpenProcess(0x100000|0x1000,False,pid);must(h,'OpenProcess owned test grandchild')
            try:
                inside=W.BOOL();must(job.k.IsProcessInJob(h,job.job,C.byref(inside)),'IsProcessInJob grandchild')
                if not inside.value:raise SafetyStop('Grandchild escaped job')
                job.terminate(3);must(job.k.WaitForSingleObject(h,5000)==0,'Wait for owned grandchild termination')
            finally:job.k.CloseHandle(h)
    t=Telemetry();temp=t.preflight();print(f'PASS: Job ownership and descendant termination; GPU {temp:.1f} C, preflight passed.')


if __name__=='__main__':
    try:
        if sys.argv[1:]!=['--self-test']:raise SafetyStop('Use --self-test')
        self_test()
    except (SafetyStop,OSError,ValueError) as e:print(e,file=sys.stderr);sys.exit(3)
