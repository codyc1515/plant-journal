import os, sqlite3, uuid, json, urllib.request, base64
from pathlib import Path
from datetime import date
from flask import Flask, request, redirect, render_template_string, send_from_directory, abort
app=Flask(__name__); root=Path(os.getenv('DATA_DIR','data')); root.mkdir(exist_ok=True); media=root/'photos'; media.mkdir(exist_ok=True)
app.config['MAX_CONTENT_LENGTH']=32*1024*1024

def db():
 c=sqlite3.connect(root/'garden.db'); c.row_factory=sqlite3.Row; return c
with db() as c:
 c.executescript('''CREATE TABLE IF NOT EXISTS plants(id TEXT PRIMARY KEY,name TEXT NOT NULL,scientific TEXT,cultivar TEXT,location TEXT,quantity INTEGER,status TEXT,acquired TEXT,price TEXT,supplier TEXT,notes TEXT); CREATE TABLE IF NOT EXISTS observations(id TEXT PRIMARY KEY,plant TEXT,day TEXT,kind TEXT,condition TEXT,notes TEXT,photo TEXT,assessment TEXT);''')
BASE='''<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>Plant Journal</title><style>body{font:16px system-ui;background:#f5f6ef;color:#20382b;max-width:950px;margin:auto;padding:20px}nav{display:flex;gap:16px;flex-wrap:wrap}a{color:#246345}article,form{background:white;border:1px solid #dce4d8;border-radius:14px;padding:18px;margin:16px 0}input,select,textarea,button{font:inherit;padding:10px;border:1px solid #b9c7b8;border-radius:8px;box-sizing:border-box;max-width:100%}label{display:block;margin:10px 0}label input,label textarea,label select{display:block;width:100%}button,.btn{background:#246345;color:white;border:0;padding:10px 16px;border-radius:8px;text-decoration:none}img{max-width:100%;max-height:320px;object-fit:cover;border-radius:10px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px}.muted{color:#647469}pre{white-space:pre-wrap;font:inherit}</style></head><body><nav><b>Plant Journal</b><a href="/">Inventory</a><a href="/new">Add plant</a><a href="/shop">Shopping mode</a><a href="/export">Export JSON</a></nav>'''
def page(s,**kw): return render_template_string(BASE+s+'</body></html>',**kw)
def savephoto():
 f=request.files.get('photo');
 if not f or not f.filename:return ''
 from PIL import Image
 try:
  im=Image.open(f.stream); im.verify(); f.stream.seek(0)
 except Exception: abort(400,'Unsupported or invalid image')
 ext={'JPEG':'jpg','PNG':'png','WEBP':'webp','HEIF':'heic'}.get(im.format)
 if not ext:abort(400,'Unsupported image format')
 name=uuid.uuid4().hex+'.'+ext; f.save(media/name); return name
try:
 from pillow_heif import register_heif_opener
 register_heif_opener()
except ImportError: pass
FIELDS=['name','scientific','cultivar','location','quantity','status','acquired','price','supplier','notes']
FORM='''{% for f in fields %}<label>{{f|capitalize}}{% if f=='status' %}<select name="status">{% for s in ['Owned','Planted','Dormant','Deceased','Removed','Gifted'] %}<option {% if p.get(f)==s %}selected{% endif %}>{{s}}</option>{% endfor %}</select>{% elif f=='notes' %}<textarea name="notes">{{p.get(f,'')}}</textarea>{% else %}<input name="{{f}}" value="{{p.get(f,'')}}" {% if f=='name' %}required{% elif f=='quantity' %}type="number" min="1" required{% elif f=='acquired' %}type="date"{% endif %}></label>{% endif %}{% endfor %}'''
@app.get('/')
def home():
 q=request.args.get('q',''); c=db(); rows=c.execute('SELECT p.*, (SELECT photo FROM observations o WHERE o.plant=p.id AND photo != "" ORDER BY day DESC,rowid DESC LIMIT 1) photo FROM plants p WHERE lower(name||" "||scientific||" "||cultivar||" "||location) LIKE ? ORDER BY name',('%'+q.lower()+'%',)).fetchall(); c.close()
 return page('''<h1>My garden</h1><form><input name="q" value="{{q}}" placeholder="Search plants or locations"><button>Search</button></form><div class="grid">{% for p in rows %}<article>{% if p.photo %}<img src="/photo/{{p.photo}}">{% endif %}<h2><a href="/plant/{{p.id}}">{{p.name}}</a></h2><i>{{p.scientific}} {{p.cultivar}}</i><p>{{p.location}} · {{p.quantity}} · {{p.status}}</p></article>{% else %}<p>No plants found.</p>{% endfor %}</div>''',rows=rows,q=q)
