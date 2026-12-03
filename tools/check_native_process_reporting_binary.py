"""Stock 580.178.04 process/accounting oracle, instruction emulation only.

Reuses the repository's constructed GV100/heap fixture. OS process identities,
namespace visibility, locks, memory pages and MMIO replies are fixture inputs.
No NVIDIA library/module is loaded and no real device is accessed.
"""
from pathlib import Path
import sys, struct, json
root=Path(__file__).resolve().parents[1]
base=root/'target/rmapi/process-reporting'
base.mkdir(parents=True, exist_ok=True)
sys.path.insert(0,str(root/'tools'))
import check_rmapi_memory_binary as m
r=m.R; e=r.E
r.TRANSCRIPT=root/'reports/original-mmiotrace-b3-first/b3-bar0.txt'

who={'pid':4242,'init_ns':1,'hidden':set()}
for name in ['os_get_current_process','os_get_pid_info','os_find_ns_pid','os_is_init_ns']:
 e.cpu.hook_del(r.HOOKS.pop(name));e.handlers.pop(name)
def find_pid(a):
 pid=a[0]-0x100000000
 if pid in who['hidden']: e.wd(a[1],0); return 0x57
 e.wd(a[1],pid if who['init_ns'] else pid-4200)
 return 0
for name,fn in {
 'os_get_current_process':lambda a:who['pid'],
 'os_get_pid_info':lambda a:0x100000000+who['pid'],
 'os_find_ns_pid':find_pid,
 'os_is_init_ns':lambda a:who['init_ns'],
}.items():r.HOOKS[name]=e.install(name,fn)
case=r.GpuSequence('issue354-stock-process-validation')
case.initialized(1)
assert case.alloc(0,0,0,0)==(0,m.CLIENT)
assert case.alloc(m.CLIENT,m.CLIENT,0,0x80,params=r.device_params(share=m.CLIENT,mode=2))==(0,m.DEVICE)
assert case.alloc(m.CLIENT,m.DEVICE,0,0x2080,params=bytes(4))==(0,m.SUBDEVICE)

vectors=[]
for name,cmd,payload in [
 ('pids_0',0x2080018d,struct.pack('<III',0,0x2080,0)+bytes(3800)),
 ('pids_2',0x2080018d,struct.pack('<III',2,0x2080,0)+bytes(3800)),
 *[('pid_info_'+str(pid),0x2080018e,struct.pack('<III',1,0,pid)+bytes(14396)) for pid in (4242,9999,0)],
 ('gpu_id',0x20800142,bytes(4)),
]:
 st,out=case.control(m.CLIENT,m.SUBDEVICE,cmd,params=payload)
 vectors.append([name,format(cmd,'x'),payload.hex(),str(st),out.hex()])
(base/'original-process-vectors.tsv').write_text('\n'.join('\t'.join(v) for v in vectors)+'\n')

results=[]
def record(name,actual,expected):
 result={'name':name,'actual':actual,'expected':expected,'passed':actual==expected}
 results.append(result);print(json.dumps(result),flush=True)
 (base/'original-process-validation.json').write_text(json.dumps({'reference_sha256':r.DIGEST,'tests':results},indent=2)+'\n')
 assert actual==expected,name

def pids(typ=0,klass=0x2080):
 b=bytearray(3812);struct.pack_into('<II',b,0,typ,klass)
 st,out=case.control(m.CLIENT,m.SUBDEVICE,0x2080018d,params=bytes(b))
 count=struct.unpack_from('<I',out,8)[0];assert count<=950
 return [st,[struct.unpack_from('<I',out,12+4*i)[0] for i in range(count)]]

def info(pid,index=0,count=1):
 b=bytearray(14408);struct.pack_into('<I',b,0,count);struct.pack_into('<II',b,8,pid,index)
 st,out=case.control(m.CLIENT,m.SUBDEVICE,0x2080018e,params=bytes(b))
 return [st,struct.unpack_from('<I',out,16)[0],list(struct.unpack_from('<QQQ',out,24))]

