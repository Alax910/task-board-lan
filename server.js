const http = require('http');
const fs = require('fs');
const path = require('path');
const os = require('os');
const crypto = require('crypto');

const ROOT = __dirname;
const DATA = path.join(ROOT, 'data.json');
const PUBLIC = path.join(ROOT, 'public');
let state = fs.existsSync(DATA) ? JSON.parse(fs.readFileSync(DATA, 'utf8')) : { people: [], tasks: [], events: [] };
const clients = new Set();
const id = p => `${p}_${Date.now().toString(36)}_${crypto.randomBytes(3).toString('hex')}`;
const save = () => fs.writeFileSync(DATA, JSON.stringify(state, null, 2), 'utf8');
const broadcast = () => { const msg = `data: ${JSON.stringify({ tasks: state.tasks, events: state.events })}\n\n`; for (const res of clients) res.write(msg); };
const json = (res, code, data) => { res.writeHead(code, {'Content-Type':'application/json; charset=utf-8','Access-Control-Allow-Origin':'*'}); res.end(JSON.stringify(data)); };
const body = req => new Promise((resolve,reject)=>{ let b=''; req.on('data',c=>{ b+=c; if(b.length>12e6) req.destroy(); }); req.on('end',()=>{ try{resolve(b?JSON.parse(b):{})}catch(e){reject(e)} }); });
function event(type, task, person, detail='') { state.events.unshift({id:id('e'),time:new Date().toISOString(),type,taskId:task?.id||'',person:person?.name||'',detail}); state.events=state.events.slice(0,1000); }
function task(idv){ return state.tasks.find(t=>t.id===idv); }
function route(req,res){
  const u=new URL(req.url,'http://localhost'); const p=u.pathname;
  if(req.method==='GET'&&p==='/api/state') return json(res,200,{people:state.people,tasks:state.tasks,events:state.events});
  if(req.method==='GET'&&p==='/api/events'){res.writeHead(200,{'Content-Type':'text/event-stream','Cache-Control':'no-cache','Connection':'keep-alive','Access-Control-Allow-Origin':'*'});res.write(`data: ${JSON.stringify({tasks:state.tasks,events:state.events})}\n\n`);clients.add(res);req.on('close',()=>clients.delete(res));return;}
  if(req.method==='POST'&&p==='/api/people') return body(req).then(x=>{ if(!x.name?.trim())return json(res,400,{error:'请输入名字'});let person={id:id('p'),name:x.name.trim(),role:x.role||'worker'};state.people.push(person);save();event('join',null,person,'进入任务榜');broadcast();json(res,201,person); });
  if(req.method==='POST'&&p==='/api/tasks') return body(req).then(x=>{if(!x.title?.trim()||!x.content?.trim()||!x.publisherId)return json(res,400,{error:'任务标题、内容和发布人不能为空'});let t={id:id('t'),title:x.title.trim(),content:x.content.trim(),deadline:x.deadline||'',publisherId:x.publisherId,assigneeIds:[],claims:[],progress:0,updates:[],status:'open',createdAt:new Date().toISOString(),attachments:x.attachments||[]};state.tasks.unshift(t);let person=state.people.find(q=>q.id===x.publisherId);event('created',t,person,t.title);save();broadcast();json(res,201,t);});
  if(req.method==='POST'&&p.startsWith('/api/tasks/')) return body(req).then(x=>{let t=task(p.split('/')[3]); if(!t)return json(res,404,{error:'任务不存在'});let person=state.people.find(q=>q.id===x.personId);if(!person)return json(res,400,{error:'请先登记名字'});let action=p.split('/')[4];
    if(action==='claim'){if(t.claims.some(q=>q.personId===person.id))return json(res,400,{error:'你已经认领过了'});t.claims.push({personId:person.id,claimedAt:new Date().toISOString()});t.assigneeIds.push(person.id);if(t.status==='open')t.status='doing';event('claimed',t,person,`${person.name} 认领任务`);}
    else if(action==='update'){if(!t.assigneeIds.includes(person.id))return json(res,403,{error:'只有认领人可以反馈'});let u={id:id('u'),personId:person.id,percent:Math.max(0,Math.min(100,Number(x.percent)||0)),text:(x.text||'').trim(),attachments:x.attachments||[],time:new Date().toISOString()};t.progress=u.percent;t.updates.push(u);if(u.percent>=100)t.status='submitted';event('update',t,person,`${u.percent}% ${u.text}`);}
    else if(action==='review'){if(person.role!=='boss')return json(res,403,{error:'只有老板可以审核'});if(x.approved){t.status='approved';t.review={approved:true,personId:person.id,time:new Date().toISOString(),reason:''};event('approved',t,person,'审核通过');}else{t.status='returned';t.review={approved:false,personId:person.id,time:new Date().toISOString(),reason:(x.reason||'请补充完成情况').trim()};event('returned',t,person,t.review.reason);}}
    else if(action==='edit'){if(person.role!=='publisher'||t.publisherId!==person.id)return json(res,403,{error:'只有发布人可以修改'});Object.assign(t,{title:x.title.trim(),content:x.content.trim(),deadline:x.deadline||''});event('edited',t,person,'修改任务内容');}
    else return json(res,404,{error:'未知操作'});
    save();broadcast();json(res,200,t);
  }).catch(()=>json(res,400,{error:'请求格式不正确'}));
  if(req.method==='GET'){let file=p==='/'?'/index.html':p;let full=path.join(PUBLIC,path.normalize(file));if(!full.startsWith(PUBLIC))return res.writeHead(403).end();fs.readFile(full,(e,b)=>{if(e)return res.writeHead(404).end('Not found');res.writeHead(200,{'Content-Type':full.endsWith('.html')?'text/html; charset=utf-8':'text/plain'});res.end(b);});return;}
  res.writeHead(404).end();
}
const server=http.createServer(route);const port=process.env.PORT||8787;server.listen(port,'0.0.0.0',()=>{console.log(`任务榜已启动 http://localhost:${port}`);for(const [name,ifs] of Object.entries(os.networkInterfaces()))for(const i of ifs||[])if(i.family==='IPv4'&&!i.internal)console.log(`局域网访问 http://${i.address}:${port}`);try{require('child_process').exec(`start "" "http://localhost:${port}"`)}catch{}});
