import os, sqlite3, secrets, hashlib, hmac
from datetime import date
from pathlib import Path
from fastapi import FastAPI, HTTPException, Depends, Header
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
ROOT=Path(__file__).resolve().parents[1]
DB=os.getenv('TRACKER_DB',str(ROOT/'tracker.db'))
app=FastAPI(title='Strength Weights Tracker')
def db():
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); return c
with db() as c:
    c.executescript('''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, login TEXT UNIQUE NOT NULL, password TEXT NOT NULL); CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id INTEGER REFERENCES users(id) ON DELETE CASCADE, expires INTEGER NOT NULL); CREATE TABLE IF NOT EXISTS exercises(id INTEGER PRIMARY KEY,name TEXT UNIQUE NOT NULL); CREATE TABLE IF NOT EXISTS workouts(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),exercise_id INTEGER NOT NULL REFERENCES exercises(id),date TEXT NOT NULL,weight REAL NOT NULL,reps INTEGER NOT NULL,sets INTEGER NOT NULL);''')
    c.executemany('INSERT OR IGNORE INTO exercises(name) VALUES (?)',[(x,) for x in ['Жим лёжа','Приседания','Становая тяга','Жим стоя']])
class Credentials(BaseModel):
    login:str=Field(min_length=3,max_length=50)
    password:str=Field(min_length=8,max_length=128)
class Workout(BaseModel):
    exercise_id:int
    date:date
    weight:float=Field(gt=0,le=1000)
    reps:int=Field(ge=1,le=30)
    sets:int=Field(ge=1,le=30)
def password_hash(p,s): return hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(s),600000).hex()
def user(authorization:str=Header(default='')):
    with db() as c: r=c.execute("SELECT user_id FROM sessions WHERE token=? AND expires>unixepoch()",(authorization.removeprefix('Bearer '),)).fetchone()
    if not r: raise HTTPException(401,'Войдите в аккаунт')
    return r[0]
@app.post('/register')
def register(a:Credentials):
    s=secrets.token_hex(16)
    try:
        with db() as c: c.execute('INSERT INTO users(login,password) VALUES (?,?)',(a.login,s+':'+password_hash(a.password,s)))
    except sqlite3.IntegrityError: raise HTTPException(409,'Логин занят')
    return {'ok':True}
@app.post('/login')
def login(a:Credentials):
    with db() as c:
        r=c.execute('SELECT * FROM users WHERE login=?',(a.login,)).fetchone()
        if not r: raise HTTPException(401,'Неверный логин или пароль')
        s,h=r['password'].split(':')
        if not hmac.compare_digest(h,password_hash(a.password,s)): raise HTTPException(401,'Неверный логин или пароль')
        t=secrets.token_urlsafe(32); c.execute('INSERT INTO sessions VALUES (?,?,unixepoch()+86400)',(t,r['id']))
    return {'token':t}
@app.post('/logout')
def logout(authorization:str=Header(default=''),u:int=Depends(user)):
    with db() as c:c.execute('DELETE FROM sessions WHERE token=? AND user_id=?',(authorization.removeprefix('Bearer '),u))
    return {'ok':True}
@app.get('/exercises')
def exercises(u:int=Depends(user)):
    with db() as c:return [dict(r) for r in c.execute('SELECT * FROM exercises')]
def entries(u,exercise_id=None,day=None):
    sql='SELECT w.*, e.name AS exercise FROM workouts w JOIN exercises e ON e.id=w.exercise_id WHERE user_id=?'; args=[u]
    if exercise_id is not None:sql+=' AND exercise_id=?';args.append(exercise_id)
    if day is not None:sql+=' AND date=?';args.append(str(day))
    with db() as c: rows=[dict(r) for r in c.execute(sql+' ORDER BY date,id',args)]
    for r in rows:r.update(one_rm=round(r['weight']*(1 if r['reps']==1 else 1+r['reps']/30),2),volume=r['weight']*r['reps']*r['sets'])
    return rows
@app.get('/workouts')
def history(exercise_id:int=None,day:date=None,u:int=Depends(user)):return entries(u,exercise_id,day)
@app.post('/workouts')
def add(w:Workout,u:int=Depends(user)):
    with db() as c:
        if not c.execute('SELECT 1 FROM exercises WHERE id=?',(w.exercise_id,)).fetchone():raise HTTPException(404,'Упражнение не найдено')
        i=c.execute('INSERT INTO workouts(user_id,exercise_id,date,weight,reps,sets) VALUES (?,?,?,?,?,?)',(u,w.exercise_id,str(w.date),w.weight,w.reps,w.sets)).lastrowid
    return next(r for r in entries(u) if r['id']==i)
@app.delete('/workouts/{id}')
def delete(id:int,u:int=Depends(user)):
    with db() as c:
        if not c.execute('DELETE FROM workouts WHERE id=? AND user_id=?',(id,u)).rowcount:raise HTTPException(404,'Запись не найдена')
    return {'ok':True}
@app.get('/records')
def records(u:int=Depends(user)):
    out={}
    for r in entries(u):
        if r['one_rm']>out.get(r['exercise'],{}).get('one_rm',0):out[r['exercise']]=r
    return list(out.values())
@app.get('/progress/{exercise_id}')
def progress(exercise_id:int,u:int=Depends(user)):
    rows=entries(u,exercise_id); days={r['date']:r for r in rows}; last=list(days.values())[-2:]; advice='Продолжайте вести дневник.'
    if len(last)==2 and last[0]['weight']==last[1]['weight'] and all(r['sets']>=3 and 8<=r['reps']<=10 for r in last):advice='Можно рассмотреть увеличение веса на 2,5 кг, если техника стабильна и нет боли. Не обязательная рекомендация.'
    return {'rows':rows,'advice':advice,'achievement':len(rows)>=2 and rows[-1]['weight']-rows[0]['weight']>=10}
@app.get('/')
def home():return FileResponse(ROOT/'frontend/index.html')
