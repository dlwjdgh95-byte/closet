(function(){
  var D=JSON.parse(document.getElementById('picker-data').textContent),C=D.catalog,B=D.by_item,L=D.labels;
  var sheet=document.querySelector('.sheet'),body=sheet.querySelector('.body'),mine=document.querySelector('.mine');
  var store=null,DOC='picks/'+D.date,LS='closet-pick:'+D.date;
  function el(t,c,x){var n=document.createElement(t);if(c)n.className=c;if(x!=null)n.textContent=x;return n}
  var W={};(D.worn||[]).forEach(function(i){W[i]=1});
  function ph(id){var d=el('div','ph');if(W[id])d.appendChild(el('em','worn','어제 입음'));if(C[id].img){var i=el('img');i.alt='';i.loading='lazy';i.src=C[id].img;d.appendChild(i)}else d.appendChild(el('div','nophoto','사진 없음'));return d}
  function grid(items,me){
    var g=el('div','grid');
    D.slots.forEach(function(slot){var i=items[slot];if(!i||!C[i])return;
      var f=el('figure',i===me?'me':''),c=el('figcaption');f.appendChild(ph(i));
      if(i!==me&&B[i]){f.classList.add('link');f.tabIndex=0;f.setAttribute('role','button');f.setAttribute('aria-label',C[i].brand+' '+C[i].name+' 조합 보기');
        f.onclick=function(){open(i,true)};f.onkeydown=function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();open(i,true)}}}
      c.appendChild(el('span','slot',slot==='accessory'?C[i].kind:L[slot]));c.appendChild(el('span','brand',C[i].brand));
      c.appendChild(el('span','name',C[i].name));f.appendChild(c);g.appendChild(f)});
    return g;
  }
  document.querySelectorAll('.items').forEach(function(box){
    box.dataset.ids.split(' ').forEach(function(id){
      var b=el('button');b.type='button';b.appendChild(ph(id));
      var s=el('span');s.appendChild(el('b',null,C[id].brand));s.appendChild(document.createTextNode(' '+C[id].name));b.appendChild(s);
      b.dataset.id=id;b.onclick=function(){open(id)};box.appendChild(b)});
  });
  var field=document.querySelector('.find input'),chip='',was=null,none=document.querySelector('.none'),rest=document.querySelector('.resting');
  function hit(it,words){return(!chip||it.chip===chip)&&words.every(function(w){return it.find.indexOf(w)>=0})}
  function filter(){
    var words=field.value.toLowerCase().split(/\s+/).filter(Boolean),on=!!(words.length||chip),any=0;
    var all=[].slice.call(document.querySelectorAll('.pick details'));
    if(on&&!was)was=all.map(function(d){return d.open});
    all.forEach(function(d,k){
      var n=0;d.querySelectorAll('.items button').forEach(function(b){var ok=hit(C[b.dataset.id],words);b.hidden=!ok;if(ok)n++});
      d.hidden=!n;d.querySelector('summary i').textContent=n+'벌';any+=n;
      if(on)d.open=true;else if(was)d.open=was[k]});
    if(!on)was=null;
    var off=words.length?(D.resting||[]).filter(function(it){return hit(it,words)}):[],ul=rest.querySelector('ul');
    ul.textContent='';off.forEach(function(it){ul.appendChild(el('li',null,it.brand+' '+it.name))});
    rest.hidden=!off.length;none.hidden=!!(any||off.length);
  }
  field.addEventListener('input',filter);
  field.addEventListener('keydown',function(e){if(e.key==='Enter')field.blur()});
  document.querySelectorAll('.chips button').forEach(function(b){b.onclick=function(){
    chip=chip===b.dataset.chip?'':b.dataset.chip;
    document.querySelectorAll('.chips button').forEach(function(x){x.setAttribute('aria-pressed',String(x.dataset.chip===chip))});filter()}});
  // 조합에서 상의나 하의만 바꾸기: 페이지에 든(오늘 날씨에 맞춘) 조합 가운데 나머지 옷이 똑같은 것끼리 돌려 봅니다
  var looks=null,KEEP={top:['outer','mid','bottom'],bottom:['outer','mid','top','inner']},SWAP=[['top','상의 바꾸기'],['bottom','하의 바꾸기']];
  function key(items,slots){return slots.map(function(s){return items[s]||''}).join('|')}
  function ring(o,slot){
    if(!looks){looks=[];var seen={};Object.keys(B).forEach(function(i){B[i].forEach(function(x){var k=key(x.items,D.slots);if(!seen[k]){seen[k]=1;looks.push(x)}})})}
    var same=key(o.items,KEEP[slot]),mine=key(o.items,D.slots),by={};
    looks.forEach(function(x){if(key(x.items,KEEP[slot])!==same)return;var i=x.items[slot],b=by[i];
      if(key(x.items,D.slots)===mine)by[i]=x;
      else if(!b||(key(b.items,D.slots)!==mine&&x.score>b.score))by[i]=x});
    return Object.keys(by).sort().map(function(i){return by[i]});
  }
  var trail=[];
  document.querySelectorAll('[data-open]').forEach(function(b){b.onclick=function(){if(B[b.dataset.open])open(b.dataset.open)}});
  function open(id,push){
    if(push&&trail.length){if(trail[trail.length-1]!==id)trail.push(id)}else trail=[id];
    body.textContent='';
    if(trail.length>1){var back=el('button','back','‹ '+C[trail[trail.length-2]].name);back.type='button';
      back.onclick=function(){trail.pop();var prev=trail[trail.length-1];trail.pop();open(prev,trail.length>0)};body.appendChild(back)}
    body.appendChild(el('h3',null,C[id].brand+' '+C[id].name));
    B[id].forEach(function(first,n){var sec=el('div','combo');draw(sec,first,n);body.appendChild(sec)});
    function draw(sec,o,n,focus){
      sec.textContent='';var h=el('header');
      h.appendChild(el('h4',null,'조합 '+(n+1)));if(o.verdict)h.appendChild(el('span','verdict',o.verdict));h.appendChild(el('span','score',o.score+'점'));
      if(o.tuck_label)h.appendChild(el('span','badge',o.tuck_label));sec.appendChild(h);
      if(o.note)sec.appendChild(el('p','note',o.note));
      sec.appendChild(grid(o.items,id));
      var swap=el('div','swap');
      SWAP.forEach(function(s){if(o.items[s[0]]===id)return;var r=ring(o,s[0]);if(r.length<2)return;
        var at=r.map(function(x){return x.items[s[0]]}).indexOf(o.items[s[0]]),w=el('button',null,s[1]+' ('+(r.length-1)+'벌 더)');w.type='button';
        w.onclick=function(){draw(sec,r[(at+1)%r.length],n,s[0])};w.dataset.swap=s[0];swap.appendChild(w)});
      if(swap.firstChild)sec.appendChild(swap);
      var b=el('button','choose','이 조합으로 결정');b.type='button';
      b.onclick=function(){decide({items:o.items,tuck_label:o.tuck_label,score:o.score,verdict:o.verdict,note:o.note});close();mine.scrollIntoView({behavior:'smooth'})};
      sec.appendChild(b);
      if(focus){var f=sec.querySelector('[data-swap='+focus+']');if(f)f.focus({preventScroll:true})}
    }
    sheet.classList.add('on');sheet.querySelector('div').scrollTop=0;document.body.style.overflow='hidden';
  }
  function close(){sheet.classList.remove('on');document.body.style.overflow='';trail=[]}
  sheet.addEventListener('click',function(e){if(e.target===sheet||e.target.classList.contains('close'))close()});
  document.addEventListener('keydown',function(e){if(e.key==='Escape'&&sheet.classList.contains('on'))close()});
  function valid(p){return p&&p.items&&p.items.top&&p.items.bottom&&Object.keys(p.items).every(function(s){return C[p.items[s]]})}
  var spot=document.querySelector('.spot');
  function show(p){
    var box=mine.querySelector('.body');box.textContent='';
    if(spot)spot.classList.toggle('done',!!valid(p));
    if(!valid(p)){mine.classList.remove('on');return}
    var head=el('p','sub');if(p.verdict)head.appendChild(el('span','verdict',p.verdict));
    if(p.tuck_label)head.appendChild(document.createTextNode((p.verdict?' · ':'')+p.tuck_label));
    box.appendChild(head);if(p.note)box.appendChild(el('p','note',p.note));
    box.appendChild(grid(p.items));mine.classList.add('on');
  }
  // 고른 것은 바로 브라우저에 적고 페이지 db로 보냅니다. db가 늦게 열리거나 한 번 실패해도 want에 남겨 두었다가 다시 보냅니다
  var want=null,busy=false,late=null,lost=mine.querySelector('.unsaved');
  function local(p,sent){try{if(p)localStorage.setItem(LS,JSON.stringify({pick:p,sent:!!sent}));else localStorage.removeItem(LS)}catch(e){}}
  function read(){try{var v=JSON.parse(localStorage.getItem(LS));return v&&v.pick?v:null}catch(e){return null}}
  function keep(p){want={pick:p};lost.hidden=true;clearTimeout(late);late=setTimeout(function(){lost.hidden=!want},10000);send()}
  function send(){
    if(!store||!want||busy)return;
    var w=want,p=w.pick,doc=store.doc(DOC);busy=true;
    (p?doc.set({date:D.date,items:p.items,tuck_label:p.tuck_label||'',score:p.score||0,verdict:p.verdict||'',note:p.note||'',at:new Date().toISOString()}):doc.delete())
      .then(function(){busy=false;if(want!==w)return send();want=null;lost.hidden=true;clearTimeout(late);if(p)local(p,true)},
            function(){busy=false;if(want!==w)return send();lost.hidden=false});
  }
  lost.querySelector('button').onclick=function(){if(want)keep(want.pick)};
  function decide(p){show(p);local(p,false);keep(p)}
  mine.querySelector('.redo').onclick=function(){
    show(null);local(null);keep(null);
    document.querySelector('.pick').scrollIntoView({behavior:'smooth'});
  };
  var saved=read();if(saved)show(saved.pick);
  if(window.claude&&window.claude.use)window.claude.use('db').then(function(db){
    if(!db)return;store=db;
    if(want)return send();
    return db.doc(DOC).get().then(function(snap){
      if(want)return;
      if(snap.exists)show(snap.data());
      else if(saved&&!saved.sent&&valid(saved.pick))keep(saved.pick);
      else if(saved&&!(snap.metadata&&snap.metadata.fromCache)){local(null);show(null)}
    });
  }).catch(function(){});
})();