@app.route('/new',methods=['GET','POST'])
@app.route('/edit/<pid>',methods=['GET','POST'])
def edit(pid=None):
 c=db(); p=dict(c.execute('SELECT * FROM plants WHERE id=?',(pid,)).fetchone() or {}) if pid else {'quantity':1,'status':'Owned'}
 if pid and not p:abort(404)
 if request.method=='POST':
  vals=[request.form.get(f,'').strip() for f in FIELDS]; vals[4]=max(1,int(vals[4])); new=not pid; pid=pid or uuid.uuid4().hex; photo=savephoto() if new else ''
  with c:
   c.execute('INSERT OR REPLACE INTO plants VALUES ('+','.join('?' for _ in range(11))+')',[pid]+vals)
   if photo:c.execute('INSERT INTO observations VALUES (?,?,?,?,?,?,?,?)',(uuid.uuid4().hex,pid,str(date.today()),'Observation','Unknown','Initial photograph',photo,''))
  c.close(); return redirect('/plant/'+pid)
 c.close(); return page('<h1>Plant details</h1><form method="post" enctype="multipart/form-data">'+FORM+('{% if not editing %}<label>Initial photo<input type="file" name="photo" accept="image/*"></label>{% endif %}<button>Save</button></form>'),fields=FIELDS,p=p,editing=bool(pid))
@app.get('/plant/<pid>')
def plant(pid):
 c=db(); p=c.execute('SELECT * FROM plants WHERE id=?',(pid,)).fetchone(); obs=c.execute('SELECT * FROM observations WHERE plant=? ORDER BY day DESC,rowid DESC',(pid,)).fetchall(); c.close()
 if not p:abort(404)
 return page('''<h1>{{p.name}}</h1><i>{{p.scientific}} {{p.cultivar}}</i><p>{{p.location}} · {{p.quantity}} · {{p.status}}</p><p>{{p.notes}}</p><a href="/edit/{{p.id}}">Edit details</a><h2>Add observation or activity</h2><form method="post" action="/observe/{{p.id}}" enctype="multipart/form-data"><label>Date<input type="date" name="day" value="{{today}}" required></label><label>Event<select name="kind">{% for k in ['Observation','Watering','Pruning','Fertilising','Treatment','Planting','Flowering','Harvest','Relocation'] %}<option>{{k}}</option>{% endfor %}</select></label><label>Condition<select name="condition">{% for k in ['Unknown','Thriving','Healthy','Stable','Stressed','Deteriorating','Critical','Dormant'] %}<option>{{k}}</option>{% endfor %}</select></label><label>Photo<input type="file" name="photo" accept="image/*"></label><label>Notes<textarea name="notes"></textarea></label><button>Save event</button></form><h2>Photographic history</h2><form action="/analyse/{{p.id}}" method="post"><button>Compare latest photos with AI</button><p class="muted">Requires configured vision provider; sends latest two photos externally.</p></form><div class="grid">{% for o in obs %}<article>{% if o.photo %}<a href="/photo/{{o.photo}}"><img src="/photo/{{o.photo}}"></a>{% endif %}<b>{{o.day}} · {{o.kind}}</b><p>{{o.condition}}</p><p>{{o.notes}}</p><pre>{{o.assessment}}</pre></article>{% endfor %}</div>''',p=p,obs=obs,today=str(date.today()))
