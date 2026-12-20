"""Independent media at /samsusam: SQLite, editorial workflow and opt-in analytics."""
import base64, hashlib, hmac, html, json, os, re, secrets, sqlite3, time, uuid
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

ROOT=Path(__file__).parent
BASE='/samsusam'
RUBRICS=['Место','Маршрут','Лайфхак','Разбор']
CRITERIA=['Факты подтверждены источниками с датой проверки','Адреса, цены и условия не придуманы ИИ','Личные наблюдения отделены от кабинетной проверки','Маршрут и ограничения понятны, частных данных нет','Текст отредактирован, участие ИИ и права обозначены']
SEEDS=json.loads((ROOT/'posts.json').read_text())
UUID=re.compile(r'^[a-f0-9-]{36}$')
CONTACT=re.compile(r'[\w.+-]+@[\w.-]+\.[a-z]{2,}|(?:\+7|8)[\s()-]*\d[\d\s()-]{8,}\d',re.I)

def stamp():return datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
def enc(obj):return json.dumps(obj,ensure_ascii=False,separators=(',',':'))
def fail(message,status=400):raise HTTPException(status,detail=message)
def draft_errors(d):
 errors=[]
 for key,label,limit in [('title','Заголовок',150),('input','Фактура и источники',8000),('prompt','Запрос ИИ',8000),('answer','Текст материала',14000),('check','Ограничения и проверка',3000)]:
  if not d.get(key,'').strip():errors.append('Заполните: '+label)
  elif len(d[key])>limit:errors.append(label+': превышен объём')
 if d.get('rubric') not in RUBRICS:errors.append('Выберите рубрику')
 urls=set(re.findall(r'https://[^\s]+',d.get('input','')))
 if len(urls)<2:errors.append('В фактуре нужны две разные HTTPS-ссылки на источники')
 if not re.fullmatch(r'https://[^\s]+',d.get('sourceUrl','')):errors.append('Укажите основной HTTPS-источник')
 text=' '.join(d.get(k,'') for k in ['title','summary','input','prompt','answer','check'])
 if CONTACT.search(text):errors.append('Удалите частные контакты из публичного текста')
 if '<script' in text or 'javascript:' in text:errors.append('Недопустимый фрагмент кода')
 return errors

def metric_summary(rows):
 readers={r['session']+':'+r['post_id'] for r in rows if r['kind']=='read'}
 def pairs(kind):return {r['session']+':'+r['post_id'] for r in rows if r['kind']==kind}&readers
 copies=len(pairs('copy'));engaged=len(pairs('engaged'))
 return {'visitors':len({r['visitor'] for r in rows}),'sessions':len({r['session'] for r in rows}),'pageviews':sum(r['kind']=='pageview' for r in rows),'reads':len(readers),'engaged':engaged,'copies':copies,'helpful':len(pairs('helpful')),'copyRate':round(copies/len(readers)*100,1) if readers else None,'engagedRate':round(engaged/len(readers)*100,1) if readers else None}

