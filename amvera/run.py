"""Equivalent Python-environment launcher while Docker builds are unavailable."""
import importlib.util,os,subprocess,sys,time
from pathlib import Path
root=Path(__file__).resolve().parents[1]
# Verify the actual runtime interpreter: Amvera may provide an empty venv.
required_modules = ['alembic', 'fastapi', 'uvicorn', 'sqlalchemy', 'psycopg', 'pydantic_settings', 'httpx', 'jwt']
missing_modules = [name for name in required_modules if importlib.util.find_spec(name) is None]
if missing_modules:
 print('Runtime dependencies missing: '+', '.join(missing_modules)+'; installing pinned requirements',flush=True)
 if importlib.util.find_spec('pip') is None:
  subprocess.run([sys.executable,'-m','ensurepip','--upgrade'],check=True)
 subprocess.run([sys.executable,'-m','pip','install','--disable-pip-version-check','--no-input','--no-cache-dir','-r',str(root/'requirements.txt')],check=True)
os.chdir(root/'backend')
sys.path.insert(0,str(root/'backend'))
if os.environ.get('APP_ROLE','backend')=='frontend':
 os.execv(sys.executable,[sys.executable,str(root/'amvera/frontend_server.py'),'--host','0.0.0.0','--port',os.environ.get('PORT','8000')])
for attempt in range(1,int(os.environ.get('DB_MIGRATION_MAX_ATTEMPTS','60'))+1):
 result=subprocess.run([sys.executable,'-m','alembic','upgrade','head'])
 if result.returncode==0:break
 print(f'Database migration failed on attempt {attempt}; waiting before retry',flush=True)
 time.sleep(int(os.environ.get('DB_MIGRATION_RETRY_DELAY_SECONDS','10')))
else:raise SystemExit('Database migration failed after retries')
os.execv(sys.executable,[sys.executable,'-m','uvicorn','app.main:app','--host','0.0.0.0','--port',os.environ.get('PORT','8000')])
