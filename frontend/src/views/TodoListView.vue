<template>
  <!-- 移植自 D:\ATE_DATA\WORK_AI\task-board\index.html（日常工作清单），
       数据接口由后端 /api/todo/* 提供；每人独立看板 backend/data/todo/<用户名>/ -->
  <div ref="rootRef" class="todo-root">
    <div class="wrap">

      <!-- Admin 切换看板：user/eng 固定看自己的，admin 可查看/编辑任何人 -->
      <div v-if="isAdmin" class="todo-adminbar">
        <span>看板归属</span>
        <select v-model="owner" class="todo-owner-select" title="Admin 可切换查看不同账号的看板">
          <option v-for="o in ownerOptions" :key="o" :value="o">{{ o === me ? o + '（我）' : o }}</option>
        </select>
        <span v-if="owner !== me" class="tiny muted">正在查看他人看板，改动会直接写入其数据</span>
      </div>

      <div class="card">
        <div class="topbar">
          <h1>日常工作清单</h1>
          <span id="syncTip" class="tiny muted"></span>
          <div class="spacer"></div>
          <button id="btnAdd" class="primary">
            <svg width="14" height="14" viewBox="0 0 16 16" fill="none"><path d="M8 3v10M3 8h10" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>
            新增大项
          </button>
          <button id="btnDoneFilter">已完成 <span id="doneCnt">0</span></button>
          <div style="position:relative">
            <button id="btnColor">
              <svg width="13" height="13" viewBox="0 0 16 16"><rect width="16" height="16" rx="3" fill="#E24B4A"/></svg>
              字体颜色
            </button>
            <div id="colorPanel" class="panel hidden" style="top:46px;right:0"></div>
          </div>
          <input id="searchBox" class="search" placeholder="搜索任务 / 子任务" style="width:150px">
        </div>
        <div class="row" style="margin-top:12px">
          <div class="chips" id="filterChips"></div>
          <button id="btnReport" class="sm">一键周报</button>
          <div class="spacer"></div>
          <button id="btnExport" class="sm">导出 JSON</button>
          <button id="btnImport" class="sm">导入恢复</button>
          <button id="btnFromMd" class="sm">从 md 回灌</button>
          <input type="file" id="fileInput" accept=".json" class="hidden">
        </div>
      </div>

      <div id="offlineBox" class="hidden"></div>

      <div id="focusBox"></div>

      <div class="card">
        <div class="row" style="margin-bottom:8px;gap:6px;flex-wrap:wrap">
          <strong style="font-size:14px">全部任务</strong>
          <span class="spacer"></span>
          <span class="tiny muted" id="listHint"></span>
          <div class="chip" id="btnCollapse" title="收起子任务，只显示大项名">折叠</div>
          <div class="chip" id="btnHideDone" title="显示全部：含已完成的大项和子任务；仅未完成：隐藏已完成">仅未完成</div>
        </div>
        <div id="listBox"></div>
      </div>

      <div class="tiny muted" style="text-align:center">
        数据存于 task-ledger.json，每次改动自动重写「任务清单.md」
      </div>
    </div>

    <div id="mask" class="mask hidden"></div>
    <div id="modal" class="modal hidden"></div>
    <div id="toast" class="toast"></div>
    <datalist id="prodList"></datalist>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch, onMounted, onBeforeUnmount } from 'vue'
import { useAuthStore } from '@/stores/auth'
import api from '@/api/index'

const rootRef = ref<HTMLElement | null>(null)
let disposer: (() => void) | null = null

const authStore = useAuthStore()
const isAdmin = computed(() => authStore.isAdmin)
const me = computed(() => authStore.user?.username || '')
/* 当前看板归属：非 admin 固定等于自己；admin 可切换 */
const owner = ref('')
const owners = ref<string[]>([])
const ownerOptions = computed(() => (owners.value.length ? owners.value : [owner.value || me.value]))

/* admin 切换看板时整体重建看板（各自数据、DOM、事件互不影响） */
watch(owner, () => {
  if (!rootRef.value || !owner.value) return
  if (disposer) disposer()
  disposer = initTodoBoard(rootRef.value, owner.value)
})

onMounted(() => {
  owner.value = me.value || 'self'
  if (rootRef.value && !disposer) {
    disposer = initTodoBoard(rootRef.value, owner.value)
  }
  /* admin 拉取可切换的看板列表 */
  if (authStore.isAdmin) {
    api.get('/todo/owners').then((d: any) => {
      const list: string[] = (d && d.owners) || []
      if (!list.includes(me.value)) list.unshift(me.value)
      owners.value = list
    }).catch(() => {})
  }
})

onBeforeUnmount(() => {
  if (disposer) disposer()
  disposer = null
})

/* 本工作台移植自 WorkBuddy 搭建的本地任务清单页面：
   后端 /api/todo/* 接口（每人独立数据源 backend/data/todo/<用户名>/task-ledger.json + 任务清单.md） */