record('live subdevice',pids(),[0,[4242]])
record('invalid id type',pids(2),[31,[]])
record('live PID no allocation',info(4242),[0,0,[0,0,0]])
record('nonzero missing PID',info(9999),[0,0,[0,0,0]])
record('zero PID',info(0),[0,31,[0,0,0]])
record('unknown info index',info(4242,1),[0,31,[0,0,0]])
for count in [0,201,0xffffffff]:record('invalid count '+str(count),info(4242,count=count)[0],31)
# A second client of the same process must not duplicate the PID.
rc,dup=case.alloc(0,0,0,0,file=1);assert rc==0
rc,dev=case.alloc(dup,dup,0,0x80,params=r.device_params(share=dup,mode=2),file=1);assert rc==0
rc,sub=case.alloc(dup,dev,0,0x2080,params=bytes(4),file=1);assert rc==0
record('duplicate client PID',pids(),[0,[4242]])
who['pid']=4343
rc,other=case.alloc(0,0,0,0,file=2);assert rc==0
rc,dev2=case.alloc(other,other,0,0x80,params=r.device_params(share=other,mode=2),file=2);assert rc==0
rc,sub2=case.alloc(other,dev2,0,0x2080,params=bytes(4),file=2);assert rc==0
who['pid']=4242
record('two distinct PIDs',pids(),[0,[4242,4343]])
record('duplicate client free',case.free(dup,0,dup,file=1),0)
record('same PID remains after one client closes',pids(),[0,[4242,4343]])
who['init_ns']=0
record('namespace translated PIDs',pids(),[0,[42,143]])
who['hidden'].add(4343)
record('hidden PID omitted',pids(),[0,[42]])
who['hidden'].clear();who['init_ns']=1
# Free as the owning process; reset caller before querying the original client.
who['pid']=4343
record('other process free',case.free(other,0,other,file=2),0)
who['pid']=4242
record('closed process removed',pids(),[0,[4242]])
who['pid']=4444
rc,early=case.alloc(0,0,0,0,file=3);assert rc==0
who['pid']=4545
rc,late=case.alloc(0,0,0,0,file=4);assert rc==0
for client,file,pid in [(late,4,4545),(early,3,4444)]:
 who['pid']=pid
 rc,dev=case.alloc(client,client,0,0x80,params=r.device_params(share=client,mode=2),file=file);assert rc==0
 rc,sub=case.alloc(client,dev,0,0x2080,params=bytes(4),file=file);assert rc==0
who['pid']=4242
record('client order despite reversed resource allocation',pids(),[0,[4242,4444,4545]])

print('Process lifecycle checks complete; beginning memory fixture',flush=True)
case=m.MemorySequence('issue354-stock-memory-validation')
rc,mem=case.memory(0x40,size=0x200000)
record('video allocation status',rc,0)
record('2 MiB private memory',info(4242),[0,0,[0x200000,0,0]])
# Same-client alias: both handles refer to the same memory descriptor.
request=struct.pack('<IIIIIII',m.CLIENT,m.DEVICE,0,m.CLIENT,mem,0,0xdddddddd)
outer,reply=case.raw('D',0x34,request)
record('duplicate escape status',outer,0)
record('duplicate resource status',struct.unpack_from('<I',reply,24)[0],0)
alias=struct.unpack_from('<I',reply,8)[0]
record('owned and duplicated shared memory',info(4242),[0,0,[0,0x200000,0x200000]])
record('duplicate free status',case.free(m.CLIENT,0,alias),0)
record('private memory after duplicate free',info(4242),[0,0,[0x200000,0,0]])
record('video free status',case.free(m.CLIENT,0,mem),0)
record('zero memory after free',info(4242),[0,0,[0,0,0]])
(base/'original-process-validation.transcript').write_text('\n'.join(case.lines)+'\n')
print('All',len(results),'oracle assertions passed. Emulated stock code only.',flush=True)