def create_app(db_path=None,editor_password=None,bootstrap_path=None):
 app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
 password=editor_password if editor_password is not None else (os.environ.get('SAM_EDITOR_PASSWORD') or os.environ.get('MEDIA_EDITOR_PASSWORD',''))
 db_path=Path(db_path or os.environ.get('SAM_DB_PATH','/data/samsusam/media.sqlite3'))
 db_path.parent.mkdir(parents=True,exist_ok=True)
 @contextmanager
 def db():
  con=sqlite3.connect(db_path,timeout=15);con.row_factory=sqlite3.Row;con.execute('PRAGMA busy_timeout=15000')
  try:
   with con:yield con
  finally:con.close()
 def import_snapshot(c,raw):
  bundle=json.loads(raw);source=bundle.get('editor',bundle)
  if c.execute('SELECT COUNT(*) FROM cards').fetchone()[0]:raise RuntimeError('Media import requires an empty database')
  for card in source.get('cards',[]):
   fields=['id','task','rubric','hash','status','version','approved_version','data','evidence','checks','note','attempts','created_at','updated_at']
   c.execute('INSERT INTO cards('+','.join(fields)+') VALUES ('+','.join('?'*len(fields))+')',[card.get(k) for k in fields])
   if card['status']=='published':
    published=next((x for x in source.get('journal',[]) if x['card_id']==card['id'] and x['action']=='published'),{})
    c.execute('INSERT INTO publications(id,card_id,version,data,at) VALUES (?,?,?,?,?)',('post-'+card['id'],card['id'],card['version'],card['data'],published.get('at',card['updated_at'])))
  for j in source.get('journal',[]):c.execute('INSERT INTO journal(id,card_id,action,detail,at) VALUES (?,?,?,?,?)',[j[k] for k in ['id','card_id','action','detail','at']])
  c.execute('INSERT INTO settings(key,value) VALUES (?,?)',('legacy_events',enc(source.get('events',[]))))
  for kind,report in bundle.get('analytics',{}).items():
   if kind in ['audience','test']:c.execute('INSERT INTO settings(key,value) VALUES (?,?)',('archive_'+kind,enc(report)))
  c.execute('INSERT INTO settings(key,value) VALUES (?,?)',('bootstrap',enc({'sha256':hashlib.sha256(raw).hexdigest(),'at':stamp()})))
 with db() as c:
  c.execute('PRAGMA journal_mode=WAL');c.executescript((ROOT/'schema.sql').read_text())
  bootstrap=Path(bootstrap_path or os.environ.get('SAM_IMPORT_PATH',str(ROOT/'pilot.json')))
  if bootstrap.is_file() and not c.execute("SELECT 1 FROM settings WHERE key='bootstrap'").fetchone():
   raw=bootstrap.read_bytes()
   if len(raw)>5_000_000:raise RuntimeError('Media import too large')
   import_snapshot(c,raw)
 def signed(req):
  if len(password)<16:return False
  token=req.cookies.get('sam_editor','')
  try:
   payload,sig=token.split('.');expected=hmac.new(password.encode(),('samsusam:'+payload).encode(),hashlib.sha256).hexdigest()
   return hmac.compare_digest(sig,expected) and int(payload.split('-')[0])>time.time()
  except (ValueError,TypeError):return False
 def owner(req):
  if not signed(req):fail('Нужен вход в редакцию',403)
 def origin(req):
  allowed={str(req.base_url).rstrip('/').removesuffix(BASE),os.environ.get('SAM_PUBLIC_ORIGIN','https://smartpet-care-service.ru').rstrip('/')}
  # ASGI root_path is part of base_url; host remains authoritative.
  allowed.add(req.url.scheme+'://'+req.url.netloc)
  if req.headers.get('origin') not in allowed:fail('Запрос с другой площадки отклонён',403)
 async def body(req,limit=75000):
  if int(req.headers.get('content-length','0'))>limit:fail('Слишком большой запрос',413)
  raw=await req.body()
  if len(raw)>limit:fail('Слишком большой запрос',413)
  try:b=json.loads(raw)
  except (ValueError,UnicodeDecodeError):fail('Ожидается JSON')
  if not isinstance(b,dict):fail('Ожидается объект JSON')
  return b
 def log(c,card,action,detail):c.execute('INSERT INTO journal(id,card_id,action,detail,at) VALUES (?,?,?,?,?)',(str(uuid.uuid4()),card,action,enc(detail) if not isinstance(detail,str) else detail,stamp()))
 def setting(c,key,default=None):
  r=c.execute('SELECT value FROM settings WHERE key=?',(key,)).fetchone();return json.loads(r[0]) if r else default
 def exists(c,id):return any(p['id']==id for p in SEEDS) or c.execute('SELECT id FROM publications WHERE id=?',(id,)).fetchone()
 @app.exception_handler(HTTPException)
 async def handled(req,e):return JSONResponse({'error':str(e.detail)},status_code=e.status_code,headers={'Cache-Control':'no-store'})
 @app.middleware('http')
 async def headers(req,call_next):
  try:r=await call_next(req)
  except sqlite3.Error:
   r=JSONResponse({'error':'Операция не подтверждена. Обновите редакцию и проверьте состояние и ленту перед повтором.'},status_code=503)
  r.headers['X-Content-Type-Options']='nosniff';r.headers['Referrer-Policy']='strict-origin-when-cross-origin'
  if req.url.path.startswith(BASE+'/api') or req.url.path.endswith(('/editor','/login')):r.headers['Cache-Control']='no-store'
  return r
 attempts=defaultdict(list)
 @app.get('/import')
 async def import_page(req:Request):
  owner(req)
  return HTMLResponse('<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Перенос редакции</title><style>body{background:#16171B;color:#E4E4E4;font:18px Arial;max-width:900px;margin:40px auto;padding:24px}textarea{width:100%;height:300px;box-sizing:border-box}button{padding:16px;background:#008EDB;border:0;margin-top:16px;font:inherit}</style><h1>Перенос редакции</h1><p>Импорт исходного экспорта разрешён только в пустую редакцию. Статистика прежнего адреса сохраняется отдельным архивом.</p><form method="post"><label for="snapshot">Экспорт JSON</label><textarea id="snapshot" name="snapshot" required></textarea><button>Импортировать сохранённые записи</button></form></html>',headers={'Cache-Control':'no-store'})
 @app.post('/import')
 async def import_records(req:Request):
  owner(req);origin(req)
  raw=await req.body()
  if len(raw)>5_000_000:fail('Слишком большой экспорт',413)
  try:
   data=parse_qs(raw.decode()).get('snapshot',[''])[0].encode()
   with db() as c:
    c.execute('BEGIN IMMEDIATE')
    if c.execute("SELECT 1 FROM settings WHERE key='bootstrap'").fetchone() or c.execute('SELECT COUNT(*) FROM cards').fetchone()[0]:fail('Редакция уже содержит записи; повторный импорт запрещён',409)
    import_snapshot(c,data)
  except (ValueError,KeyError,TypeError):fail('Неверный формат экспорта')
  return RedirectResponse(BASE+'/editor',303)
 @app.get('/login')
 async def login_page(req:Request):
  if signed(req):return RedirectResponse(BASE+'/editor',303)
  message='Неверный пароль. Попробуйте ещё раз.' if req.query_params.get('error') else ''
  if len(password)<16:message='Редакторский пароль ещё не настроен в Amvera. Чтение материалов доступно.'
  return HTMLResponse('''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Редакция — САМСУСАМ</title><style>body{background:#16171B;color:#E4E4E4;font:18px Arial;margin:0;padding:24px}main{max-width:560px;margin:12vh auto}h1{font-size:44px}input,button{box-sizing:border-box;font:inherit;width:100%;padding:16px;border:1px solid #525358;border-radius:10px;margin:12px 0;background:#262626;color:#E4E4E4}button{background:#008EDB;color:#16171B;font-weight:700;cursor:pointer}a{color:inherit}p{line-height:1.6}</style><main><a href="'''+BASE+'''/">САМСУСАМ</a><h1>Вход в редакцию</h1><p>Заявки, версии и статистика доступны только редактору.</p><form method="post" action="'''+BASE+'''/login"><label for="password">Пароль редактора</label><input id="password" name="password" type="password" autocomplete="current-password" required minlength="16"><button>Войти</button></form><p role="alert">'''+html.escape(message)+'''</p></main></html>''')
 @app.post('/login')
 async def login(req:Request):
  origin(req)
  raw=await req.body()
  if len(raw)>4096:fail('Слишком большой запрос',413)
  key=hashlib.sha256((req.client.host if req.client else 'unknown').encode()).hexdigest()
  recent=[t for t in attempts[key] if t>time.time()-600];attempts[key]=recent
  if len(recent)>=10:fail('Слишком много попыток. Попробуйте через 10 минут.',429)
  attempts[key].append(time.time())
  entered=parse_qs(raw.decode()).get('password',[''])[0]
  if len(password)<16 or not secrets.compare_digest(entered.encode(),password.encode()):return RedirectResponse(BASE+'/login?error=1',303)
  attempts.pop(key,None)
  if len(attempts)>2000:attempts.clear()
  payload=str(int(time.time()+43200))+'-'+secrets.token_hex(16);token=payload+'.'+hmac.new(password.encode(),('samsusam:'+payload).encode(),hashlib.sha256).hexdigest()
  r=RedirectResponse(BASE+'/editor',303);r.set_cookie('sam_editor',token,max_age=43200,httponly=True,secure=True,samesite='strict',path=BASE);return r
 @app.post('/logout')
 async def logout(req:Request):
  origin(req);r=RedirectResponse(BASE+'/',303);r.delete_cookie('sam_editor',path=BASE,secure=True,httponly=True,samesite='strict');return r
 @app.get('/api/media')
 async def media(req:Request):
  with db() as c:
   if req.query_params.get('view')=='editor':
    owner(req);cards=[dict(r) for r in c.execute('SELECT * FROM cards ORDER BY created_at DESC')];journal=[dict(r) for r in c.execute('SELECT * FROM journal ORDER BY at DESC LIMIT 200')]
    return {'cards':cards,'journal':journal,'publicationCount':len(SEEDS)+c.execute('SELECT COUNT(*) FROM publications').fetchone()[0],'events':setting(c,'legacy_events',[]),'criteria':CRITERIA}
   return {'posts':[{**json.loads(r['data']),'id':r['id'],'publishedAt':r['at'],'version':r['version']} for r in c.execute('SELECT * FROM publications ORDER BY at DESC')]+SEEDS}
 @app.post('/api/media')
 async def operation(req:Request):
  origin(req);b=await body(req);op=b.get('op')
  with db() as c:
   c.execute('BEGIN IMMEDIATE')
   if op=='submit':
    task=str(b.get('task','')).strip()
    if b.get('website') or not b.get('consent') or not 20<=len(task)<=2000:fail('Опишите задачу: от 20 до 2000 символов, и подтвердите согласие')
    if CONTACT.search(task):fail('Уберите контакты из заявки')
    digest=hashlib.sha256(re.sub(r'\s+',' ',task.lower()).strip().encode()).hexdigest()
    if c.execute('SELECT id FROM cards WHERE hash=?',(digest,)).fetchone():fail('Эта задача уже в очереди. Повторно отправлять её не нужно.',409)
    since=(datetime.now(timezone.utc)-timedelta(hours=1)).isoformat().replace('+00:00','Z')
    if c.execute('SELECT COUNT(*) FROM cards WHERE created_at>?',(since,)).fetchone()[0]>=30:fail('Очередь временно заполнена. Попробуйте позже.',429)
    id=str(uuid.uuid4());at=stamp();rubric=b.get('rubric') if b.get('rubric') in RUBRICS else RUBRICS[0]
    d={k:'' for k in ['title','summary','input','prompt','answer','check','sourceUrl','model','runAt']};d.update(rubric=rubric,task=task,origin='Материал подготовлен с помощью ИИ. Проверка по открытым источникам.')
    c.execute('INSERT INTO cards(id,task,rubric,hash,status,data,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)',(id,task,rubric,digest,'received',enc(d),at,at));log(c,id,'received','Получена задача. Согласие подтверждено. Публичный выпуск требует одобрения.');return JSONResponse({'id':id,'status':'received'},201)
   owner(req);row=c.execute('SELECT * FROM cards WHERE id=?',(str(b.get('id','')),)).fetchone()
   if not row:fail('Заявка не найдена',404)
   card=dict(row)
   if card['status'] in ['published','rejected']:fail('Обработка этой заявки завершена',409)
   if b.get('version')!=card['version']:fail('Версия изменилась. Обновите редакцию.',409)
   if op in ['save','import_ai']:
    data=b.get('data') or {};clean={k:str(data.get(k,'')).strip() for k in ['title','summary','rubric','input','prompt','answer','check','sourceUrl','model','runAt']};clean.update(task=card['task'],origin='Материал подготовлен с помощью ИИ. Кабинетная проверка источников. Личный визит не заявляется.')
    if len(enc(clean))>30000:fail('Слишком большой черновик')
    evidence=card['evidence'];tries=card['attempts']
    if op=='import_ai':
     if tries>=3:fail('Три импорта ИИ исчерпаны. Нужна ручная доработка или отклонение.',409)
     try:datetime.fromisoformat(clean['runAt'].replace('Z','+00:00'))
     except ValueError:fail('Укажите дату реального прогона')
     if not all([clean['model'],clean['input'],clean['prompt'],clean['answer'],b.get('safeInput'),b.get('evidence')]) or len(str(b.get('evidence','')))>30000:fail('Укажите модель, безопасный ввод, полный запрос и исходный ответ')
     if any('контакт' in e for e in draft_errors(clean)):fail('Удалите контакты перед импортом')
     evidence=str(b['evidence']);tries+=1
    errors=draft_errors(clean);version=card['version']+1;note=str(b.get('note',''))[:2000]
    c.execute("UPDATE cards SET data=?,evidence=?,version=?,approved_version=NULL,checks='[]',status='draft',note=?,attempts=?,updated_at=? WHERE id=?",(enc(clean),evidence,version,note,tries,stamp(),card['id']))
    detail={'version':version,'errors':errors,'note':note,'snapshot':clean}
    if op=='import_ai':detail.update(model=clean['model'],runAt=clean['runAt'],evidence=evidence)
    log(c,card['id'],'external_ai_draft' if op=='import_ai' else 'edited',detail);return {'ok':True,'version':version,'errors':errors}
   if op=='approve':
    if card['status']!='draft' or not card['evidence']:fail('Сначала сохраните черновик, промпт и исходный ответ ИИ')
    errors=draft_errors(json.loads(card['data']))
    if errors:fail('. '.join(errors))
    if b.get('checks')!=[True]*5 or any(type(x) is not bool for x in b.get('checks',[])):fail('Проверьте все критерии одобрения')
    c.execute("UPDATE cards SET status='approved',approved_version=version,checks=?,updated_at=? WHERE id=?",(enc(b['checks']),stamp(),card['id']));log(c,card['id'],'approved',{'version':card['version'],'criteria':CRITERIA});return {'ok':True}
   if op=='publish':
    if card['status']!='approved' or card['approved_version']!=card['version']:fail('Нужна одобренная актуальная версия',409)
    if c.execute('SELECT id FROM publications WHERE card_id=?',(card['id'],)).fetchone():fail('Материал уже опубликован',409)
    id='post-'+card['id'];at=stamp();c.execute('INSERT INTO publications(id,card_id,version,data,at) VALUES (?,?,?,?,?)',(id,card['id'],card['version'],card['data'],at));c.execute("UPDATE cards SET status='published',updated_at=? WHERE id=?",(at,card['id']));log(c,card['id'],'published',{'id':id,'version':card['version'],'url':BASE+'/post/'+id});return {'ok':True,'url':BASE+'/post/'+id}
   if op=='reject':
    note=str(b.get('note','')).strip()
    if len(note)<10:fail('Опишите причину отказа: минимум 10 символов')
    c.execute("UPDATE cards SET status='rejected',note=?,updated_at=? WHERE id=?",(note[:2000],stamp(),card['id']));log(c,card['id'],'rejected',note[:2000]);return {'ok':True}
   fail('Неизвестное действие')
 @app.get('/api/archive')
 async def archive(req:Request):
  owner(req);kind=req.query_params.get('kind')
  if kind not in ['test','audience']:fail('Неизвестный отчёт',404)
  with db() as c:r=setting(c,'archive_'+kind)
  if r is None:fail('Архив не импортирован',404)
  return JSONResponse(r,headers={'Content-Disposition':f'attachment; filename="samsusam-analytics-{kind}-before-amvera.json"'})
 @app.get('/api/analytics')
 async def report(req:Request):
  owner(req);days=int(req.query_params.get('days','30')) if req.query_params.get('days') in ['7','30','90'] else 30;test=int(req.query_params.get('test')=='1');since=(datetime.now(timezone.utc)-timedelta(days=days)).isoformat().replace('+00:00','Z')
  with db() as c:rows=[dict(r) for r in c.execute('SELECT * FROM analytics_events WHERE is_test=? AND at>=? ORDER BY at DESC LIMIT 20001',(test,since))]
  truncated=len(rows)>20000;rows=rows[:20000]
  def groups(key):
   grouped=defaultdict(list)
   for r in rows:
    k=r['at'][:10] if key=='day' else r[key]
    if k:grouped[k].append(r)
   return [{'key':k,**metric_summary(v)} for k,v in sorted(grouped.items())]
  return {'generatedAt':stamp(),'from':since,'days':days,'isTest':bool(test),'truncated':truncated,'summary':metric_summary(rows),'daily':groups('day'),'sources':sorted(groups('source'),key=lambda x:-x['sessions']),'posts':sorted(groups('post_id'),key=lambda x:-x['reads']),'campaigns':groups('campaign'),'definitions':'Браузеры и сеансы по случайным cookie. Согласившиеся посетители. Тесты редакции отдельно. Чтение с интересом: видимость ≥30 с и ≥50% прокрутки; не доказательство прочтения. Конверсии: пары сеанс–материал с открытием. Хранение до 90 дней; максимум 20 000 событий в отчёте.'}
 @app.post('/api/analytics')
 async def track(req:Request):
  origin(req);b=await body(req,2500)
  if b.get('consent') is not True or req.headers.get('dnt')=='1' or req.headers.get('sec-gpc')=='1':return {'ok':True,'stored':False}
  kind=b.get('kind');page=str(b.get('page',''));post=str(b.get('postId',''))
  if kind not in ['pageview','read','copy','engaged','helpful'] or not re.fullmatch(r'/[a-zA-Z0-9_\-/]*',page) or len(page)>180 or page.startswith('/editor'):fail('Некорректное событие')
  nav=str(b.get('navigation',''))
  if not UUID.fullmatch(nav):fail('Нужен идентификатор просмотра')
  visitor=req.cookies.get('sam_visitor','');session=req.cookies.get('sam_session','');visitor=visitor if UUID.fullmatch(visitor) else str(uuid.uuid4());session=session if UUID.fullmatch(session) else str(uuid.uuid4());test=int(signed(req) or b.get('test') is True)
  with db() as c:
   c.execute('BEGIN IMMEDIATE')
   if kind!='pageview' and not post:fail('Нужен материал')
   if post and not exists(c,post):fail('Материал не найден',404)
   since=(datetime.now(timezone.utc)-timedelta(minutes=1)).isoformat().replace('+00:00','Z')
   if c.execute('SELECT COUNT(*) FROM analytics_events WHERE session=? AND at>?',(session,since)).fetchone()[0]>=40:fail('Слишком много событий',429)
   if kind=='engaged':
    read=c.execute("SELECT at FROM analytics_events WHERE session=? AND post_id=? AND kind='read' AND is_test=? ORDER BY at LIMIT 1",(session,post,test)).fetchone()
    if not read or time.time()-datetime.fromisoformat(read['at'].replace('Z','+00:00')).timestamp()<29 or b.get('halfScrolled') is not True:return {'ok':True,'stored':False}
   previous=c.execute('SELECT source,medium,campaign,referrer FROM analytics_events WHERE session=? AND is_test=? ORDER BY at LIMIT 1',(session,test)).fetchone()
   if previous:attr=[previous[k] for k in ['source','medium','campaign','referrer']]
   else:
    clean=lambda v:''.join(ch for ch in str(v or '') if ch.isalnum() or ch in '_. -').strip()[:60]
    host=urlparse(str(b.get('referrer') or '')).hostname or '';host='' if host==req.url.hostname else host
    attr=[clean(b.get('source')) or host or 'direct',clean(b.get('medium')) or ('referral' if host else 'none'),clean(b.get('campaign')),host[:160]]
   key=':'.join([session,str(test),kind,nav if kind=='pageview' else post])
   c.execute('INSERT OR IGNORE INTO analytics_events(id,event_key,visitor,session,kind,page,post_id,source,medium,campaign,referrer,is_test,at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',(str(uuid.uuid4()),key,visitor,session,kind,page,post,*attr,test,stamp()))
   c.execute('DELETE FROM analytics_events WHERE at<?',((datetime.now(timezone.utc)-timedelta(days=90)).isoformat().replace('+00:00','Z'),))
  r=JSONResponse({'ok':True,'stored':True,'isTest':bool(test)});r.set_cookie('sam_visitor',visitor,max_age=7776000,httponly=True,secure=True,samesite='lax',path=BASE);r.set_cookie('sam_session',session,max_age=1800,httponly=True,secure=True,samesite='lax',path=BASE);return r
 @app.get('/{path:path}')
 async def frontend(req:Request,path:str):
  if path=='editor' and not signed(req):return RedirectResponse(BASE+'/login',303)
  static=ROOT/'static';target=(static/path).resolve()
  if path and target.is_relative_to(static.resolve()) and target.is_file():return FileResponse(target)
  if path in ['', 'rules','submit','editor'] or path.startswith('post/'):return FileResponse(static/'index.html',headers={'Cache-Control':'no-store'})
  fail('Страница не найдена',404)
 return app
