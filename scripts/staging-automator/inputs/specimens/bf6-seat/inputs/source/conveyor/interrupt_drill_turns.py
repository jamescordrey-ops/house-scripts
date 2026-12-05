"""Finish the deliberate kill drill by interrupting only its detached turns.
Does not stop the shared daemon or any other work. Not a conveyor operation.
"""
import json
import sys
from pathlib import Path
sys.path.insert(0, '/tmp')
import pilot_launch
program = r'''
import glob,json,os,socket,time
sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
sock.settimeout(10)
sock.connect('/home/bazzite/.codex/app-server-control/app-server-control.sock')
import base64,hashlib,struct
key=base64.b64encode(os.urandom(16)).decode()
sock.sendall(('GET / HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: '+key+'\r\nSec-WebSocket-Version: 13\r\n\r\n').encode())
header=b''
while not header.endswith(b'\r\n\r\n'):
 data=sock.recv(1)
 if not data: raise RuntimeError('daemon did not accept WebSocket handshake')
 header+=data
if b' 101 ' not in header.split(b'\r\n')[0]: raise RuntimeError('daemon WebSocket handshake rejected')
def exact(n):
 data=b''
 while len(data)<n:
  chunk=sock.recv(n-len(data))
  if not chunk: raise RuntimeError('closed WebSocket')
  data+=chunk
 return data
class WebSocket:
 def write(self,data):
  data=data.rstrip(b'\n'); mask=os.urandom(4); n=len(data)
  head=bytes([129,128|n]) if n<126 else bytes([129,254])+struct.pack('!H',n)
  sock.sendall(head+mask+bytes(b^mask[i%4] for i,b in enumerate(data)))
 def readline(self):
  head=exact(2);n=head[1]&127
  if n==126:n=struct.unpack('!H',exact(2))[0]
  elif n==127:n=struct.unpack('!Q',exact(8))[0]
  if head[0]&15==8: raise RuntimeError('WebSocket closed')
  return exact(n)
f=WebSocket()
def rpc(i,method,params):
 f.write((json.dumps({'id':i,'method':method,'params':params})+'\n').encode())
 while True:
  raw=f.readline()
  if not raw: raise RuntimeError('daemon closed RPC stream')
  r=json.loads(raw)
  if r.get('id')==i:
   return {'ok':'error' not in r, 'error':r.get('error')}
rpc(1,'initialize',{'clientInfo':{'name':'windmill_disposable_drill','version':'1'},'capabilities':{'experimentalApi':True}})
f.write(b'{"method":"initialized"}\n')
out=[]
for idx,name in enumerate(['drill-kill','drill-kill3'],2):
 for p in glob.glob('/home/bazzite/.codex/sessions/2026/11/14/*.jsonl'):
  with open(p) as stream:
   first=json.loads(stream.readline())
   if first.get('payload',{}).get('cwd')!='/home/bazzite/windmill-generalize/drills/'+name:
    continue
   thread=first['payload']['id']
   turn=None
   for line in stream:
    rec=json.loads(line);payload=rec.get('payload',{})
    turn=payload.get('turn_id') or payload.get('internal_chat_message_metadata_passthrough',{}).get('turn_id') or turn
   out.append({'package_id':name,'thread_id':thread,'turn_id':turn,'ts':time.time(),
               'interrupt':rpc(idx,'turn/interrupt',{'threadId':thread,'turnId':turn})})
print(json.dumps({'interruptions':out}))
'''
r = pilot_launch.hh_run(program)
Path('/pilot/conveyor/drill-turn-interruptions.json').write_text(json.dumps(r, indent=2))
print(json.dumps(r))
