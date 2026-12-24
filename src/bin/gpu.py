"""Read-only NVML samples. Driver timestamps are unavailable for these point queries."""
import ctypes as c
from pathlib import Path
import time

class Memory(c.Structure):
    _fields_=[(k,c.c_ulonglong) for k in ('total','free','used')]
class Util(c.Structure):
    _fields_=[(k,c.c_uint) for k in ('gpu','memory')]
class Process(c.Structure):
    _fields_=[('pid',c.c_uint),('used',c.c_ulonglong),('gpu_instance',c.c_uint),('compute_instance',c.c_uint)]

class Device:
    def __init__(self):
        self.lib=c.CDLL('libnvidia-ml.so.1')
        self.handle=c.c_void_p()
        assert self.lib.nvmlInit_v2()==0 and self.lib.nvmlDeviceGetHandleByIndex_v2(0,c.byref(self.handle))==0
    def call(self,name,*args):
        status=getattr(self.lib,'nvmlDeviceGet'+name)(self.handle,*args)
        if status:raise RuntimeError((name,status))
    def value(self,name,*args,typ=c.c_uint):
        out=typ()
        self.call(name,*args,c.byref(out))
        return out.value
    def processes(self,type_name):
        processes=(Process*128)()
        size=c.c_uint(len(processes))
        self.call(type_name+'RunningProcesses_v3',c.byref(size),processes)
        return {p.pid:p.used for p in processes[:size.value]}
    def stock(self):
        values={n:self.value(n) for n in ['PowerManagementLimit','PowerManagementDefaultLimit','GpcClkVfOffset','MemClkVfOffset']}
        if values['PowerManagementLimit']!=values['PowerManagementDefaultLimit']:raise RuntimeError('Power limit differs from the driver default')
        if values['GpcClkVfOffset'] or values['MemClkVfOffset']:raise RuntimeError('GPU offsets differ from zero')
        return values
    def sample(self):
        t=time.monotonic_ns()
        mem=Memory();self.call('MemoryInfo',c.byref(mem))
        util=Util();self.call('UtilizationRates',c.byref(util))
        return dict(t_ns=t,utc_ns=time.time_ns(),used_B=mem.used,free_B=mem.free,util_pct=util.gpu,mem_util_pct=util.memory,
            energy_mJ=self.value('TotalEnergyConsumption',typ=c.c_ulonglong),power_mW=self.value('PowerUsage'),
            temperature_C=self.value('Temperature',0),graphics_MHz=self.value('ClockInfo',0),memory_MHz=self.value('ClockInfo',2),
            pcie_gen=self.value('CurrPcieLinkGeneration'),pcie_width=self.value('CurrPcieLinkWidth'),
            compute=self.processes('Compute'),graphics=self.processes('Graphics'))
