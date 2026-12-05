import time, psutil, os
from app import config
from app.engines import Engine
p = psutil.Process()
def mb(): return round(p.memory_info().rss/1e6)
print('start', mb())
e = Engine(config.load_settings())
t=time.time(); e.warmup(); print('warmup', round(time.time()-t,1), 's', mb(), 'MB')
time.sleep(3); print('idle', mb(), 'MB')
e.close()
