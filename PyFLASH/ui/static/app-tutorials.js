/* app-tutorials.js - tutorial-kit 1.3 (ui-design skill). Copy into an app with
   `python <ui-design>/scripts/tutorial_kit.py install --dest <static folder>`; do not edit the copy,
   change the kit and reinstall so every app keeps the same fixes.

   Guided tutorials: the user picks one from a chooser grouped by kind of work, the app loads
   sample data, and each step shows a floating card explaining what to do plus a dashed outline
   around the control to use. A step finishes by itself when the user does what it asks.
   Generalised from BioSchematic's tutorials.js. Classic script: exposes window.AppTutorials.

   The outline is measured again on every frame from the part of the control that is on screen
   (cut by each scrolling panel and by the window), with an even margin and a corner that follows
   the control's own rounding, so it stays on the control while panels scroll, open or resize.
   The card sits in the upper middle unless that covers the control (or, on a step about the
   whole page, the objects drawn on it); then it moves to the nearest clear place.

   A lesson:  {id, group, title, summary, minutes, needs?, external?, samples?, steps:[...]}
   A step may have:
     title, say  heading and sentence shown on the card (user-facing wording)
     action      the control to press: an element id, or a CSS selector for a control without one
                 (for example '[data-action=export]' or '.st-key-run button'). It is outlined, and
                 pressing it (or the app firing its action event with that name) finishes the step
     target      a selector, a list of selectors (first one on screen wins) or a function
                 returning an element or {rect()}; used when there is no single button
     done        (ctx, base) => true once the step has been carried out; `base` is what
                 base(ctx) returned when the step was shown
     workspace   the tab/view the step happens in; the tutorial switches there itself
     show        how to carry the step out for the user (the checks use it): a function, or
                 false when it can only be done by hand
     note        extra hint shown under the sentence
     covers      further action ids the step's sentence explains, for the coverage check */
