"""Two native endpoints on the same computer, simulated desktop, no OS input or capture."""
from concurrent.futures import ThreadPoolExecutor
import ctypes as c
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
import os, secrets, socket, struct, subprocess, time
from PIL import Image, ImageDraw
import imageio_ffmpeg

folder = Path(__file__).resolve().parents[1]/'artifacts/ui2/Deskvia-Personal-win-x64'
dll_dir = os.add_dll_directory(str(folder))
engine = c.CDLL(str(folder/'OsmiumEngine.dll'))
ptr, byte, port, word, size = c.c_void_p, c.c_uint8, c.c_uint16, c.c_uint32, c.c_int32
def function(name,*args):
    f=getattr(engine,'Osmium_'+name)
    f.argtypes=args
    f.restype=None if name=='DestroyTransport' else size
    return f
create=function('CreateLanTransport',word,ptr,ptr)
connect=function('ConnectLanTransport',ptr,word,port,size,ptr)
destroy=function('DestroyTransport',ptr)
auth=function('AuthenticateClient',ptr,ptr,ptr,size)
accept=function('WaitClientAuthHost',ptr,ptr,ptr,size,size,ptr)
send=function('TransportSendPacket',ptr,byte,ptr,size)
recv=function('TransportReceivePacket',ptr,ptr,ptr,size,size,ptr)
private=[IPv4Network(s) for s in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')]
ip=next(int(IPv4Address(a)) for a in socket.gethostbyname_ex(socket.gethostname())[2]
        if any(IPv4Address(a) in net for net in private))
def receive(peer,kind):
    buf=c.create_string_buffer(2000)
    got,n=byte(),size()
    for _ in range(8):
        ret=recv(peer,c.byref(got),buf,len(buf),1200,c.byref(n))
        if ret==1 and got.value==kind: return buf.raw[:n.value]
        if ret!=1: raise RuntimeError(('receive',kind,ret))
    raise RuntimeError('unexpected packets')
def exchange(src,dst,kind,body):
    assert send(src,kind,body,len(body))==1
    return receive(dst,kind)
def ff(args,data):
    return subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-v','error',*args,'pipe:1'],
        input=data,stdout=subprocess.PIPE,timeout=8,check=True).stdout
def roundtrip(client,host,seq):
    x=0.25 if seq==1 else 0.75
    move=exchange(client,host,0x31,struct.pack('<BBHff',1,0,1,x,0.5))
    _,_,_,u,v=struct.unpack('<BBHff',move)
    px,py=int(320*u),int(180*v)
    clicked=[]
    for pressed in (1,0):
        data=exchange(client,host,0x32,struct.pack('<BBH',1,pressed,seq))
        clicked.append(struct.unpack('<BBH',data))
    assert clicked==[(1,1,seq),(1,0,seq)]
    keys=[]
    for edge in (1,2):
        data=exchange(client,host,0x47,struct.pack('<IIHHBB',seq,edge,32,68,edge,0))
        keys.append(struct.unpack('<IIHHBB',data))
    assert keys==[(seq,1,32,68,1,0),(seq,2,32,68,2,0)]
    image=Image.new('RGB',(320,180),'#102040')
    draw=ImageDraw.Draw(image)
    draw.rectangle((px-25,py-25,px+25,py+25),fill='#11dc5a')
    draw.text((px-5,py-5),chr(keys[0][3]),fill='white')
    encoded=ff(['-f','rawvideo','-pix_fmt','rgb24','-s','320x180','-i','pipe:0','-frames:v','1',
        '-c:v','libx264','-pix_fmt','yuv420p','-f','h264'],image.tobytes())
    parts=[encoded[i:i+480] for i in range(0,len(encoded),480)]
    header=struct.Struct('<IHHBBHHBBQ')
    received={}
    for i,part in enumerate(parts):
        body=header.pack(seq,i,len(parts),1,1,320,180,0,0,time.time_ns()//1000)+part
        out=exchange(host,client,0x20,body)
        assert header.unpack_from(out)[:3]==(seq,i,len(parts))
        received[i]=out[header.size:]
    data=b''.join(received[i] for i in range(len(parts)))
    assert data==encoded
    decoded=ff(['-f','h264','-i','pipe:0','-frames:v','1','-pix_fmt','rgb24','-f','rawvideo'],data)
    frame=Image.frombytes('RGB',(320,180),decoded)
    assert frame.getpixel((int(320*x)+12,90))[1]>175 and frame.getpixel((int(320*(1-x)),90))[1]<80
    print('PASS',seq,'native mouse + key, synthetic H264 frame',len(parts),'chunks, verified x=',px)
for seq in [1,2]:
    a,b=ptr(),ptr()
    pa,pb=port(),port()
    try:
        assert create(ip,c.byref(a),c.byref(pa)) and create(ip,c.byref(b),c.byref(pb))
        key,tag=secrets.token_bytes(32),secrets.token_bytes(32)
        assert connect(a,ip,pb,1,key) and connect(b,ip,pa,2,key)
        with ThreadPoolExecutor(1) as pool:
            ready=pool.submit(accept,b,tag,None,0,3000,None)
            assert auth(a,tag,None,3000)==1 and ready.result()==1
        print('PASS native session authentication',seq)
        roundtrip(a,b,seq)
    finally:
        if a.value: destroy(a)
        if b.value: destroy(b)
print('PASS explicit fresh transport after teardown')
