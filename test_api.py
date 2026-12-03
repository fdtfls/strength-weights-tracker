import os,tempfile
os.environ['TRACKER_DB']=tempfile.mktemp(suffix='.db')
from backend.main import app
from fastapi.testclient import TestClient
c=TestClient(app)
def account(n):
 d={'login':n,'password':'test-password'};assert c.post('/register',json=d).status_code==200;return {'Authorization':'Bearer '+c.post('/login',json=d).json()['token']}
a=account('alpha');b=account('beta');assert c.get('/workouts').status_code==401
for day in ['2026-12-01','2026-12-02']:
 r=c.post('/workouts',headers=a,json={'exercise_id':1,'date':day,'weight':60,'reps':8,'sets':3});assert r.status_code==200 and r.json()['one_rm']==76 and r.json()['volume']==1440
assert len(c.get('/workouts',headers=a).json())==2
assert c.get('/workouts',headers=b).json()==[]
assert c.delete('/workouts/1',headers=b).status_code==404
assert '2,5' in c.get('/progress/1',headers=a).json()['advice']
assert c.get('/records',headers=a).json()[0]['one_rm']==76
assert c.get('/workouts?day=2026-12-01',headers=a).json()[0]['date']=='2026-12-01'
assert c.delete('/workouts/1',headers=a).status_code==200
print('API checks passed')