function initTodoBoard(root: HTMLElement, boardOwner: string): () => void {

/* ---------- 带鉴权的请求封装：所有 /api/todo 请求带 Bearer token 与 owner 归属 ---------- */
var TOKEN='';
try{TOKEN=localStorage.getItem('access_token')||''}catch(e){}
function apiUrl(path){
  var u='/api/todo'+path;
  if(boardOwner)u+=(u.indexOf('?')<0?'?':'&')+'owner='+encodeURIComponent(boardOwner);
  return u;
}
function apiFetch(url,opt){
  opt=opt||{};
  opt.headers=Object.assign({'Authorization':'Bearer '+TOKEN},opt.headers||{});
  return fetch(url,opt);
}

var COLORS=[
  {n:'默认',v:'#2C2C2A'},{n:'红',v:'#E24B4A'},{n:'橙',v:'#EF9F27'},{n:'绿',v:'#1D9E75'},
  {n:'蓝',v:'#378ADD'},{n:'紫',v:'#7F77DD'},{n:'棕',v:'#993C1D'},{n:'灰',v:'#888780'}
];
var STATUSES=['待办','进行中','已完成','阻塞'];
var PRIOS=['高','中','低'];
var FILTERS=[
  {k:'all',n:'全部'},{k:'open',n:'未完成'},{k:'done',n:'已完成'},{k:'today',n:'今日'}
];
var LETTERS='abcdefghijklmnopqrstuvwxyz';
var HANDLE='<svg width="12" height="16" viewBox="0 0 12 16" fill="currentColor"><circle cx="4" cy="4" r="1.25"/><circle cx="8" cy="4" r="1.25"/><circle cx="4" cy="8" r="1.25"/><circle cx="8" cy="8" r="1.25"/><circle cx="4" cy="12" r="1.25"/><circle cx="8" cy="12" r="1.25"/></svg>';

var state={tasks:[],meta:{},sources:[],products:[]};
var filter='open';
var hideDone=true;
var collapse=true;
var keyword='';
var selectedId=null;
var selChild={id:null,ci:-1};
var draft={task:false,childFor:null,prod:'',targetGroup:''};
var edit={id:null,ci:-1};
var groupEdit=null;
/* 展开/收起的显式状态：未记录的以全局 collapse 为准（点「折叠」按钮时清空，回到统一状态） */
var grpState={};
var taskState={};
var undoStack=[];
var saveTimer=null;
var dragSrc=null;
var showFocus=false;
/* 组件卸载标记：卸载后忽略所有异步回调 */
var disposed=false;
var scroller=root;
/* 双击识别：单击会整体重建列表 DOM，原生 dblclick 常常丢失，
   改为在 click 里按「同一目标 + 短间隔」自行判定 */
var lastClick={key:'',t:0};
var DBL_MS=450;
function isDouble(key){
  var n=Date.now();
  if(lastClick.key===key&&n-lastClick.t<DBL_MS){lastClick={key:'',t:0};return true;}
  lastClick={key:key,t:n};
  return false;
}
function enterEdit(id,ci){
  edit={id:id,ci:ci};
  var t=findTask(id);
  if(t){taskState[id]=true;grpState[t.product||'未指定型号']=true;}
  refreshAll();
}

/* ---------- 工具 ---------- */
function $(id){return document.getElementById(id);}
function esc(s){return String(s==null?'':s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');}
function fmtDate(d){return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');}
function today(){return fmtDate(new Date());}
function nowTime(){var d=new Date();return String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0');}
function childLabel(i){return i<26?LETTERS[i]:String(i+1);}
/* YYYY-MM-DD -> MM/DD */
function shortDate(s){
  s=String(s||'').trim();
  var p=s.split('-');
  if(p.length<3)return s;
  return p[1].replace(/^0/,'')+'/'+p[2].replace(/^0/,'');
}
function toast(msg){var t=$('toast');if(!t)return;t.textContent=msg;t.style.top=(scroller.scrollTop+16)+'px';t.classList.add('show');clearTimeout(t._t);t._t=setTimeout(function(){t.classList.remove('show');},1800);}
/* 组 / 大项 的展开状态：显式状态优先，否则跟随全局 collapse */
function grpOpen(name){var v=grpState[name];return v===undefined?!collapse:v;}
function taskOpen(id){var v=taskState[id];return v===undefined?!collapse:v;}
function toggleGrp(name){
  var open=!grpOpen(name);
  grpState[name]=open;
  // 展开组 = 把该组下面所有任务的子步骤一并展开
  if(open)state.tasks.forEach(function(t){if((t.product||'未指定型号')===name)taskState[t.id]=true;});
}
function toggleTaskOpen(id){taskState[id]=!taskOpen(id);}
/* 收起时组头跟一行「下一步」：优先紧急未完成，其次第一条未完成子任务 */
function nextStep(g){
  var urgent=null,first=null;
  g.items.forEach(function(v){
    var t=v.t;
    if(t.status==='已完成')return;
    var found='';
    (t.children||[]).forEach(function(c){
      if(c.status==='已完成')return;
      if(c.urgent&&!urgent)urgent=c.text;
      if(!found)found=c.text;
    });
    // 子步骤全做完了但大项还没勾完成 —— 就提示大项本身，提醒收尾
    if(!first)first=found||stripProduct(t.text||'',t.product||'')||t.text;
  });
  var pick=urgent||first;
  return pick?(urgent?'⚠ ':'')+pick:'';
}
function setSync(txt){var el=$('syncTip');if(el)el.textContent=txt;}
function showOffline(){
  var el=$('offlineBox');
  if(!el)return;
  var h='<div class="focus">';
  h+='<div class="ftitle">读不到数据 · 所以列表是空的</div>';
  h+='<div style="font-size:13px">后端服务没有响应，读不到 <code>task-ledger.json</code>。</div>';
  h+='<div style="font-size:13px;margin-top:8px">请刷新页面重试；若仍失败，请检查后端服务是否正常运行。</div>';
  h+='<div style="font-size:12px;color:#7A7A72;margin-top:8px">本页面数据由平台后端（/api/todo）提供。</div>';
  h+='</div>';
  el.innerHTML=h;
  el.classList.remove('hidden');
}
function hideOffline(){
  var el=$('offlineBox');
  if(!el)return;
  el.innerHTML='';
  el.classList.add('hidden');
}
function colorName(v){for(var i=0;i<COLORS.length;i++){if(COLORS[i].v===v)return COLORS[i].n;}return '';}

function newId(){
  var max=0;
  state.tasks.forEach(function(t){
    var m=/^T-(\d+)$/.exec(t.id||'');
    if(m)max=Math.max(max,parseInt(m[1],10));
  });
  return 'T-'+String(max+1).padStart(3,'0');
}
function normalize(t){
  t.id=t.id||'';
  if(!t.text)t.text=t.title||'';
  t.status=STATUSES.indexOf(t.status)>=0?t.status:'待办';
  t.priority=PRIOS.indexOf(t.priority)>=0?t.priority:'中';
  t.due=t.due||'';
  t.color=t.color||'';
  t.note=t.note||'';
  t.doneAt=t.doneAt||'';
  t.source=t.source||'';
  t.product=t.product||t.text||'';
  t.children=Array.isArray(t.children)?t.children.map(function(c){
    return {text:c.text||'',status:STATUSES.indexOf(c.status)>=0?c.status:'待办',
            doneAt:c.doneAt||'',createdAt:c.createdAt||'',urgent:!!c.urgent};
  }):[];
  return t;
}

/* ---------- 产品表：简写 -> 完整型号 ---------- */
function splitAlias(s){
  return String(s||'').split(/[,，;；、\s]+/).filter(function(x){return x;});
}
function resolveProduct(v){
  v=String(v||'').trim();
  if(!v)return '';
  var ps=state.products||[];
  var i,j,als,full;
  for(i=0;i<ps.length;i++){
    full=String(ps[i].full||'').trim();
    if(!full)continue;
    if(v.toLowerCase()===full.toLowerCase())return full;
    als=splitAlias(ps[i].short);
    for(j=0;j<als.length;j++){if(v.toLowerCase()===als[j].toLowerCase())return full;}
  }
  if(v.length>=3){
    for(i=0;i<ps.length;i++){
      full=String(ps[i].full||'').trim();
      if(full&&full.toLowerCase().indexOf(v.toLowerCase())>=0)return full;
    }
  }
  return v;
}
function expandProduct(text){
  var out=String(text||'');
  var hit='';
  (state.products||[]).forEach(function(p){
    var full=String(p.full||'').trim();
    if(!full)return;
    // 长别名优先，避免 5083 先命中把 5083A 替换成 HL5083AA
    splitAlias(p.short).sort(function(a,b){return b.length-a.length;}).forEach(function(a){
      if(out.indexOf(a)>=0){
        if(out.indexOf(full)<0)out=out.split(a).join(full);
        if(!hit)hit=full;
      }
    });
    if(!hit&&out.indexOf(full)>=0)hit=full;
  });
  return {text:out,product:hit};
}
/* 型号归一化：忽略大小写与非字母数字，用于识别「HL5085的PCB」与「HL5085PCB」是同一个型号 */
function normProd(s){return String(s||'').replace(/[^a-zA-Z0-9]/g,'').toLowerCase();}
/* 剥离任务名里的型号前缀，返回纯内容（用于换型号时重写标题） */
function stripProduct(text,product){
  text=String(text||'').trim();
  product=String(product||'').trim();
  if(!product)return text;
  var idx=text.toLowerCase().indexOf(product.toLowerCase());
  if(idx<0){
    // 精确匹配不上时，认「xxx - 」这种手写前缀（可能是带「的」等字符的近似写法）
    var pm=/^([^\s，,：:、。]{2,24})\s*[-－—–]\s*/.exec(text);
    if(pm&&normProd(pm[1])===normProd(product))return String(text.slice(pm[0].length)).trim()||text;
    return text;
  }
  var rest=idx===0?text.slice(product.length):text.slice(0,idx)+text.slice(idx+product.length);
  rest=String(rest).replace(/^[\s，,：:、。\-－—–]+/,'').replace(/^的/,'').trim();
  return rest||text;
}
/* 换型号：先剥掉旧型号，再按新型号重写标题 */
function retitle(text,oldP,newP){
  var body=stripProduct(text,oldP);
  if(!newP)return body;
  return formatTitle(body,newP);
}
/* 按产品表把全部任务名重写一遍（别名展开 + 型号前置） */
function refreshNames(){
  pushUndo();
  var n=0;
  state.tasks.forEach(function(t){
    var oldP=t.product||'';
    var body=stripProduct(t.text,oldP);
    var x=expandProduct(body);
    var np=x.product||resolveProduct(oldP)||oldP;
    var nt=np?formatTitle(x.text,np):x.text;
    if(nt!==t.text||np!==t.product){t.text=nt;t.product=np;n++;}
  });
  groupEdit=null;
  markDirty();refreshAll();
  toast(n?('已刷新 '+n+' 条任务名'):'任务名已是最新格式');
}
/* 把一个产品组的型号整体改名，并同步重写该组所有任务名 */
function updateGroupProduct(oldP,rawNew){
  if(oldP==='未指定型号')oldP='';
  var newP=String(rawNew||'').trim();
  if(newP==='未指定型号')newP='';
  if(newP)newP=resolveProduct(newP);
  pushUndo();
  var n=0;
  state.tasks.forEach(function(t){
    if((t.product||'')!==oldP)return;
    t.text=retitle(t.text,oldP,newP);
    t.product=newP;
    n++;
  });
  groupEdit=null;
  markDirty();refreshAll();
  toast('已把 '+n+' 条任务归到「'+(newP||'未指定型号')+'」');
}

/* 任务名统一格式：产品型号 - 任务内容（幂等，重复调用不会叠加前缀） */
function formatTitle(text,product){
  text=String(text||'').trim();
  product=String(product||'').trim();
  if(!product)return text;
  if(!text)return product;
  var idx=text.toLowerCase().indexOf(product.toLowerCase());
  var rest='';
  if(idx===0){
    rest=text.slice(product.length);
  }else if(idx>0){
    var before=text.slice(0,idx).replace(/[\s，,：:、。]+$/,'');
    var after=text.slice(idx+product.length);
    rest=before+after;
  }else{
    // 没有精确匹配：认「近似型号 - 」这种手写前缀，避免出现「型号 - 型号 - 内容」双重前缀
    var pm=/^([^\s，,：:、。]{2,24})\s*[-－—–]\s*/.exec(text);
    rest=(pm&&normProd(pm[1])===normProd(product))?text.slice(pm[0].length):text;
  }
  // 去掉残留的分隔符（含已有的「 - 」前缀，保证重复调用不会叠加）
  rest=String(rest).replace(/^[\s，,：:、。\-－—–]+/,'').replace(/^的/,'').trim();
  if(!rest)return product;
  return product+' - '+rest;
}

function renderProductOptions(){
  var dl=$('prodList');
  if(!dl)return;
  var h='';
  (state.products||[]).forEach(function(p){
    if(p.full)h+='<option value="'+esc(p.full)+'">'+esc(p.note||'')+'</option>';
  });
  dl.innerHTML=h;
  var c=$('prodCnt');
  if(c)c.textContent=(state.products||[]).length;
}
function loadProducts(){
  apiFetch(apiUrl('/products')).then(function(r){return r.json();}).then(function(j){
    if(disposed)return;
    state.products=(j&&j.products)||[];
    renderProductOptions();
    refreshAll();
  }).catch(function(){if(disposed)return;state.products=[];renderProductOptions();});
}
function saveProducts(){
  apiFetch(apiUrl('/products'),{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({products:state.products})})
  .then(function(r){return r.json();})
  .then(function(j){
    if(disposed)return;
    if(j&&j.ok){toast('产品表已保存 · '+j.count+' 条');renderProductOptions();}
    else toast('产品表保存失败');
  })
  .catch(function(){if(disposed)return;toast('产品表保存失败：后端服务未响应');});
}
function findTask(id){
  for(var i=0;i<state.tasks.length;i++){if(state.tasks[i].id===id)return state.tasks[i];}
  return null;
}
function isOverdue(t){
  if(!t.due||t.status==='已完成')return false;
  return t.due<today();
}
function dueLabel(t){
  if(!t.due)return '';
  if(t.status==='已完成')return '';
  var d=t.due;
  if(d===today())return '今天到期';
  var diff=Math.round((new Date(d+'T00:00:00')-new Date(today()+'T00:00:00'))/86400000);
  if(diff<0)return '逾期'+Math.abs(diff)+'天';
  if(diff===1)return '明天到期';
  return d.slice(5)+' 到期';
}

/* ---------- 计算层 ---------- */
function calcProgress(t){
  if(!t.children.length)return t.status==='已完成'?1:0;
  var n=0;t.children.forEach(function(c){if(c.status==='已完成')n++;});
  return n/t.children.length;
}
function isTodayTask(t){
  var td=today();
  if(t.due===td)return true;
  if(isOverdue(t))return true;
  if(t.status==='进行中')return true;
  if(t.priority==='高'&&t.status!=='已完成')return true;
  if(t.doneAt===td)return true;
  return (t.children||[]).some(function(c){
    return c.doneAt===td || c.createdAt===td || (c.urgent && c.status!=='已完成');
  });
}
function calcStats(){
  var s={all:state.tasks.length,done:0,rate:0,today:0};
  state.tasks.forEach(function(t){
    if(t.status==='已完成')s.done++;
    if(isTodayTask(t))s.today++;
  });
  s.rate=s.all?Math.round(s.done/s.all*100):0;
  return s;
}
function focusList(){
  var out=[];
  state.tasks.forEach(function(t,i){
    if(t.status==='已完成')return;
    (t.children||[]).forEach(function(c,ci){
      if(c.urgent&&c.status!=='已完成')out.push({i:i,t:t,kind:'urgent',ci:ci,c:c});
    });
    if(isOverdue(t)){out.push({i:i,t:t,kind:'over'});return;}
    if(t.due===today()){out.push({i:i,t:t,kind:'today'});return;}
    if(t.priority==='高'){out.push({i:i,t:t,kind:'high'});}
  });
  out.sort(function(a,b){
    var o={urgent:0,over:1,today:2,high:3};
    return (o[a.kind]==null?9:o[a.kind])-(o[b.kind]==null?9:o[b.kind]);
  });
  return out;
}
function visibleTasks(){
  var kw=keyword.trim().toLowerCase();
  var out=[];
  state.tasks.forEach(function(t,i){
    var open=(t.status!=='已完成');
    var ok=true;
    if(filter==='open')ok=open;
    else if(filter==='done')ok=!open;
    else if(filter==='today')ok=isTodayTask(t);
    if(ok&&hideDone&&filter!=='done'&&filter!=='today'&&!open)ok=false;
    if(ok&&kw){
      var hit=(t.text||'').toLowerCase().indexOf(kw)>=0||(t.note||'').toLowerCase().indexOf(kw)>=0;
      if(!hit){t.children.forEach(function(c){if((c.text||'').toLowerCase().indexOf(kw)>=0)hit=true;});}
      ok=hit;
    }
    if(ok)out.push({i:i,t:t});
  });
  return out;
}

/* ---------- 数据层 ---------- */
function pushUndo(){
  undoStack.push(JSON.stringify(state.tasks));
  if(undoStack.length>20)undoStack.shift();
}
function markDirty(){
  setSync('保存中…');
  clearTimeout(saveTimer);
  saveTimer=setTimeout(save,400);
}
function save(){
  apiFetch(apiUrl('/state'),{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({tasks:state.tasks,meta:state.meta,sources:state.sources})})
  .then(function(r){return r.json();})
  .then(function(j){
    if(disposed)return;
    if(j&&j.ok){setSync('已同步 md · '+nowTime());hideOffline();}
    else {setSync('保存失败');toast('保存失败：'+(j&&j.error||'未知错误'));}
  })
  .catch(function(){
    if(disposed)return;
    setSync('未连接服务');
    showOffline();
    toast('改动没能保存：后端服务未响应');
  });
}
function load(){
  apiFetch(apiUrl('/state')).then(function(r){return r.json();}).then(function(j){
    if(disposed)return;
    state.tasks=(j.tasks||[]).map(normalize);
    state.meta=j.meta||{};
    state.sources=j.sources||[];
    state.tasks.forEach(function(t){if(!t.id)t.id=newId();});
    setSync('已同步 md · '+nowTime());
    hideOffline();
    loadProducts();
    refreshAll();
  })  .catch(function(){
    if(disposed)return;
    setSync('未连接服务');
    state.tasks=[];
    showOffline();
    refreshAll();
  });
}

/* ---------- 操作（事件层，改数据后统一 refreshAll） ---------- */
function addTask(text,prod,atStart){
  pushUndo();
  var x=expandProduct(text);
  var product=resolveProduct(prod)||prod||x.product;
  if(!product){
    var pm=/^([^\s，,：:、。]{2,24})\s*[-－—–]\s*(.+)$/.exec(text);
    if(pm){
      product=resolveProduct(pm[1])||pm[1];
    }else{
      product=text;
    }
  }
  var t=normalize({id:newId(),text:formatTitle(x.text,product),product:product,status:'待办',priority:'中',due:'',color:'',note:'',doneAt:'',source:'界面新增',children:[]});
  if(atStart && product){
    var idx=-1;
    for(var i=0;i<state.tasks.length;i++){
      if((state.tasks[i].product||'')===product){ idx=i; break; }
    }
    if(idx>=0){
      state.tasks.splice(idx,0,t);
    }else{
      state.tasks.push(t);
    }
  }else if(product){
    var lastIdx=-1;
    for(var i=0;i<state.tasks.length;i++){
      if((state.tasks[i].product||'')===product){ lastIdx=i; }
    }
    if(lastIdx>=0){
      state.tasks.splice(lastIdx+1,0,t);
    }else{
      state.tasks.push(t);
    }
  }else{
    state.tasks.push(t);
  }
  selectedId=t.id;
  markDirty();refreshAll();
}
function addChild(id,text){
  var t=findTask(id);if(!t)return;
  pushUndo();
  t.children.push({text:text,status:'待办',doneAt:'',createdAt:today(),urgent:false});
  markDirty();refreshAll();
}
function toggleTask(id){
  var t=findTask(id);if(!t)return;
  pushUndo();
  if(t.status==='已完成'){
    t.status='待办';t.doneAt='';
  }else{
    t.status='已完成';t.doneAt=today();
    t.children.forEach(function(c){if(c.status!=='已完成'){c.status='已完成';c.doneAt=today();}});
  }
  markDirty();refreshAll();
}
function toggleChild(id,ci){
  var t=findTask(id);if(!t||!t.children[ci])return;
  var c=t.children[ci];
  pushUndo();
  if(c.status==='已完成'){c.status='待办';c.doneAt='';}
  else{c.status='已完成';c.doneAt=today();}
  var all=t.children.length>0&&t.children.every(function(x){return x.status==='已完成';});
  if(all&&t.status!=='已完成'){t.status='已完成';t.doneAt=today();}
  markDirty();refreshAll();
}
function toggleUrgent(id,ci){
  var t=findTask(id);if(!t||!t.children[ci])return;
  pushUndo();
  var c=t.children[ci];
  c.urgent=!c.urgent;
  markDirty();refreshAll();
  toast(c.urgent?'已标记紧急 · 已列进「今天要处理」':'已取消紧急');
}
function delTask(id){
  var t=findTask(id);if(!t)return;
  if(!confirm('确定删除大项「'+(t.text||'未命名')+'」？\n含 '+t.children.length+' 个子任务。删除后可用「撤销」恢复。'))return;
  pushUndo();
  state.tasks=state.tasks.filter(function(x){return x.id!==id;});
  if(selectedId===id)selectedId=null;
  markDirty();refreshAll();
}
function delChild(id,ci){
  var t=findTask(id);if(!t||!t.children[ci])return;
  if(!confirm('确定删除子任务「'+t.children[ci].text+'」？'))return;
  pushUndo();
  t.children.splice(ci,1);
  markDirty();refreshAll();
}
/* 拖拽排序：把 src 放到 target 的前面或后面（after=true 放后面） */
function reorderTask(srcId,targetId,after){
  if(srcId===targetId)return;
  var from=-1,to=-1;
  state.tasks.forEach(function(t,i){if(t.id===srcId)from=i;if(t.id===targetId)to=i;});
  if(from<0||to<0)return;
  var src=state.tasks[from],tgt=state.tasks[to];
  pushUndo();
  // 分组视图下拖到别的型号组 = 改归属型号，并重写任务名前缀
  if((src.product||'')!==(tgt.product||'')){
    src.text=retitle(src.text,src.product,tgt.product);
    src.product=tgt.product||'';
  }
  var item=state.tasks.splice(from,1)[0];
  state.tasks.forEach(function(t,i){if(t.id===targetId)to=i;});
  state.tasks.splice(after?to+1:to,0,item);
  markDirty();refreshAll();
}
function reorderChild(srcId,srcCi,targetId,targetCi,after){
  var st=findTask(srcId),tt=findTask(targetId);
  if(!st||!tt)return;
  var item=st.children[srcCi];
  if(!item)return;
  if(st===tt&&srcCi===targetCi)return;
  pushUndo();
  var to=targetCi;
  st.children.splice(srcCi,1);
  if(st===tt&&srcCi<to)to--;
  tt.children.splice(after?to+1:to,0,item);
  markDirty();refreshAll();
}
function reorderGroup(srcProd,targetProd,after){
  var norm=function(p){return (p==='未指定型号'||!p)?'':p;};
  var sp=norm(srcProd), tp=norm(targetProd);
  if(sp===tp)return;
  var srcTasks=[], remainingTasks=[];
  state.tasks.forEach(function(t){
    if((t.product||'')===sp) srcTasks.push(t);
    else remainingTasks.push(t);
  });
  if(!srcTasks.length)return;
  var firstIdx=-1, lastIdx=-1;
  remainingTasks.forEach(function(t,i){
    if((t.product||'')===tp){
      if(firstIdx===-1)firstIdx=i;
      lastIdx=i;
    }
  });
  pushUndo();
  var insertIdx;
  if(firstIdx===-1){
    insertIdx=remainingTasks.length;
  }else{
    insertIdx=(!after)?firstIdx:(lastIdx+1);
  }
  remainingTasks.splice.apply(remainingTasks,[insertIdx,0].concat(srcTasks));
  state.tasks=remainingTasks;
  markDirty();refreshAll();
  toast('已调整「'+(sp||'未指定型号')+'」的位置');
}
function setColor(id,v){
  var t=findTask(id);if(!t)return;
  pushUndo();
  t.color=v;
  markDirty();refreshAll();
}
function setPriority(id,v){
  var t=findTask(id);if(!t)return;
  pushUndo();t.priority=v;markDirty();refreshAll();
}
function setStatus(id,v){
  var t=findTask(id);if(!t)return;
  pushUndo();
  t.status=v;
  t.doneAt=(v==='已完成')?today():'';
  markDirty();refreshAll();
}
function setDue(id,v){
  var t=findTask(id);if(!t)return;
  pushUndo();t.due=v;markDirty();refreshAll();
}
function setNote(id,v){
  var t=findTask(id);if(!t)return;
  pushUndo();t.note=v;markDirty();refreshAll();
}
function saveEdit(id,ci,val){
  val=(val||'').trim();
  var t=findTask(id);if(!t)return;
  pushUndo();
  if(ci<0){if(val)t.text=t.product?formatTitle(val,t.product):val;}
  else{if(val)t.children[ci].text=val;}
  edit={id:null,ci:-1};
  markDirty();refreshAll();
}
function undo(){
  if(!undoStack.length){toast('没有可撤销的操作');return;}
  state.tasks=JSON.parse(undoStack.pop());
  state.tasks=state.tasks.map(normalize);
  markDirty();refreshAll();toast('已撤销');
}
function fromMd(){
  if(!confirm('将用「任务清单.md」的内容覆盖界面数据。\nmd 里没有的字段（来源、颜色等）会保留原值。继续？'))return;
  apiFetch(apiUrl('/from-md'),{method:'POST'}).then(function(r){return r.json();}).then(function(j){
    if(disposed)return;
    if(j&&j.ok){load();toast('已从 md 回灌 '+j.count+' 条');}
    else toast('回灌失败：'+(j&&j.error||'未知错误'));
  }).catch(function(){if(disposed)return;toast('回灌失败：服务未响应');});
}
function exportJson(){
  var blob=new Blob([JSON.stringify({version:1,updatedAt:new Date().toISOString().slice(0,19),sources:state.sources,meta:state.meta,tasks:state.tasks},null,2)],{type:'application/json'});
  var a=document.createElement('a');
  a.href=URL.createObjectURL(blob);
  a.download='task-ledger-备份-'+today()+'.json';
  a.click();
  setTimeout(function(){URL.revokeObjectURL(a.href);},1000);
  toast('已导出备份');
}
function importJson(file){
  var fr=new FileReader();
  fr.onload=function(){
    try{
      var j=JSON.parse(fr.result);
      if(!j||!Array.isArray(j.tasks))throw new Error('文件格式不对');
      if(!confirm('导入将覆盖当前 '+state.tasks.length+' 条任务，确定继续？'))return;
      pushUndo();
      state.tasks=j.tasks.map(normalize);
      state.meta=j.meta||state.meta;
      state.sources=j.sources||state.sources;
      markDirty();refreshAll();toast('已导入 '+state.tasks.length+' 条');
    }catch(e){toast('导入失败：'+e.message);}
  };
  fr.readAsText(file);
}
function weekRange(){
  var d=new Date();
  var day=(d.getDay()+6)%7;
  var mon=new Date(d.getTime()-day*86400000);
  return {s:fmtDate(mon),e:fmtDate(d)};
}
/* 一条任务「下一步要做的事」：紧急未完成子任务优先，其次第一条未完成，最后回退到大项本身 */
function nextStepOf(t){
  var urgent='',first='';
  (t.children||[]).forEach(function(c){
    if(c.status==='已完成')return;
    if(c.urgent&&!urgent)urgent=c.text;
    if(!first)first=c.text;
  });
  return urgent||first||stripProduct(t.text||'',t.product||'')||t.text||'(未命名)';
}
function reportText(){
  var r=weekRange();
  /* 统计口径：以「子任务完成时间」落在周一~今天为准；
     大项本周内闭环但其子任务没有完成时间的，按大项记一条 */
  var groups={},order=[],doneCnt=0,closeCnt=0,childCovered={};
  state.tasks.forEach(function(t){
    var prod=t.product||'未指定型号';
    (t.children||[]).forEach(function(c){
      if(c.status!=='已完成'||!c.doneAt)return;
      if(c.doneAt<r.s||c.doneAt>r.e)return;
      if(!groups[prod]){groups[prod]=[];order.push(prod);}
      groups[prod].push({text:c.text,d1:shortDate(c.createdAt),d2:shortDate(c.doneAt)});
      doneCnt++;childCovered[t.id]=true;
    });
  });
  state.tasks.forEach(function(t){
    if(t.status!=='已完成'||!t.doneAt)return;
    if(t.doneAt<r.s||t.doneAt>r.e)return;
    closeCnt++;
    if(childCovered[t.id])return;
    var prod=t.product||'未指定型号';
    if(!groups[prod]){groups[prod]=[];order.push(prod);}
    groups[prod].push({text:stripProduct(t.text||'',t.product||'')||t.text,d1:'',d2:shortDate(t.doneAt)});
    doneCnt++;
  });

  var doing=[],block=[];
  state.tasks.forEach(function(t){
    if(t.status==='已完成')return;
    if(t.status==='阻塞')block.push(t);
    else doing.push(t);
  });

  var L=[];
  L.push('工作周报 '+r.s+' ~ '+r.e);
  L.push('');
  var summary='本周完成 '+doneCnt+' 项';
  if(order.length)summary+='，涉及 '+order.length+' 个产品（'+order.join('、')+'）';
  if(closeCnt)summary+='，闭环大项 '+closeCnt+' 个';
  if(doing.length)summary+='；在跟 '+doing.length+' 项';
  if(block.length)summary+='，阻塞 '+block.length+' 项';
  L.push('【摘要】'+summary+'。');
  L.push('');

  L.push('一、本周完成明细');
  if(!doneCnt)L.push('  （本周暂无完成记录）');
  order.forEach(function(prod){
    var items=groups[prod];
    L.push('【'+prod+'】'+items.length+' 项');
    items.forEach(function(it){
      L.push('  · '+it.text+(it.d2?'　'+(it.d1?it.d1+'---':'')+it.d2:''));
    });
  });
  L.push('');

  L.push('二、进行中 / 待跟进（'+doing.length+' 项）');
  if(!doing.length)L.push('  （无）');
  doing.forEach(function(t){
    var left=(t.children||[]).filter(function(c){return c.status!=='已完成';}).length;
    L.push('  · '+t.text+'　→ '+nextStepOf(t)+(left?'（剩 '+left+' 步）':'（待收尾）'));
  });
  L.push('');

  L.push('三、阻塞 / 风险（'+block.length+' 项）');
  if(!block.length)L.push('  （无）');
  block.forEach(function(t){L.push('  · '+t.text+(t.note?'　'+t.note:''));});
  return L.join('\n');
}

/* ---------- 弹窗 ---------- */
function openModal(html){
  var m=$('modal');
  if(!m)return;
  m.innerHTML='<div class="mbox">'+html+'</div>';
  m.classList.remove('hidden');
  var k=$('mask');if(k)k.classList.remove('hidden');
  m.style.top=(scroller.scrollTop+40)+'px';
}
function closeModal(){
  var m=$('modal'),k=$('mask');
  if(m){m.classList.add('hidden');m.innerHTML='';}
  if(k)k.classList.add('hidden');
}
function openEditModal(id){
  var t=findTask(id);if(!t)return;
  var h='';
  h+='<div class="row" style="margin-bottom:10px"><strong style="font-size:15px">编辑任务</strong><span class="spacer"></span><button class="sm" data-mact="close">关闭</button></div>';
  h+='<div style="margin-bottom:10px"><div class="tiny muted" style="margin-bottom:4px">任务内容</div><textarea id="mText" rows="2">'+esc(t.text)+'</textarea></div>';
  h+='<div style="margin-bottom:10px"><div class="tiny muted" style="margin-bottom:4px">备注 / 上下文（相关人、进展）</div><textarea id="mNote" rows="2">'+esc(t.note)+'</textarea></div>';
  h+='<div style="margin-bottom:10px"><div class="tiny muted" style="margin-bottom:4px">产品型号（可写简写，如 5083 → HL5083A）</div><input id="mProd" list="prodList" value="'+esc(t.product||'')+'" placeholder="留空也行"></div>';
  h+='<div class="row" style="margin-bottom:10px">';
  h+='<div style="flex:1;min-width:120px"><div class="tiny muted" style="margin-bottom:4px">状态</div><select id="mStatus">';
  STATUSES.forEach(function(s){h+='<option'+(s===t.status?' selected':'')+'>'+s+'</option>';});
  h+='</select></div>';
  h+='<div style="flex:1;min-width:110px"><div class="tiny muted" style="margin-bottom:4px">优先级</div><select id="mPrio">';
  PRIOS.forEach(function(s){h+='<option'+(s===t.priority?' selected':'')+'>'+s+'</option>';});
  h+='</select></div>';
  h+='<div style="flex:1;min-width:150px"><div class="tiny muted" style="margin-bottom:4px">截止日期</div><input type="date" id="mDue" value="'+esc(t.due)+'"></div>';
  h+='</div>';
  h+='<div style="margin-bottom:12px"><div class="tiny muted" style="margin-bottom:4px">字体颜色</div><div class="swatches" id="mSw">';
  COLORS.forEach(function(c){
    h+='<div class="sw" data-mcolor="'+c.v+'" style="background:'+c.v+(t.color===c.v?';outline:2px solid #2F6FD0':'')+'">'+esc(c.n)+'</div>';
  });
  h+='</div></div>';
  h+='<div class="row"><button class="primary" data-mact="save" data-id="'+esc(id)+'">保存</button><button data-mact="close">取消</button></div>';
  openModal(h);
}
function openProductsModal(){
  var h='';
  h+='<div class="row" style="margin-bottom:10px"><strong style="font-size:15px">产品表</strong><span class="spacer"></span><button class="sm" data-mact="padd">+ 新增一行</button><button class="sm" data-mact="close">关闭</button></div>';
  h+='<div class="tiny muted" style="margin-bottom:8px">「简写」可填多个，用逗号分隔。以后只说 5083 会自动展开成完整型号。</div>';
  h+='<table class="ptable"><thead><tr><th style="width:32%">简写 / 别名</th><th style="width:28%">完整型号</th><th>备注（客户 / 项目）</th><th style="width:34px"></th></tr></thead><tbody id="pBody">';
  (state.products||[]).forEach(function(p,i){
    h+='<tr>';
    h+='<td><input data-pk="short" value="'+esc(p.short)+'" placeholder="5083,5083A"></td>';
    h+='<td><input data-pk="full" value="'+esc(p.full)+'" placeholder="HL5083A"></td>';
    h+='<td><input data-pk="note" value="'+esc(p.note)+'" placeholder="客户 / 项目"></td>';
    h+='<td><button class="sm" data-mact="pdel" data-pi="'+i+'" title="删除本行">×</button></td>';
    h+='</tr>';
  });
  h+='</tbody></table>';
  h+='<div class="row" style="margin-top:12px"><button class="primary" data-mact="psave">保存产品表</button><button data-mact="close">取消</button></div>';
  openModal(h);
}
function readProductRows(){
  var body=$('pBody');
  var rows=body?body.querySelectorAll('tr'):[];
  var out=[];
  for(var i=0;i<rows.length;i++){
    var get=function(k){var el=rows[i].querySelector('[data-pk="'+k+'"]');return el?el.value.trim():'';};
    var old=(state.products||[])[i]||{};
    out.push({id:old.id||('P-'+String(i+1).padStart(3,'0')),short:get('short'),full:get('full'),note:get('note')});
  }
  return out.filter(function(p){return p.full||p.short;});
}
function openReportModal(){
  var h='<div class="row" style="margin-bottom:10px"><strong style="font-size:15px">本周工作汇总</strong><span class="spacer"></span><button class="sm" data-mact="copy">复制</button><button class="sm" data-mact="close">关闭</button></div>';
  h+='<textarea id="mReport" rows="16" style="font-size:13px;line-height:1.7">'+esc(reportText())+'</textarea>';
  openModal(h);
}

/* ---------- 渲染层（互相不调用，只由 refreshAll 调度） ---------- */
function renderChips(){
  var s=calcStats();
  var dc=$('doneCnt');if(dc)dc.textContent=s.done;
  var h='';
  FILTERS.forEach(function(f){
    var n=s.all;
    if(f.k==='open')n=s.all-s.done;
    else if(f.k==='done')n=s.done;
    else if(f.k==='today')n=s.today;
    h+='<div class="chip'+(filter===f.k?' on':'')+'" data-f="'+f.k+'">'+f.n+' '+n+'</div>';
  });
  var fc=$('filterChips');if(fc)fc.innerHTML=h;
}
function renderFocus(){
  var box=$('focusBox');
  if(!box)return;
  var list=focusList();
  if(!list.length){box.innerHTML='';return;}
  if(!showFocus){
    // 收起态：整条横条就是开关，点一下展开（不再有「展开」按键）
    var m='<div class="focusmini" data-act="focustoggle" title="单击展开「今天要处理」">';
    m+='<svg width="13" height="13" viewBox="0 0 16 16" fill="none"><path d="M6 4l4 4-4 4" stroke="#A32D2D" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>';
    m+='今天要处理 · '+list.length+' 项</div>';
    box.innerHTML=m;
    return;
  }
  var h='<div class="focus"><div class="ftitle" data-act="focustoggle" title="单击收起「今天要处理」">';
  h+='<svg width="14" height="14" viewBox="0 0 16 16" fill="none"><path d="M8 1.8L1.5 14h13L8 1.8z" stroke="#A32D2D" stroke-width="1.4" stroke-linejoin="round"/><path d="M8 6.4v3.4" stroke="#A32D2D" stroke-width="1.4" stroke-linecap="round"/><circle cx="8" cy="11.6" r=".8" fill="#A32D2D"/></svg>';
  h+='今天要处理 · '+list.length+' 项</div>';
  list.forEach(function(o){
    var t=o.t;
    var tag,label;
    if(o.kind==='urgent'){
      tag='<span class="badge ovd">紧急</span>';
      label=(t.product?t.product+' - ':'')+o.c.text;
    }else{
      tag=o.kind==='over'?'<span class="badge ovd">逾期</span>':(o.kind==='today'?'<span class="badge st-doing">今天到期</span>':'<span class="badge p-high">高优先</span>');
      label=t.text;
    }
    h+='<div class="fitem">'+tag;
    h+='<span class="t" data-act="goto" data-id="'+esc(t.id)+'" style="'+(t.color?'color:'+t.color:'')+'">'+esc(label)+'</span>';
    if(o.kind!=='urgent'&&t.due)h+='<span class="tiny muted">'+esc(dueLabel(t))+'</span>';
    if(o.kind==='urgent')h+='<button class="sm" data-act="cfinish" data-id="'+esc(t.id)+'" data-ci="'+o.ci+'">完成</button>';
    else h+='<button class="sm" data-act="finish" data-id="'+esc(t.id)+'">完成</button>';
    h+='</div>';
  });
  h+='</div>';
  box.innerHTML=h;
}
function taskHtml(t,i){
  var done=t.status==='已完成';
  var p=calcProgress(t);
  var col=t.color?'color:'+t.color:'';
  var h='<div class="task'+(selectedId===t.id?' sel':'')+(done?' isdone':'')+'" data-id="'+esc(t.id)+'" draggable="true" data-drag="task">';
  h+='<div class="thead">';
  h+='<span class="handle" title="按住上下拖动可调整顺序">'+HANDLE+'</span>';
  h+='<button class="ck'+(done?' on':'')+'" data-act="toggle" data-id="'+esc(t.id)+'" title="标记完成">'+(done?'<svg width="12" height="12" viewBox="0 0 16 16"><path d="M3.5 8.4l3 3 6-6.6" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>':'')+'</button>';
  h+='<span class="badge p-'+(t.priority==='高'?'high':t.priority==='中'?'mid':'low')+'" title="优先级：'+t.priority+'">'+t.priority+'</span>';
  h+='<span class="num">'+(i+1)+'.</span>';
  if(edit.id===t.id&&edit.ci<0){
    h+='<input class="txt" data-role="edit" data-id="'+esc(t.id)+'" data-ci="-1" value="'+esc(t.text)+'">';
  }else{
    h+='<span class="txt'+(done?' done':'')+'" style="'+col+'" data-act="edit" data-id="'+esc(t.id)+'" data-ci="-1" title="单击展开/收起子任务，双击改文字">'+esc(t.text||'(空)')+'</span>';
  }
  h+='<span class="ops">';
  h+='<button class="icon" data-act="addchild" data-id="'+esc(t.id)+'" title="加子任务"><svg width="15" height="15" viewBox="0 0 16 16" fill="none"><path d="M8 3.5v9M3.5 8h9" stroke="#5F5E5A" stroke-width="1.5" stroke-linecap="round"/></svg></button>';
  h+='<button class="icon" data-act="color" data-id="'+esc(t.id)+'" title="字体颜色"><svg width="15" height="15" viewBox="0 0 16 16"><rect x="1.5" y="1.5" width="13" height="13" rx="3" fill="'+(t.color||'#B9B9B0')+'"/></svg></button>';
  h+='<button class="icon" data-act="editall" data-id="'+esc(t.id)+'" title="编辑详情"><svg width="15" height="15" viewBox="0 0 16 16" fill="none"><path d="M11.2 2.6l2.2 2.2-8 8-3 .8.8-3 8-8z" stroke="#5F5E5A" stroke-width="1.3" stroke-linejoin="round"/></svg></button>';
  h+='<button class="icon" data-act="del" data-id="'+esc(t.id)+'" title="删除"><svg width="15" height="15" viewBox="0 0 16 16" fill="none"><path d="M3.5 4.5h9M6.5 4.5V3h3v1.5M4.8 4.5l.6 8h5.2l.6-8" stroke="#A32D2D" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"/></svg></button>';
  h+='</span></div>';

  h+='<div class="meta">';
  if(t.status!=='待办'||done)h+='<span class="badge '+(done?'st-done':t.status==='进行中'?'st-doing':'st-block')+'">'+esc(t.status)+'</span>';
  if(t.due)h+='<span class="tiny '+(isOverdue(t)?'ovd':'muted')+'">'+esc(dueLabel(t)||t.due)+'</span>';
  if(t.doneAt)h+='<span class="tiny muted">完成于 '+esc(t.doneAt)+'</span>';
  if(t.color)h+='<span class="tiny muted">'+esc(colorName(t.color))+'字</span>';
  h+='</div>';

  if(taskOpen(t.id)&&t.note)h+='<div class="note">'+esc(t.note)+'</div>';

  t.children.forEach(function(c,ci){
    var editing=(edit.id===t.id&&edit.ci===ci);
    if(!taskOpen(t.id)&&!editing)return;
    if(hideDone&&filter!=='done'&&filter!=='today'&&c.status==='已完成'&&!editing)return;
    var cd=c.status==='已完成';
    h+='<div class="child'+(cd?' cdone':'')+(c.urgent?' urg':'')+(selChild.id===t.id&&selChild.ci===ci?' sel':'')+'" draggable="true" data-drag="child" data-id="'+esc(t.id)+'" data-ci="'+ci+'">';
    h+='<span class="handle" style="height:18px;margin-top:0" title="按住上下拖动可调整顺序">'+HANDLE+'</span>';
    h+='<button class="ck'+(cd?' on':'')+'" style="width:15px;height:15px;min-height:15px;margin-top:0" data-act="ctoggle" data-id="'+esc(t.id)+'" data-ci="'+ci+'">'+(cd?'<svg width="10" height="10" viewBox="0 0 16 16"><path d="M3.5 8.4l3 3 6-6.6" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>':'')+'</button>';
    h+='<span class="cl">'+childLabel(ci)+')</span>';
    if(edit.id===t.id&&edit.ci===ci){
      h+='<input class="ct" data-role="edit" data-id="'+esc(t.id)+'" data-ci="'+ci+'" value="'+esc(c.text)+'" style="font-size:16px">';
    }else{
      h+='<span class="ct'+(cd?' done':'')+'" style="'+col+'" data-act="edit" data-id="'+esc(t.id)+'" data-ci="'+ci+'" title="单击选中，双击改文字">'+esc(c.text||'(空)')+'</span>';
    }
    if(cd&&c.doneAt){
      var d1=shortDate(c.createdAt),d2=shortDate(c.doneAt);
      h+='<span class="tiny muted" style="margin-left:6px;white-space:nowrap;flex-shrink:0" title="'+(c.createdAt?('开始 '+c.createdAt+' · 完成 '+c.doneAt):('完成 '+c.doneAt))+'">'
        +(d1?d1+'---':'')+d2+'</span>';
    }
    h+='<span class="ops">';
    h+='<button class="icon urg'+(c.urgent?' on':'')+'" style="width:26px;height:26px;min-height:26px" data-act="curg" data-id="'+esc(t.id)+'" data-ci="'+ci+'" title="'+(c.urgent?'取消紧急':'标记紧急 · 列进「今天要处理」')+'"><svg width="13" height="13" viewBox="0 0 16 16" fill="none"><path d="M8 3.2v6.2" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><circle cx="8" cy="12.4" r="1.1" fill="currentColor"/></svg></button>';
    h+='<button class="icon" style="width:26px;height:26px;min-height:26px" data-act="cdel" data-id="'+esc(t.id)+'" data-ci="'+ci+'" title="删除"><svg width="13" height="13" viewBox="0 0 16 16" fill="none"><path d="M3.5 4.5h9M6.5 4.5V3h3v1.5M4.8 4.5l.6 8h5.2l.6-8" stroke="#A32D2D" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"/></svg></button>';
    h+='</span></div>';
  });

  if(draft.childFor===t.id){
    h+='<div class="child"><span class="cl">'+childLabel(t.children.length)+')</span>';
    h+='<input class="ct" data-role="newchild" data-id="'+esc(t.id)+'" placeholder="子任务内容，回车保存" style="font-size:16px"></div>';
  }
  h+='</div>';
  return h;
}
/* 获取固定的产品排列顺序（由整体任务首次出现顺序决定，过滤和折叠均不改变相对位置） */
function getMasterProductOrder(){
  var order=[], seen={};
  state.tasks.forEach(function(t){
    var key=t.product||'';
    if(!seen[key]){seen[key]=true;order.push(key);}
  });
  var keys=order.filter(function(k){return k;});
  if(seen[''])keys.push('');
  return keys;
}
/* 按大项分组：严格遵循 getMasterProductOrder 顺序，保证显示全部与未完成切换时产品相对位置不变 */
function buildGroups(vis){
  var order=getMasterProductOrder();
  var map={};
  vis.forEach(function(v){
    var key=v.t.product||v.t.text||'';
    if(!map[key])map[key]={product:key,items:[]};
    map[key].items.push(v);
  });
  if(draft.task && draft.targetGroup){
    var targetP=draft.targetGroup;
    if(!map[targetP])map[targetP]={product:targetP,items:[]};
    if(order.indexOf(targetP)<0)order.push(targetP);
  }
  var result=[];
  order.forEach(function(k){
    if(map[k] && (map[k].items.length || (draft.task && draft.targetGroup===k))){
      result.push(map[k]);
    }
  });
  return result;
}
function groupHtml(g){
  var name=g.product||(g.items[0]&&g.items[0].t.text)||'其他';
  var dn=g.items.filter(function(v){return v.t.status==='已完成';}).length;
  var open=grpOpen(name);
  var h='<div class="grp'+(open?'':' closed')+'" draggable="'+(groupEdit===name?'false':'true')+'" data-drag="group" data-act="togglegroup" data-p="'+esc(name)+'" title="单击展开/收起，双击修改大项名；按住可拖动排序">';
  if(groupEdit===name){
    h+='<input class="gname" data-role="groupprod" data-p="'+esc(name)+'" value="'+esc(name)+'" style="font-size:14px">';
  }else{
    h+='<span class="gname">'+esc(name)+'</span>';
  }
  h+='<span class="gcount">'+g.items.length+' 项'+(dn?' · 完成 '+dn:'')+'</span>';
  if(!open){
    var nx=nextStep(g);
    if(nx)h+='<span class="gnext" title="这个大项下一个要做的子任务">下一步 · '+esc(nx)+'</span>';
  }else{
    // 展开时：最右侧显示一个 + 号，新增该大项名下的一个任务
    h+='<button class="icon gadd" draggable="false" data-act="addtask" data-p="'+esc(name)+'" title="在「'+esc(name)+'」下新增一个任务">'
      +'<svg width="15" height="15" viewBox="0 0 16 16" fill="none"><path d="M8 3v10M3 8h10" stroke="#1D6FB8" stroke-width="1.6" stroke-linecap="round"/></svg></button>';
  }
  h+='</div>';
  return h;
}
function renderList(){
  var box=$('listBox');
  if(!box)return;
  var vis=visibleTasks();
  var h='';
  // 顶部全局新增（未在特定大项右侧点击「+」时）
  if(draft.task && !draft.targetGroup){
    h+='<div class="addrow"><span class="num">+</span>';
    h+='<input data-role="newtask" placeholder="新增大项名称，回车保存" style="font-size:16px;flex:1;min-width:0">';
    h+='</div>';
  }
  var groups=buildGroups(vis);
  if(!groups.length && !(draft.task && draft.targetGroup)){
    h+='<div class="empty">没有符合条件的任务</div>';
  }else{
    groups.forEach(function(g){
      var name=g.product||(g.items[0]&&g.items[0].t.text)||'其他';
      // 正在编辑的任务所在组强制展开，避免改文字时行消失；在当前组新增任务也强制展开
      var force=g.items.some(function(v){return v.t.id===edit.id||draft.childFor===v.t.id;});
      if(draft.task && draft.targetGroup===name) force=true;
      h+=groupHtml(g);
      if(!grpOpen(name)&&!force)return;

      // 在该大项右侧点击「+」新增任务：紧跟在该大项名的下一行！
      if(draft.task && draft.targetGroup===name){
        h+='<div class="addrow" style="margin:6px 0 8px 10px"><span class="num">+</span>';
        h+='<input data-role="newtask" data-targetgroup="'+esc(name)+'" placeholder="在「'+esc(name)+'」下新增任务，回车保存" style="font-size:16px;flex:1;min-width:0">';
        h+='</div>';
      }

      g.items.forEach(function(v,gi){h+=taskHtml(v.t,gi);});
    });
  }
  box.innerHTML=h;
  var doneAll=state.tasks.filter(function(t){return t.status==='已完成';}).length;
  var lh=$('listHint');
  if(lh)lh.textContent='显示 '+vis.length+' / 共 '+state.tasks.length+' 条'+(hideDone&&doneAll?' · 已隐藏 '+doneAll+' 条已完成':'');
  var bc=$('btnCollapse'),bh=$('btnHideDone');
  if(bc){bc.className='chip'+(collapse?' on':'');bc.textContent=collapse?'展开':'折叠';}
  if(bh){bh.className='chip'+(hideDone?' on':'');bh.textContent=hideDone?'仅未完成':'显示全部';}
  var inp=box.querySelector('[data-role="newtask"]');
  if(inp)inp.focus();
  var ci2=box.querySelector('[data-role="newchild"]');
  if(ci2)ci2.focus();
  var ed=box.querySelector('[data-role="edit"]');
  if(ed){ed.focus();ed.select();}
  var gp=box.querySelector('[data-role="groupprod"]');
  if(gp){gp.focus();gp.select();}
}
function renderColorPanel(){
  var panel=$('colorPanel');
  if(!panel)return;
  var h='<div class="tiny muted" style="margin-bottom:6px">'+(selectedId?'应用到选中的任务':'先点选一条任务，再选颜色')+'</div>';
  h+='<div class="swatches">';
  COLORS.forEach(function(c){
    h+='<div class="sw" data-color="'+c.v+'" style="background:'+c.v+'">'+esc(c.n)+'</div>';
  });
  h+='</div>';
  panel.innerHTML=h;
}

function refreshAll(){
  renderChips();
  renderFocus();
  renderList();
  renderColorPanel();
  renderProductOptions();
}

/* ---------- 事件绑定（统一入口，改数据后调 refreshAll） ---------- */
function onListClick(e){
  var sw=e.target.closest('[data-color]');
  if(sw){return;}
  var el=e.target.closest('[data-act]');
  var taskEl=e.target.closest('.task');
  // 点输入框不触发行级动作（编辑中/新增中）
  if(e.target.tagName==='INPUT'||e.target.tagName==='TEXTAREA'){
    if(taskEl)selectedId=taskEl.getAttribute('data-id');
    return;
  }
  if(!el){
    if(taskEl){selectedId=taskEl.getAttribute('data-id');refreshAll();}
    return;
  }
  var act=el.getAttribute('data-act');
  var id=el.getAttribute('data-id');
  var ci=parseInt(el.getAttribute('data-ci'),10);
  switch(act){
    case 'toggle':toggleTask(id);break;
    case 'ctoggle':toggleChild(id,ci);break;
    case 'curg':toggleUrgent(id,ci);break;
    case 'finish':toggleTask(id);break;
    case 'cfinish':toggleChild(id,ci);break;
    case 'del':delTask(id);break;
    case 'cdel':delChild(id,ci);break;
    case 'focustoggle':showFocus=!showFocus;savePref();refreshAll();break;
    case 'addtask':{
      var gp=el.getAttribute('data-p')||'';
      draft.task=true;draft.childFor=null;draft.prod=gp;draft.targetGroup=gp;
      grpState[gp]=true;   // 展开当前产品组，让该产品名下新增框可见
      if(filter==='done')filter='open';
      refreshAll();
      break;
    }
    case 'addchild':{
      draft.childFor=id;draft.task=false;
      taskState[id]=true;                       // 展开这条任务的子步骤
      var pt=findTask(id);
      if(pt)grpState[pt.product||'未指定型号']=true;  // 展开所在产品组
      refreshAll();
      break;
    }
    case 'editall':openEditModal(id);break;
    // 单击：大项 = 展开/收起子步骤；子任务 = 选中。再点一次（双击）= 进入修改
    case 'edit':
      if(isDouble('e|'+id+'|'+ci)){enterEdit(id,ci);return;}
      if(ci<0){selectedId=id;toggleTaskOpen(id);}
      else{selectedId=id;selChild={id:id,ci:ci};}
      refreshAll();
      break;
    case 'togglegroup':{
      var pn=el.getAttribute('data-p')||'';
      if(isDouble('g|'+pn)){groupEdit=pn;refreshAll();return;}
      toggleGrp(pn);refreshAll();break;
    }
    case 'goto':{
      selectedId=id;
      var gt=findTask(id);
      if(gt){taskState[id]=true;grpState[gt.product||'未指定型号']=true;}
      if(findTask(id)&&findTask(id).status==='已完成'){hideDone=false;filter='all';}
      else if(filter==='done')filter='open';
      refreshAll();
      var target=boxQuery('.task[data-id="'+id+'"]');
      if(target)target.scrollIntoView({behavior:'smooth',block:'center'});
      break;
    }
    case 'color':
      selectedId=id;
      var t=findTask(id);
      if(t&&t.color){setColor(id,'');toast('已恢复默认字色');}
      else{
        renderColorPanel();
        var cp=$('colorPanel');if(cp)cp.classList.remove('hidden');
      }
      break;
    default:break;
  }
}
function boxQuery(sel){
  var box=$('listBox');
  return box?box.querySelector(sel):null;
}
function onListKeydown(e){
  var el=e.target;
  if(!el||!el.getAttribute)return;
  var role=el.getAttribute('data-role');
  if(role==='newtask'||role==='newprod'){
    if(e.key==='Enter'){
      var ti=boxQuery('[data-role="newtask"]');
      var pi2=boxQuery('[data-role="newprod"]');
      var v=ti?ti.value.trim():'';
      var pv=pi2?pi2.value.trim():'';
      var tg=ti?ti.getAttribute('data-targetgroup'):'';
      draft.task=false;
      draft.targetGroup='';
      draft.prod='';
      if(v)addTask(v,pv||tg,!!tg);
      else refreshAll();
    }else if(e.key==='Escape'){
      draft.task=false;
      draft.targetGroup='';
      draft.prod='';
      refreshAll();
    }
  }else if(role==='newchild'){
    if(e.key==='Enter'){
      var v2=el.value.trim();var id=el.getAttribute('data-id');draft.childFor=null;
      if(v2)addChild(id,v2);else refreshAll();
    }else if(e.key==='Escape'){draft.childFor=null;refreshAll();}
  }else if(role==='edit'){
    if(e.key==='Enter'){
      saveEdit(el.getAttribute('data-id'),parseInt(el.getAttribute('data-ci'),10),el.value);
    }else if(e.key==='Escape'){edit={id:null,ci:-1};refreshAll();}
  }else if(role==='groupprod'){
    if(e.key==='Enter'){
      updateGroupProduct(el.getAttribute('data-p')||'',el.value);
    }else if(e.key==='Escape'){groupEdit=null;refreshAll();}
  }
}
/* 双击 = 进入修改（单击只做展开/收起、选中） */
function onListDblClick(e){
  var el=e.target.closest('[data-act]');
  if(!el)return;
  if(e.target.tagName==='INPUT')return;
  var act=el.getAttribute('data-act');
  if(act==='edit'){
    enterEdit(el.getAttribute('data-id'),parseInt(el.getAttribute('data-ci'),10));
  }else if(act==='togglegroup'){
    groupEdit=el.getAttribute('data-p')||'';
    refreshAll();
  }
}
/* 鼠标点到修改框外面即保存 */
function onListBlur(e){
  var el=e.target;
  if(!el||!el.getAttribute)return;
  var role=el.getAttribute('data-role');
  if(role==='edit'){
    saveEdit(el.getAttribute('data-id'),parseInt(el.getAttribute('data-ci'),10),el.value);
  }else if(role==='groupprod'){
    var v=el.value.trim();
    if(v&&v!==(el.getAttribute('data-p')||''))updateGroupProduct(el.getAttribute('data-p')||'',v);
    else{groupEdit=null;refreshAll();}
  }
}
function legacyCopy(ta){
  try{
    ta.focus();ta.select();ta.setSelectionRange(0,ta.value.length);
    var ok=document.execCommand('copy');
    toast(ok?'已复制到剪贴板':'复制失败，请手动 Ctrl+C');
  }catch(err){toast('复制失败，请手动 Ctrl+C');}
}
function onModalClick(e){
  var c=e.target.closest('[data-mcolor]');
  if(c){
    var btn=boxModalQuery('[data-mact="save"]');
    var tid=btn?btn.getAttribute('data-id'):null;
    var t=findTask(tid);
    if(t)t.color=c.getAttribute('data-mcolor');
    var sws=boxModalQueryAll('[data-mcolor]');
    for(var i=0;i<sws.length;i++){
      sws[i].style.outline=(sws[i]===c)?'2px solid #2F6FD0':'none';
    }
    return;
  }
  var m=e.target.closest('[data-mact]');
  if(!m)return;
  var act=m.getAttribute('data-mact');
  if(act==='close'){closeModal();return;}
  if(act==='padd'){
    state.products=readProductRows();
    state.products.push({id:'P-'+String(state.products.length+1).padStart(3,'0'),short:'',full:'',note:''});
    renderProductOptions();openProductsModal();return;
  }
  if(act==='pdel'){
    var pi=parseInt(m.getAttribute('data-pi'),10);
    state.products=readProductRows();
    if(pi>=0&&pi<state.products.length)state.products.splice(pi,1);
    renderProductOptions();openProductsModal();return;
  }
  if(act==='psave'){
    state.products=readProductRows();
    saveProducts();
    closeModal();
    refreshAll();
    return;
  }
  if(act==='copy'){
    var ta=$('mReport');
    if(!ta){toast('没有可复制的内容');return;}
    var txt=ta.value;
    if(navigator.clipboard&&navigator.clipboard.writeText){
      navigator.clipboard.writeText(txt).then(function(){toast('已复制到剪贴板');})
        .catch(function(){legacyCopy(ta);});
      return;
    }
    legacyCopy(ta);
    return;
  }
  if(act==='save'){
    var id2=m.getAttribute('data-id');
    var t2=findTask(id2);
    if(!t2){closeModal();return;}
    pushUndo();
    var mt=$('mText').value.trim()||t2.text;
    t2.note=$('mNote').value.trim();
    t2.product=$('mProd')?resolveProduct($('mProd').value.trim()):t2.product;
    t2.text=formatTitle(mt,t2.product);
    t2.status=$('mStatus').value;
    t2.priority=$('mPrio').value;
    t2.due=$('mDue').value;
    t2.doneAt=(t2.status==='已完成')?(t2.doneAt||today()):'';
    closeModal();
    markDirty();refreshAll();toast('已保存');
  }
}
function boxModalQuery(sel){
  var md=$('modal');
  return md?md.querySelector(sel):null;
}
function boxModalQueryAll(sel){
  var md=$('modal');
  return md?md.querySelectorAll(sel):[];
}

/* ---------- 界面偏好（记住「今天要处理」的展开/收起） ---------- */
function loadPref(){
  try{
    var f=localStorage.getItem('tb.showFocus');
    if(f==='1')showFocus=true;else if(f==='0')showFocus=false;
    var c=localStorage.getItem('tb.collapse');
    if(c==='1')collapse=true;else if(c==='0')collapse=false;
  }catch(err){}
}
function savePref(){
  try{
    localStorage.setItem('tb.showFocus',showFocus?'1':'0');
    localStorage.setItem('tb.collapse',collapse?'1':'0');
  }catch(err){}
}

/* ---------- 拖拽排序（替代原上移/下移按钮） ---------- */
function clearMarks(){
  var box=$('listBox');
  if(!box)return;
  var n=box.querySelectorAll('.drop-above,.drop-below');
  for(var i=0;i<n.length;i++){n[i].classList.remove('drop-above','drop-below');}
}
function dropTarget(e){
  if(!dragSrc)return null;
  if(dragSrc.kind==='task'){
    var tk=e.target.closest('.task');
    return tk?{el:tk,kind:'task',id:tk.getAttribute('data-id')}:null;
  }
  var c=e.target.closest('.child');
  if(c)return {el:c,kind:'child',id:c.getAttribute('data-id'),ci:parseInt(c.getAttribute('data-ci'),10)};
  var t2=e.target.closest('.task');
  if(t2)return {el:t2,kind:'append',id:t2.getAttribute('data-id')};
  if(dragSrc.kind==='group'){
    var grp=e.target.closest('.grp');
    return grp?{el:grp,kind:'group',prod:grp.getAttribute('data-p')}:null;
  }
  return null;
}
function bindDrag(){
  var box=$('listBox');
  if(!box)return;
  box.addEventListener('dragstart',function(e){
    if(e.target&&e.target.tagName==='INPUT')return;
    var el=e.target.closest('[data-drag]');
    if(!el)return;
    var kind=el.getAttribute('data-drag');
    if(kind==='group'){
      dragSrc={kind:'group',prod:el.getAttribute('data-p')};
    }else{
      dragSrc={kind:kind,id:el.getAttribute('data-id'),ci:kind==='child'?parseInt(el.getAttribute('data-ci'),10):-1};
    }
    el.classList.add('dragging');
    if(e.dataTransfer){
      e.dataTransfer.effectAllowed='move';
      try{e.dataTransfer.setData('text/plain',dragSrc.prod||dragSrc.id);}catch(err){}
    }
  });
  box.addEventListener('dragover',function(e){
    var tg=dropTarget(e);
    if(!tg)return;
    e.preventDefault();
    if(e.dataTransfer)e.dataTransfer.dropEffect='move';
    clearMarks();
    var r=tg.el.getBoundingClientRect();
    tg.el.classList.add((e.clientY-r.top)>r.height/2?'drop-below':'drop-above');
  });
  box.addEventListener('dragleave',function(e){
    if(!box.contains(e.relatedTarget))clearMarks();
  });
  box.addEventListener('drop',function(e){
    var tg=dropTarget(e);
    if(!tg||!dragSrc)return;
    e.preventDefault();
    var r=tg.el.getBoundingClientRect();
    var after=(e.clientY-r.top)>r.height/2;
    var s=dragSrc;dragSrc=null;
    clearMarks();
    if(s.kind==='task'&&tg.kind==='task'){
      reorderTask(s.id,tg.id,after);
    }else if(s.kind==='child'&&tg.kind==='child'){
      reorderChild(s.id,s.ci,tg.id,tg.ci,after);
    }else if(s.kind==='child'&&tg.kind==='append'){
      var tt=findTask(tg.id);
      if(tt)reorderChild(s.id,s.ci,tg.id,Math.max(tt.children.length-1,0),true);
    }else if(s.kind==='group'&&tg.kind==='group'){
      reorderGroup(s.prod,tg.prod,after);
    }
    refreshAll();
  });
  box.addEventListener('dragend',function(){
    dragSrc=null;
    clearMarks();
    var d=box.querySelectorAll('.dragging');
    for(var i=0;i<d.length;i++){d[i].classList.remove('dragging');}
  });
}

var onDocClick=function(e){
  if(!e.target.closest('#colorPanel')&&!e.target.closest('#btnColor')){
    var cp=$('colorPanel');
    if(cp)cp.classList.add('hidden');
  }
};
var onDocKey=function(e){
  var modal=$('modal');
  if(!modal)return;
  if(e.key==='Escape'&&!modal.classList.contains('hidden'))closeModal();
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='z'&&document.activeElement&&document.activeElement.tagName!=='INPUT'&&document.activeElement.tagName!=='TEXTAREA'){
    e.preventDefault();undo();
  }
  if(e.key==='n'&&document.activeElement===document.body&&modal.classList.contains('hidden')){
    e.preventDefault();draft.task=true;draft.childFor=null;draft.prod='';draft.targetGroup='';collapse=false;grpState={};taskState={};if(filter==='done')filter='open';refreshAll();
  }
};

function bind(){
  bindDrag();
  $('btnAdd').addEventListener('click',function(){draft.task=true;draft.childFor=null;draft.prod='';draft.targetGroup='';collapse=false;grpState={};taskState={};if(filter==='done')filter='open';refreshAll();});
  $('btnDoneFilter').addEventListener('click',function(){
    if(filter==='done'){filter='open';hideDone=true;}
    else{filter='done';hideDone=false;}
    refreshAll();
  });
  $('btnCollapse').addEventListener('click',function(){
    collapse=!collapse;
    grpState={};taskState={};   // 回到统一状态，清掉单组/单条的手动展开
    savePref();
    refreshAll();
  });
  /* 显示全部 = 连已完成一起显示（filter 回到 all），仅未完成 = 只留未完成（filter 回到 open） */
  $('btnHideDone').addEventListener('click',function(){
    hideDone=!hideDone;
    filter=hideDone?'open':'all';
    refreshAll();
  });
  if($('btnProducts'))$('btnProducts').addEventListener('click',openProductsModal);
  if($('btnRefreshNames'))$('btnRefreshNames').addEventListener('click',function(){
    if(!state.products||!state.products.length){toast('产品表是空的，先录入产品');return;}
    if(!confirm('将按产品表重写全部任务名（型号展开 + 「型号 - 内容」格式）。可用「撤销」还原，继续？'))return;
    refreshNames();
  });
  if($('btnUndo'))$('btnUndo').addEventListener('click',undo);
  $('btnReport').addEventListener('click',openReportModal);
  $('btnExport').addEventListener('click',exportJson);
  $('btnImport').addEventListener('click',function(){$('fileInput').click();});
  $('fileInput').addEventListener('change',function(e){
    if(e.target.files&&e.target.files[0])importJson(e.target.files[0]);
    e.target.value='';
  });
  $('btnFromMd').addEventListener('click',fromMd);
  $('btnColor').addEventListener('click',function(e){
    e.stopPropagation();
    renderColorPanel();
    var cp=$('colorPanel');if(cp)cp.classList.toggle('hidden');
  });
  $('colorPanel').addEventListener('click',function(e){
    var sw=e.target.closest('[data-color]');
    if(!sw)return;
    if(!selectedId){toast('请先点选一条任务');return;}
    setColor(selectedId,sw.getAttribute('data-color'));
    var cp=$('colorPanel');if(cp)cp.classList.add('hidden');
  });
  document.addEventListener('click',onDocClick);
  $('searchBox').addEventListener('input',function(e){keyword=e.target.value;renderList();});
  $('filterChips').addEventListener('click',function(e){
    var c=e.target.closest('[data-f]');
    if(!c)return;
    filter=c.getAttribute('data-f');
    if(filter==='all'||filter==='done')hideDone=false;
    else if(filter==='open')hideDone=true;
    refreshAll();
  });
  $('listBox').addEventListener('click',onListClick);
  $('listBox').addEventListener('dblclick',onListDblClick);
  $('listBox').addEventListener('keydown',onListKeydown);
  $('listBox').addEventListener('focusout',onListBlur);
  $('focusBox').addEventListener('click',onListClick);
  $('modal').addEventListener('click',onModalClick);
  $('mask').addEventListener('click',closeModal);
  document.addEventListener('keydown',onDocKey);
}

/* ---------- 卸载清理（组件路由切走时移除 document 级监听） ---------- */
function dispose(){
  disposed=true;
  clearTimeout(saveTimer);
  document.removeEventListener('click',onDocClick);
  document.removeEventListener('keydown',onDocKey);
}

/* ---------- 启动 ---------- */
loadPref();
bind();
refreshAll();
load();

return dispose;
}
</script>

<!-- 样式移植自原页面，全部选择器加 .todo-root 前缀以避免污染全局（不能加 scoped：
     列表内容是由 JS innerHTML 动态生成的，scoped 属性无法作用到动态节点） -->
<style>
.todo-root *, .todo-root *::before, .todo-root *::after{box-sizing:border-box}
.todo-root{position:relative;height:100%;overflow-y:auto;margin:0;padding:0;padding-bottom:env(safe-area-inset-bottom);
font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue","PingFang SC","Microsoft YaHei",sans-serif;
background:#F5F5F2;color:#2C2C2A;font-size:14px;line-height:1.6;-webkit-text-size-adjust:100%}
.todo-root .wrap{max-width:980px;margin:0 auto;padding:16px 14px 60px}
.todo-root .card{background:#fff;border:1px solid #E6E6E1;border-radius:12px;padding:14px 16px;margin-bottom:14px}
.todo-root h1{font-size:18px;font-weight:600;margin:0}
.todo-root .muted{color:#7A7A72}
.todo-root .tiny{font-size:12px}
.todo-root button{font-family:inherit;font-size:13px;min-height:44px;padding:8px 12px;border:1px solid #D6D6CF;border-radius:8px;
background:#fff;color:#2C2C2A;cursor:pointer;display:inline-flex;align-items:center;gap:6px;justify-content:center}
.todo-root button:hover{background:#FAFAF8;border-color:#B9B9B0}
.todo-root button:active{background:#F0F0EC}
.todo-root button.primary{background:#2F6FD0;border-color:#2F6FD0;color:#fff}
.todo-root button.primary:hover{background:#2760B8;border-color:#2760B8}
.todo-root button.sm{min-height:32px;padding:4px 8px;font-size:12px;border-radius:6px}
.todo-root button.icon{min-height:32px;width:32px;padding:0;border-color:transparent;background:transparent}
.todo-root button.icon:hover{background:#F0F0EC;border-color:#E0E0DA}
.todo-root input,.todo-root select,.todo-root textarea{font-family:inherit;font-size:16px;padding:8px 10px;border:1px solid #D6D6CF;border-radius:8px;
background:#fff;color:#2C2C2A;width:100%}
.todo-root input:focus,.todo-root select:focus,.todo-root textarea:focus{outline:2px solid #B5D4F4;outline-offset:0;border-color:#2F6FD0}
.todo-root .topbar{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.todo-root .topbar .sep{width:1px;height:22px;background:#E0E0DA}
.todo-root .row{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.todo-root .spacer{flex:1}
.todo-root .chips{display:inline-flex;gap:6px;flex-wrap:wrap;align-items:center}
.todo-root .chip{min-height:32px;padding:4px 12px;border:1px solid #D6D6CF;border-radius:999px;background:#fff;font-size:13px;cursor:pointer;
display:inline-flex;align-items:center;gap:5px}
.todo-root .chip.on{background:#2C2C2A;border-color:#2C2C2A;color:#fff}
.todo-root .panel{position:absolute;z-index:60;background:#fff;border:1px solid #D6D6CF;border-radius:10px;padding:10px;
box-shadow:0 4px 16px rgba(0,0,0,.08);min-width:200px}
.todo-root .hidden{display:none !important}
.todo-root .swatches{display:grid;grid-template-columns:repeat(4,1fr);gap:8px}
.todo-root .sw{height:32px;border:1px solid #E0E0DA;border-radius:6px;cursor:pointer;display:flex;align-items:center;justify-content:center;font-size:11px;color:#fff}
.todo-root .focus{background:#FDF0EF;border:1px solid #F3C9C5;border-radius:12px;padding:12px 14px;margin-bottom:14px}
.todo-root .focus .ftitle{font-size:13px;font-weight:600;color:#A32D2D;margin-bottom:8px;display:flex;align-items:center;gap:6px;cursor:pointer;user-select:none;border-radius:6px;padding:2px 4px;margin-left:-4px}
.todo-root .focus .ftitle:hover{background:#FBE6E4}
.todo-root .fitem{display:flex;align-items:center;gap:8px;padding:6px 0;border-top:1px solid #F5DAD6}
.todo-root .fitem:first-of-type{border-top:none}
.todo-root .fitem .t{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.todo-root .focusmini{display:flex;align-items:center;gap:8px;background:#FDF0EF;border:1px solid #F3C9C5;
border-radius:10px;padding:8px 12px;margin-bottom:14px;font-size:13px;color:#A32D2D;cursor:pointer}
.todo-root .focusmini:hover{background:#FBE6E4}
.todo-root .grp{display:flex;align-items:center;gap:8px;padding:9px 10px 7px;margin:10px 0 2px;background:#F3F2EE;border-radius:8px;border-left:3px solid #C9C7BF;cursor:grab;user-select:none}
.todo-root .grp:active{cursor:grabbing}
.todo-root .grp:hover{background:#EAE9E3}
.todo-root .gname{font-size:14px;font-weight:600;color:#2C2C2A;border-bottom:1px dashed #B4B2AA;padding-bottom:1px}
.todo-root .grp:hover .gname{color:#1D6FB8;border-bottom-color:#1D6FB8}
.todo-root .gcount{font-size:12px;color:#8A8A80;white-space:nowrap}
.todo-root .gnext{margin-left:auto;font-size:12px;color:#1D6FB8;background:#E6EFF8;border-radius:10px;padding:2px 9px;max-width:56%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.todo-root .grp input.gname{cursor:text;user-select:text;border:1px solid #1D6FB8;border-radius:5px;padding:3px 6px;font-size:14px;background:#fff;min-width:140px}
.todo-root .grp .gadd{margin-left:auto;flex-shrink:0;width:30px;height:30px;border-color:#BFD7EE}
.todo-root .grp .gadd:hover{background:#E6EFF8;border-color:#1D6FB8}
.todo-root .child.sel{background:#EDF3FA;border-radius:6px}
.todo-root .badge.prod{background:#EAF2FB;color:#185FA8}
.todo-root .icon.urg{color:#C0392B}
.todo-root .icon.urg.on{background:#FBE9E7;border-color:#E8B4AE;color:#A32D2D}
.todo-root .child.urg{background:#FDF5F4;border-radius:6px}
.todo-root .ptable{width:100%;border-collapse:collapse;font-size:13px}
.todo-root .ptable th{text-align:left;font-weight:600;color:#7A7A72;font-size:12px;padding:2px 6px 6px}
.todo-root .ptable td{padding:2px 4px;vertical-align:middle}
.todo-root .ptable td input{width:100%;font-size:13px;padding:5px 7px}
.todo-root .badge{font-size:11px;padding:1px 6px;border-radius:4px;line-height:1.7;white-space:nowrap}
.todo-root .p-high{background:#FCEBEB;color:#A32D2D}
.todo-root .p-mid{background:#FAEEDA;color:#854F0B}
.todo-root .p-low{background:#F1EFE8;color:#5F5E5A}
.todo-root .st-doing{background:#E6F1FB;color:#185FA5}
.todo-root .st-block{background:#FBEAF0;color:#993556}
.todo-root .st-done{background:#EAF3DE;color:#3B6D11}
.todo-root .ovd{color:#A32D2D;font-weight:600}
.todo-root .stats{display:flex;align-items:center;gap:16px;flex-wrap:wrap}
.todo-root .mcard{background:#F7F7F4;border-radius:10px;padding:10px 14px;min-width:84px}
.todo-root .mcard .l{font-size:12px;color:#7A7A72}
.todo-root .mcard .v{font-size:22px;font-weight:600;line-height:1.2}
.todo-root .task{border:1px solid #E6E6E1;border-radius:10px;padding:10px 12px;margin-bottom:8px;background:#fff;cursor:pointer}
.todo-root .task.sel{border-color:#2F6FD0;box-shadow:0 0 0 2px #E6F1FB}
.todo-root .task.isdone{background:#EAF7EE;border-color:#C7E8D4}
.todo-root .task.isdone.sel{border-color:#2F6FD0;box-shadow:0 0 0 2px #E6F1FB}
.todo-root .task .thead{display:flex;align-items:flex-start;gap:8px}
.todo-root .task .num{font-weight:600;color:#7A7A72;min-width:22px}
.todo-root .task .txt{flex:1;min-width:0;word-break:break-word}
.todo-root .task .txt.done{color:#55544E}
.todo-root .task .ops{display:flex;gap:2px;flex-shrink:0}
.todo-root .task .meta{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-top:4px}
.todo-root .prog{display:flex;align-items:center;gap:8px;margin-top:6px}
.todo-root .prog .bar{flex:1;height:5px;background:#EDEDE8;border-radius:3px;overflow:hidden}
.todo-root .prog .fill{height:100%;background:#1D9E75;border-radius:3px;transition:width .2s}
.todo-root .child{display:flex;align-items:center;gap:8px;padding:4px 0 4px 10px}
/* 子任务之间用虚线分隔（第一条不加） */
.todo-root .child + .child{border-top:1px dashed #D6D6CF}
.todo-root .child .cl{color:#7A7A72;min-width:16px;font-size:13px}
.todo-root .child .ct{flex:1;min-width:0;word-break:break-word;font-size:13px}
.todo-root .child .ct.done{color:#55544E}
.todo-root .child.cdone{background:#EDF8F0;border-radius:6px;margin:2px 0;padding-top:5px;padding-bottom:5px}
.todo-root .addrow{display:flex;gap:8px;align-items:center;margin-bottom:8px}
.todo-root .note{font-size:12px;color:#7A7A72;padding-left:30px;margin-top:2px;white-space:pre-wrap;word-break:break-word}
.todo-root .modal{position:absolute;top:0;left:0;right:0;z-index:100;display:flex;justify-content:center;padding:24px 12px}
.todo-root .modal .mbox{background:#fff;border:1px solid #D6D6CF;border-radius:12px;padding:16px;width:100%;max-width:600px;
box-shadow:0 8px 32px rgba(0,0,0,.14)}
.todo-root .mask{position:absolute;top:0;left:0;right:0;bottom:0;background:rgba(20,20,18,.35);z-index:90}
.todo-root .toast{position:absolute;top:16px;left:50%;transform:translateX(-50%);background:#2C2C2A;color:#fff;padding:8px 16px;
border-radius:8px;font-size:13px;z-index:200;opacity:0;transition:opacity .2s;pointer-events:none}
.todo-root .toast.show{opacity:1}
.todo-root .ck{width:18px;height:18px;min-height:18px;border:1.5px solid #B9B9B0;border-radius:5px;background:#fff;cursor:pointer;
display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;padding:0;margin-top:3px}
.todo-root .ck:hover{border-color:#2F6FD0}
.todo-root .ck.on{background:#1D9E75;border-color:#1D9E75}
.todo-root .empty{text-align:center;color:#9A9A92;padding:24px 0;font-size:13px}
.todo-root .handle{display:inline-flex;align-items:center;justify-content:center;width:16px;height:22px;flex-shrink:0;
margin-top:2px;color:#C4C4BC;cursor:grab;touch-action:none}
.todo-root .handle:hover{color:#5F5E5A}
.todo-root .handle:active{cursor:grabbing}
.todo-root .task.dragging,.todo-root .child.dragging,.todo-root .grp.dragging{opacity:.45}
.todo-root .task.drop-above,.todo-root .child.drop-above,.todo-root .grp.drop-above{box-shadow:inset 0 3px 0 0 #378ADD}
.todo-root .task.drop-below,.todo-root .child.drop-below,.todo-root .grp.drop-below{box-shadow:inset 0 -3px 0 0 #378ADD}
.todo-root .drop-above>.handle,.todo-root .drop-below>.handle,.todo-root .drop-above .handle,.todo-root .drop-below .handle{color:#378ADD}
@media (max-width:768px){
  .todo-root .wrap{padding:12px 10px 70px}
  .todo-root .card{padding:12px}
  .todo-root .stats{gap:10px}
  .todo-root .mcard{flex:1;min-width:0;padding:8px 10px}
  .todo-root .mcard .v{font-size:18px}
  .todo-root .child{padding-left:8px}
  .todo-root .note{padding-left:26px}
  .todo-root .topbar button{flex:1;min-width:96px}
  .todo-root .topbar .search{flex:1 1 100%;order:9}
  .todo-root .task .ops{flex-wrap:wrap;justify-content:flex-end}
}
/* Admin 看板切换栏 */
.todo-root .todo-adminbar{
  display:flex;align-items:center;gap:8px;flex-wrap:wrap;
  background:#F7F7F3;border:1px solid #E4E4DC;border-radius:10px;
  padding:8px 12px;margin-bottom:10px;font-size:13px;color:#4A4A44;
}
.todo-root .todo-owner-select{
  border:1px solid #D6D6CF;border-radius:7px;background:#fff;
  padding:3px 8px;font-size:13px;color:#2C2C2A;min-width:130px;
}
.todo-root .todo-adminbar .tiny{font-size:12px}
</style>