(function(){
'use strict';
const VERSION='1.3';
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
// A control inside a closed menu can still report a box, so the browser is also asked whether it is drawn.
const shown=node=>!!node&&typeof node.getClientRects==='function'&&node.getClientRects().length>0&&(typeof node.checkVisibility!=='function'||node.checkVisibility({visibilityProperty:true}));
// From the edge of a control to the outer edge of its outline: a 2px gap, then the 3px line drawn by .app-tutorial-highlight.
const OUTSET=5;
/* The control a person sees: a hidden <select> shown as a row of buttons is replaced by that row,
   a tick box is used through its label, and a custom element may draw its button inside itself. */
// A list kept underneath a row of buttons is shrunk or made transparent rather than removed.
function hiddenList(node){
  if(!shown(node))return true;
  const box=node.getBoundingClientRect();
  return box.width<3||box.height<3||(typeof node.checkVisibility==='function'&&!node.checkVisibility({opacityProperty:true,visibilityProperty:true}));
}
function standIn(node){
  if(!node||typeof node.rect==='function')return node;
  if(node.localName==='select'&&hiddenList(node)){
    const next=node.nextElementSibling;
    if(next&&(next.getAttribute('role')==='radiogroup'||next.classList.contains('option-buttons')))return next;
    const row=node.id&&document.querySelector('[data-options-for="'+CSS.escape(node.id)+'"]');if(row)return row;
  }
  if(node.localName==='input'&&(node.type==='checkbox'||node.type==='radio'))return node.closest('label')||node;
  if(node.shadowRoot&&node.localName.includes('-')){const inner=node.shadowRoot.querySelector('button,[role=button]');if(inner&&shown(inner))return inner;}
  return node;
}
const visible=node=>shown(node)&&!(node.localName==='select'&&hiddenList(node));
const greyed=node=>Boolean(node&&(node.disabled||node.getAttribute?.('aria-disabled')==='true'||node.getRootNode?.().host?.hasAttribute?.('disabled')));
const above=node=>node.parentElement||node.getRootNode?.().host||null;
// An action names a control by id, or by a CSS selector when the control has no id.
const selectorLike=name=>/[#.\[\]:>\s=]/.test(name);
function controlOf(name){
  if(!name)return null;
  const byId=document.getElementById(name);if(byId||!selectorLike(name))return byId;
  let found=[];try{found=[...document.querySelectorAll(name)];}catch{return null;}
  return found.find(shown)||found[0]||null;
}
function pressed(name,path){
  const byId=document.getElementById(name);if(byId)return path.includes(byId);
  if(!selectorLike(name))return false;
  return path.some(node=>{try{return node.nodeType===1&&node.matches(name);}catch{return false;}});
}

function install(options){
  const opt=Object.assign({lessons:[],groups:[],storageKey:'app:tutorials:v1',title:'Tutorials',
    intro:'Each tutorial loads sample data, so your own work is not touched.',
    available:()=>true,blocked:()=>'',prepare:null,cleanup:null,run:null,actionEvent:null,reveal:null,
    workspace:null,currentWorkspace:null,page:null,pageObjects:null,tell:message=>console.info(message),context:{}},options||{});
  const LESSONS=opt.lessons,GROUPS=opt.groups.length?opt.groups:[{id:'',title:''}];
  const make=(tag,className,text)=>{const node=document.createElement(tag);if(className)node.className=className;if(text!==undefined)node.textContent=text;if(tag==='button')node.type='button';return node;};
  const offered=()=>LESSONS.filter(item=>{try{return opt.available(item)!==false;}catch{return true;}});
  const blockedWhy=item=>{try{return opt.blocked(item)||'';}catch{return '';}};

  /* ---------------- chooser ---------------- */
  const chooser=make('dialog','app-tutorial-chooser');chooser.id='app-tutorials';chooser.setAttribute('aria-label',opt.title);
  const close=make('button','app-tutorial-close','Close');close.addEventListener('click',()=>chooser.close());
  const heading=make('div','app-tutorial-heading');heading.append(make('strong','',opt.title),close);
  const filter=make('input');filter.type='search';filter.id='app-tutorial-filter';filter.placeholder='Find a tutorial';filter.setAttribute('aria-label','Find a tutorial');filter.autocomplete='off';
  const intro=make('p','app-tutorial-intro'),cards=make('div','app-tutorial-groups');
  chooser.append(heading,intro,filter,cards);document.body.append(chooser);
  chooser.addEventListener('keydown',event=>{if(event.key!=='Escape')event.stopPropagation();});
  const seen=()=>{try{return JSON.parse(localStorage.getItem(opt.storageKey)||'{}');}catch{return {};}};
  function fill(){
    const done=seen(),query=filter.value.trim().toLowerCase();cards.replaceChildren();
    intro.textContent=typeof opt.intro==='function'?opt.intro():opt.intro;
    let any=false;
    for(const group of GROUPS){
      const items=offered().filter(item=>(GROUPS.length===1||item.group===group.id)&&(!query||(item.title+' '+item.summary).toLowerCase().includes(query)));if(!items.length)continue;
      const grid=make('div','app-tutorial-cards');if(group.title)cards.append(make('h3','app-tutorial-group-title',group.title));cards.append(grid);any=true;
      for(const item of items){
        const card=make('button','app-tutorial-card');card.dataset.tutorial=item.id;card.classList.toggle('done',Boolean(done[item.id]));
        card.append(make('strong','',item.title),make('span','',item.summary||''),make('small','',item.steps.length+' steps'+(item.minutes?', about '+item.minutes+' min':'')));
        const why=blockedWhy(item);
        if(why){card.disabled=true;card.append(make('small','app-tutorial-need',why));}
        else if(item.note)card.append(make('small','app-tutorial-need',item.note));
        card.addEventListener('click',()=>{chooser.close();start(item.id).catch(error=>opt.tell(error.message||String(error)));});grid.append(card);
      }
    }
    if(!any)cards.append(make('p','app-tutorial-intro','No tutorial matches that.'));
  }
  filter.addEventListener('input',fill);

  /* ---------------- outline and card ---------------- */
  const outline=make('div','app-tutorial-highlight');outline.id='app-tutorial-highlight';outline.hidden=true;
  const panel=make('section','app-tutorial-panel');panel.id='app-tutorial-panel';panel.hidden=true;panel.setAttribute('role','dialog');panel.setAttribute('aria-live','polite');
  const bar=make('div','app-tutorial-bar'),count=make('small','app-tutorial-count'),name=make('strong','app-tutorial-title'),text=make('p','app-tutorial-text'),hint=make('p','app-tutorial-hint');
  const back=make('button','','Back'),next=make('button','app-tutorial-primary','Next'),end=make('button','','End tutorial');back.id='app-tutorial-back';next.id='app-tutorial-next';end.id='app-tutorial-end';
  const buttons=make('div','app-tutorial-buttons');buttons.append(back,next,end);bar.append(count);panel.append(bar,name,text,hint,buttons);document.body.append(outline,panel);
  // Keys typed while the card has focus must not reach the app's shortcuts.
  panel.addEventListener('keydown',event=>{if(event.key!=='Escape')event.stopPropagation();});

  let run=null,timer=0,moved=null,aimed=null,drawn='',loop=0,looked=0;
  const origin={x:0,y:0,host:null};
  const context=Object.assign({wait,shown,
    q:selector=>document.querySelector(selector),all:selector=>[...document.querySelectorAll(selector)],count:selector=>document.querySelectorAll(selector).length,
    click(selector){const node=typeof selector==='string'?[...document.querySelectorAll(selector)].find(shown)||document.querySelector(selector):selector;if(!node)throw new Error('Not on screen: '+selector);node.click();},
    // Type as a person does: the native value setter lets framework-driven inputs (React, Streamlit) see the change.
    // {commit:true} also presses Enter and leaves the box, for apps that only take a value then.
    type(selector,value,{commit=false}={}){const node=[...document.querySelectorAll(selector)].find(shown)||document.querySelector(selector);if(!node)throw new Error('Not on screen: '+selector);
      if(node.type==='checkbox'||node.type==='radio')node.checked=Boolean(value);
      else{node.focus?.();const proto=node.localName==='textarea'?HTMLTextAreaElement.prototype:node.localName==='select'?HTMLSelectElement.prototype:HTMLInputElement.prototype;
        const set=Object.getOwnPropertyDescriptor(proto,'value')?.set;if(set)set.call(node,String(value));else node.value=value;}
      node.dispatchEvent(new Event('input',{bubbles:true}));node.dispatchEvent(new Event('change',{bubbles:true}));
      if(commit){node.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',code:'Enter',keyCode:13,bubbles:true}));node.blur?.();}},
    // Choose from a list: a native <select> by option text or value, or a drop-down whose options have role=option
    // (click the box, the option, and close a list still open; Escape on a closed list can clear it, so only then).
    async pick(selector,text){const host=[...document.querySelectorAll(selector)].find(shown)||document.querySelector(selector);if(!host)throw new Error('Not on screen: '+selector);
      const native=host.localName==='select'?host:host.querySelector('select');
      if(native){const option=[...native.options].find(o=>text==null?o.value!==native.value:(o.textContent.trim().startsWith(text)||o.value===text));if(!option)throw new Error('No option '+text+' in '+selector);
        native.value=option.value;native.dispatchEvent(new Event('input',{bubbles:true}));native.dispatchEvent(new Event('change',{bubbles:true}));return;}
      const box=host.matches('input,[role=combobox]')?host:host.querySelector('input,[role=combobox]')||host;box.focus?.();box.click();
      const options=()=>[...document.querySelectorAll('[role=option]')].filter(shown);
      for(let t=0;t<50&&!options().length;t++)await wait(100);
      const list=options();if(!list.length)throw new Error('No options opened for '+selector);
      const choice=(text!=null&&list.find(o=>o.textContent.trim().startsWith(text)))||list.find(o=>o.getAttribute('aria-selected')!=='true')||list[0];
      choice.click();await wait(200);
      if(options().length){box.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',code:'Escape',keyCode:27,bubbles:true}));box.blur?.();}},
    run:(id,args)=>runAction(id,args),
    workspace:view=>opt.workspace?opt.workspace(view):Promise.resolve()},opt.context||{});
  async function runAction(id,args){
    if(opt.run)return opt.run(id,args);
    const node=controlOf(id);if(!node)throw new Error('No control for '+id);
    const target=standIn(node);(target&&target!==node&&target.localName==='label'?node:node).click();
  }

  // The card can be dragged out of the way by its top strip.
  bar.addEventListener('pointerdown',event=>{const box=panel.getBoundingClientRect(),dx=event.clientX-box.left,dy=event.clientY-box.top;try{bar.setPointerCapture(event.pointerId);}catch{}
    const move=e=>{moved={left:Math.max(0,Math.min(innerWidth-box.width,e.clientX-dx)),top:Math.max(0,Math.min(innerHeight-box.height,e.clientY-dy))};place();};
    bar.addEventListener('pointermove',move);bar.addEventListener('pointerup',()=>bar.removeEventListener('pointermove',move),{once:true});});
  function targetOf(step){
    const button=standIn(controlOf(step.action));if(visible(button))return button;
    let spare=button;
    for(const entry of [].concat(step.target||[])){
      let node;
      if(typeof entry==='function')node=entry(context);
      else{const found=[...document.querySelectorAll(entry)].map(standIn);node=found.find(visible)||found[0];}
      if(node&&(typeof node.rect==='function'||visible(node)))return node;
      spare=spare||node;
    }
    return spare;
  }
  const onScreen=node=>Boolean(node)&&(typeof node.rect==='function'||visible(node));
  /* Find the step's control again, with the scrolling panels that can cut it off and its corner rounding. */
  function aimNow(){
    looked=performance.now();
    let node=null;try{if(run)node=targetOf(run.item.steps[run.index])||null;}catch{}
    if(!node){aimed=null;return null;}
    const clips=[];let radius=0;
    if(typeof node.rect!=='function'){
      for(let parent=above(node);parent;parent=above(parent)){
        if(parent===document.documentElement)break;
        const style=getComputedStyle(parent),x=style.overflowX!=='visible',y=style.overflowY!=='visible';
        if(x||y)clips.push({parent,x,y});
        let modal=false;try{modal=parent.localName==='dialog'&&parent.matches(':modal');}catch{}
        if(modal||style.position==='fixed')break;
      }
      const corner=getComputedStyle(node).borderTopLeftRadius;radius=parseFloat(corner)||0;
      if(corner.includes('%')){const size=node.getBoundingClientRect();radius=Math.min(size.width,size.height)*radius/100;}
    }
    aimed={node,clips,radius,cut:false};return node;
  }
  /* The part of the control that is on screen: its box, cut by each scrolling panel it sits in and by the window. */
  function boxNow(){
    const node=aimed?.node;if(!node)return null;
    let left,top,right,bottom,radius=0;
    if(typeof node.rect==='function'){const box=node.rect();if(!box)return null;({left,top,right,bottom}=box);}
    else{
      if(!node.isConnected||!visible(node))return null;
      const box=node.getBoundingClientRect();({left,top,right,bottom}=box);
      for(const {parent,x,y} of aimed.clips){
        const edge=parent.getBoundingClientRect(),l=edge.left+parent.clientLeft,t=edge.top+parent.clientTop;
        if(x){left=Math.max(left,l);right=Math.min(right,l+parent.clientWidth);}
        if(y){top=Math.max(top,t);bottom=Math.min(bottom,t+parent.clientHeight);}
      }
      aimed.cut=right-left<box.width-1||bottom-top<box.height-1;radius=aimed.cut?0:aimed.radius;
    }
    const wide=document.documentElement.clientWidth,high=document.documentElement.clientHeight;
    left=Math.max(left,0);top=Math.max(top,0);right=Math.min(right,wide);bottom=Math.min(bottom,high);
    if(right-left<1||bottom-top<1)return null;
    return {left,top,right,bottom,width:right-left,height:bottom-top,radius,wide,high};
  }
  /* Draw the outline round that part, the same distance out on every side and kept inside the window. */
  function outlineNow(){
    const box=boxNow();
    if(!box){if(!outline.hidden)outline.hidden=true;drawn='';return null;}
    const left=Math.max(0,Math.round(box.left)-OUTSET),top=Math.max(0,Math.round(box.top)-OUTSET),right=Math.min(box.wide,Math.round(box.right)+OUTSET),bottom=Math.min(box.high,Math.round(box.bottom)+OUTSET);
    const corner=box.radius?Math.round(box.radius)+OUTSET:4,key=[left,top,right,bottom,corner].join();
    if(key===drawn&&!outline.hidden)return box;
    drawn=key;outline.hidden=false;
    if(origin.host!==outline.parentNode){origin.x=origin.y=0;origin.host=outline.parentNode;}
    const put=()=>Object.assign(outline.style,{left:left-origin.x+'px',top:top-origin.y+'px',width:right-left+'px',height:bottom-top+'px',borderRadius:corner+'px'});
    put();
    // A window that is itself shifted on screen measures its contents from its own corner: find that shift once and allow for it.
    const at=outline.getBoundingClientRect(),dx=at.left-left,dy=at.top-top;
    if(Math.abs(dx)>.5||Math.abs(dy)>.5){origin.x+=dx;origin.y+=dy;put();}
    return box;
  }
  function frame(){
    loop=run?requestAnimationFrame(frame):0;if(!run||run.pause)return;
    // A control that is not there yet is looked for again several times a second, so the outline appears as soon as it does.
    if((!aimed||outline.hidden)&&performance.now()-looked>100)aimNow();
    outlineNow();
  }
  const isPage=node=>Boolean(opt.page&&node&&typeof node.matches==='function'&&node.matches(opt.page));
  /* Bring a control that a scrolling panel hides into view, once: after that the user may scroll where they like. */
  function bring(mine,node){
    if(!node||typeof node.rect==='function'||isPage(node)||mine.brought===node||!visible(node))return;
    mine.brought=node;const box=boxNow();
    // Leave room for the outline between the control and the edge of its panel.
    if(!box||aimed?.cut){const room=node.style.scrollMargin;node.style.scrollMargin='10px';try{node.scrollIntoView({block:'nearest',inline:'nearest'});}catch{}node.style.scrollMargin=room;}
  }
  function reveal(node){let found=false;try{found=Boolean(opt.reveal?.(node,context));}catch{}return found;}
  function explain(step,node){
    const words=step.note||(node&&!onScreen(node)?'The control for this step is not on screen yet. It appears once the right item is selected or the right panel is open; go back a step if needed.'
      :(greyed(node)?'The outlined control is greyed out until the step before it is done.':''));
    if(hint.textContent!==words)hint.textContent=words;hint.hidden=!words;
  }
  /* A modal window opened by the app covers everything outside it, so while one is open the card and outline live inside it. */
  function mount(){
    const open=[...document.querySelectorAll('dialog[open]')].filter(node=>{if(node===chooser)return false;try{return node.matches(':modal');}catch{return false;}}),host=open[open.length-1]||document.body;
    if(panel.parentNode!==host)host.append(outline,panel);
  }
  function place(){
    if(!run)return;mount();
    const box=outlineNow();
    const size=panel.getBoundingClientRect(),fit=at=>({left:Math.max(8,Math.min(innerWidth-size.width-8,at.left)),top:Math.max(8,Math.min(innerHeight-size.height-8,at.top))});
    let at=moved;
    if(!at){
      // Stay where the card already is while that covers nothing, so it does not jump about as things move.
      const clear=keepClear(box),kept=run.spot&&fit(run.spot);
      at=kept&&!covered(kept,size,clear)?kept:spot(size,clear,fit);run.spot=at;
    }
    at=fit(at);panel.style.left=Math.round(at.left)+'px';panel.style.top=Math.round(at.top)+'px';
  }
  /* What the card must not cover: the outlined control, or on a step about the page itself, the objects drawn on it. */
  function keepClear(box){
    const room=12;
    if(box&&box.width*box.height<innerWidth*innerHeight*.25)return [{left:box.left-OUTSET-room,top:box.top-OUTSET-room,right:box.right+OUTSET+room,bottom:box.bottom+OUTSET+room}];
    const list=[];const node=aimed?.node;
    if(!node||typeof node.rect==='function'||!isPage(node)||!opt.pageObjects)return list;
    const area=node.getBoundingClientRect();
    for(const item of node.querySelectorAll(opt.pageObjects)){
      if(list.length>200)break;
      const edge=item.getBoundingClientRect(),left=Math.max(edge.left,area.left),top=Math.max(edge.top,area.top),right=Math.min(edge.right,area.right),bottom=Math.min(edge.bottom,area.bottom);
      if(right-left>2&&bottom-top>2)list.push({left:left-room,top:top-room,right:right+room,bottom:bottom+room});
    }
    return list;
  }
  const covered=(at,size,clear)=>clear.reduce((sum,box)=>sum+Math.max(0,Math.min(at.left+size.width,box.right)-Math.max(at.left,box.left))*Math.max(0,Math.min(at.top+size.height,box.bottom)-Math.max(at.top,box.top)),0);
  /* The usual place is the upper middle of the window. When that would cover something, try each side of it and the
     edges of the page area, and take the place that covers least and is nearest the usual one. */
  function spot(size,clear,fit){
    const home=fit({left:(innerWidth-size.width)/2,top:innerHeight*.36-size.height/2});
    if(!clear.length||!covered(home,size,clear))return home;
    const all=clear.reduce((sum,box)=>({left:Math.min(sum.left,box.left),top:Math.min(sum.top,box.top),right:Math.max(sum.right,box.right),bottom:Math.max(sum.bottom,box.bottom)}));
    const midX=(all.left+all.right-size.width)/2,midY=(all.top+all.bottom-size.height)/2,below=all.bottom+6,over=all.top-size.height-6;
    const options=[{left:home.left,top:below},{left:home.left,top:over},{left:midX,top:below},{left:midX,top:over},{left:all.right+6,top:midY},{left:all.left-size.width-6,top:midY},{left:all.right+6,top:home.top},{left:all.left-size.width-6,top:home.top}];
    const area=opt.page&&document.querySelector(opt.page),frame=shown(area)?area.getBoundingClientRect():{left:0,top:0,right:innerWidth,bottom:innerHeight};
    for(const left of [frame.left+12,(frame.left+frame.right-size.width)/2,frame.right-size.width-12])for(const top of [frame.top+12,frame.bottom-size.height-12])options.push({left,top});
    let best=home,least=Infinity;
    for(const option of options){
      const place=fit(option),score=covered(place,size,clear)*1000+Math.hypot(place.left-home.left,place.top-home.top);
      if(score<least){least=score;best=place;}
    }
    return best;
  }
  async function show(index){
    const mine=run,step=mine.item.steps[index],last=index===mine.item.steps.length-1;mine.index=index;mine.pause=true;moved=null;
    aimed=null;outline.hidden=true;drawn='';mine.brought=null;mine.spot=null;
    const here=()=>{try{return opt.currentWorkspace?.();}catch{return undefined;}};
    if(step.workspace&&here()!==step.workspace){try{await context.workspace(step.workspace);await wait(250);}catch{}}
    if(run!==mine||mine.index!==index)return;
    let node=null;try{node=targetOf(step);}catch{}
    if(node&&!onScreen(node)&&!isPage(node))reveal(node);
    mine.base=undefined;mine.already=false;mine.reveals=0;mine.revealed=Date.now();
    try{mine.base=step.base?.(context);mine.already=Boolean(step.done?.(context,mine.base));}catch{}
    count.textContent=mine.item.title+' - step '+(index+1)+' of '+mine.item.steps.length;name.textContent=step.title;text.textContent=step.say;
    back.disabled=index===0;next.textContent=last?'Finish':((step.action||step.done)&&!mine.already?'Skip step':'Next');
    mount();node=aimNow();bring(mine,node);explain(step,node);
    panel.hidden=false;mine.pause=false;place();
  }
  function advance(){if(!run)return;if(run.index>=run.item.steps.length-1)finish(true);else show(run.index+1);}
  function later(mine,index){mine.pause=true;setTimeout(()=>{if(run===mine&&mine.index===index){mine.pause=false;advance();}},450);}
  function tick(){
    if(!run||run.pause)return;
    const step=run.item.steps[run.index],index=run.index,mine=run;
    // A menu opened to show the control can be closed again by the page settling; open it again, a few times at most.
    // Ask first whether the step is done: a step finished by closing a menu must not have that menu re-opened.
    try{if(step.done&&!mine.already&&step.done(context,mine.base)){later(mine,index);return;}}catch{}
    let node=aimNow();
    if(mine.reveals<3&&Date.now()-mine.revealed>700&&node&&!onScreen(node)&&!isPage(node)){mine.reveals++;mine.revealed=Date.now();reveal(node);node=aimNow();}
    bring(mine,node);explain(step,node);place();
  }
  // A step with an action finishes when that control is pressed, however it was reached...
  document.addEventListener('click',event=>{
    if(!run||run.pause)return;const step=run.item.steps[run.index];if(!step.action||step.done)return;
    const path=event.composedPath?event.composedPath():[event.target];
    if(pressed(step.action,path))later(run,run.index);
  },true);
  // ...or when the app reports that action as run (keyboard shortcut, menu, agent).
  if(opt.actionEvent)document.addEventListener(opt.actionEvent,event=>{
    if(!run||run.pause||run.item.steps[run.index].action!==event.detail?.id)return;later(run,run.index);
  });
  let cleaning=Promise.resolve();
  function finish(completed=false){
    if(!run)return;const item=run.item;run=null;clearInterval(timer);cancelAnimationFrame(loop);loop=0;aimed=null;drawn='';panel.hidden=outline.hidden=true;document.body.append(outline,panel);
    try{cleaning=Promise.resolve(opt.cleanup?.(item,context,completed)).catch(()=>{});}catch{}
    if(completed){try{const all=seen();all[item.id]=true;localStorage.setItem(opt.storageKey,JSON.stringify(all));}catch{}
      opt.tell('Tutorial finished: '+item.title+'.');}
  }
  async function start(id){
    const item=LESSONS.find(entry=>entry.id===id);if(!item)throw new Error('Unknown tutorial: '+id);
    const why=blockedWhy(item);if(why)throw new Error(why);
    finish();await cleaning;
    if(opt.prepare)await opt.prepare(item,context);
    if(item.setup)await item.setup(context);
    run={item,index:0,base:undefined,pause:true,already:false};clearInterval(timer);timer=setInterval(tick,250);cancelAnimationFrame(loop);loop=requestAnimationFrame(frame);await show(0);
  }
  /* Carry the current step out as a user would, then report whether the tutorial noticed by itself. */
  async function auto(perform=true){
    if(!run)return {error:'No tutorial is running.'};
    const mine=run,index=run.index,step=run.item.steps[index],gone=()=>run!==mine||mine.index!==index;
    const acts=perform&&step.show!==false&&Boolean(step.show||step.action),expects=acts&&Boolean(step.done||step.action)&&!mine.already;
    let how='next',error='';
    try{
      if(acts){
        if(step.show)await step.show(context);else await runAction(step.action);
        if(expects){for(let i=0;i<50&&!gone();i++)await wait(120);if(gone())how=step.action&&!step.done?'action':'done';}
      }
    }catch(problem){error=problem.message||String(problem);}
    if(!gone()){if(index>=mine.item.steps.length-1)finish(true);else await show(index+1);}
    return {step:index+1,title:step.title,how,expects,error,manual:step.show===false};
  }
  function probe(){
    if(!run)return null;const step=run.item.steps[run.index];let node=null;try{node=targetOf(step);}catch{}
    return {id:run.item.id,step:run.index+1,of:run.item.steps.length,title:step.title,wants:Boolean(step.action||step.target),found:Boolean(node),visible:onScreen(node),hint:hint.textContent,inside:panel.parentNode===document.body?'page':(panel.parentNode.id||'dialog')};
  }
  back.addEventListener('click',()=>{if(run&&run.index>0)show(run.index-1);});
  next.addEventListener('click',advance);end.addEventListener('click',()=>finish(false));
  addEventListener('resize',place);
  const open=()=>{fill();if(!chooser.open)chooser.showModal();filter.focus();};
  // A step that outlines a control by '#id' teaches that control, so coverage counts it.
  const targetIds=step=>[].concat(step.target||[]).filter(entry=>typeof entry==='string'&&/^#[\w-]+$/.test(entry.trim())).map(entry=>entry.trim().slice(1));
  const describe=({id,group,title,summary,steps,needs,external})=>({id,group:group||'',title,summary:summary||'',steps:steps.length,needs:needs||'',external:Boolean(external)});
  // What the current step points at: the checks measure the outline against this.
  const aim=()=>{if(!run)return null;try{return targetOf(run.item.steps[run.index])||null;}catch{return null;}};
  return {version:VERSION,context,open,start,stop:()=>finish(false),next:advance,auto,probe,aim,list:()=>offered().map(describe),all:()=>LESSONS.map(describe),
    covered:()=>[...new Set(LESSONS.flatMap(item=>item.steps.flatMap(step=>[step.action,...(step.covers||[]),...targetIds(step)].filter(Boolean))))],
    named:()=>[...new Set(LESSONS.flatMap(item=>item.steps.flatMap(step=>[step.action,...(step.covers||[])].filter(Boolean))))],
    current:()=>run?{id:run.item.id,step:run.index+1,of:run.item.steps.length,title:run.item.steps[run.index].title}:null,
    chooser,panel,outline};
}
window.AppTutorials={version:VERSION,install,standIn};
})();