@app.post('/observe/<pid>')
def observe(pid):
 with db() as c:
  if not c.execute('SELECT id FROM plants WHERE id=?',(pid,)).fetchone():abort(404)
  c.execute('INSERT INTO observations VALUES (?,?,?,?,?,?,?,?)',(uuid.uuid4().hex,pid,request.form['day'],request.form['kind'],request.form['condition'],request.form['notes'],savephoto(),''))
 return redirect('/plant/'+pid)
@app.get('/photo/<name>')
def photo(name):return send_from_directory(media,name)
@app.get('/shop')
def shop():
 q=request.args.get('q','').strip(); c=db(); rows=c.execute('SELECT * FROM plants WHERE lower(name||" "||scientific||" "||cultivar) LIKE ? ORDER BY status,name',('%'+q.lower()+'%',)).fetchall() if q else []; c.close()
 return page('''<h1>Shopping mode</h1><form><label>Plant name, species or cultivar<input name="q" value="{{q}}" required></label><button>Check inventory</button></form>{% if q %}<h2>{{rows|length}} matching records</h2>{% for p in rows %}<article><a href="/plant/{{p.id}}">{{p.name}} {{p.cultivar}}</a><p>{{p.quantity}} · {{p.status}} · {{p.location}}</p><p>Previous price: {{p.price or 'Unknown'}}</p></article>{% else %}<p>No text matches. Check alternative names before purchasing.</p>{% endfor %}{% endif %}''',q=q,rows=rows)
@app.post('/analyse/<pid>')
def analyse(pid):
 url=os.getenv('AI_BASE_URL'); model=os.getenv('AI_MODEL'); key=os.getenv('AI_API_KEY','')
 if not url or not model:return page('<h1>AI not configured</h1><p>Set AI_BASE_URL and AI_MODEL in the environment.</p>'),503
 c=db(); p=c.execute('SELECT * FROM plants WHERE id=?',(pid,)).fetchone(); rows=c.execute('SELECT * FROM observations WHERE plant=? AND photo != "" ORDER BY day DESC,rowid DESC LIMIT 2',(pid,)).fetchall()
 if not p:abort(404)
 if not rows:return page('<p>Add a photograph first.</p>'),400
 from PIL import Image,ImageOps
 import io
 content=[{'type':'text','text':f"Assess {p['name']} from dated photographs. Suggest identification if uncertain. Separate visible changes, possible causes, uncertainty and next steps. Consider season and framing; do not assert diagnoses. Dates follow each image."}]
 for r in reversed(rows):
  im=ImageOps.exif_transpose(Image.open(media/r['photo'])).convert('RGB'); im.thumbnail((1600,1600)); b=io.BytesIO(); im.save(b,format='JPEG'); content.extend([{'type':'text','text':r['day']},{'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+base64.b64encode(b.getvalue()).decode()}}])
 try:
  req=urllib.request.Request(url.rstrip('/')+'/chat/completions',data=json.dumps({'model':model,'messages':[{'role':'user','content':content}]}).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer '+key}); result=json.load(urllib.request.urlopen(req,timeout=90))['choices'][0]['message']['content']
 except Exception:return page('<p>AI request failed. Check provider configuration.</p>'),502
 with c:c.execute('INSERT INTO observations VALUES (?,?,?,?,?,?,?,?)',(uuid.uuid4().hex,pid,str(date.today()),'AI assessment','Unknown','','',model+'\n'+result))
 c.close(); return redirect('/plant/'+pid)
@app.get('/export')
def export():
 with db() as c:return {'plants':[dict(r) for r in c.execute('SELECT * FROM plants')],'observations':[dict(r) for r in c.execute('SELECT * FROM observations')]}
if __name__=='__main__':app.run(host='0.0.0.0',port=8000)
