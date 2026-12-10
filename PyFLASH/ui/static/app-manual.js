/* app-manual.js - tutorial-kit 1.3 (ui-design skill). Copy into an app with
   `python <ui-design>/scripts/tutorial_kit.py install --dest <static folder>`; do not edit the copy.

   The manual inside the app: the guide pages shipped with the package, with a page list,
   a search across all pages, links between pages, and buttons that open the tutorials.
   Pages come from one static script beside the app (manual-pages.js, written by
   `tutorial_kit.py build-manual` from the package's guide/*.md), so opening the manual asks
   nothing of the server. Generalised from BioSchematic's help-manual.js.
   Classic script: exposes window.AppManual. */
(function(){
'use strict';
const VERSION='1.3';
function inline(host,text,onTopic){
  // Code, bold, italic and links; everything else is plain text.
  const pattern=/(`[^`]+`|\*\*[^*]+\*\*|\*[^*\s][^*]*\*|\[[^\]]+\]\([^)\s]+\))/g;
  for(const part of String(text).split(pattern)){
    if(!part)continue;
    let node;
    if(part.startsWith('`')){node=document.createElement('code');node.textContent=part.slice(1,-1);}
    else if(part.startsWith('**')){node=document.createElement('strong');inline(node,part.slice(2,-2),onTopic);}
    else if(part.startsWith('*')&&part.endsWith('*')&&part.length>2){node=document.createElement('em');inline(node,part.slice(1,-1),onTopic);}
    else if(part.startsWith('[')&&/\]\([^)\s]+\)$/.test(part)){
      const cut=part.lastIndexOf(']('),label=part.slice(1,cut),target=part.slice(cut+2,-1),page=target.match(/^([a-z0-9_-]+)\.md(#.*)?$/i);
      if(page){node=document.createElement('button');node.type='button';node.className='app-manual-link';node.dataset.topic=page[1];node.addEventListener('click',()=>onTopic(page[1]));}
      else if(/^https?:\/\//i.test(target)){node=document.createElement('a');node.href=target;node.target='_blank';node.rel='noopener noreferrer';}
      else node=document.createElement('span');
      inline(node,label,onTopic);
    }else node=document.createTextNode(part);
    host.append(node);
  }
}
function renderMarkdown(text,onTopic=()=>{}){
  const out=document.createDocumentFragment();
  const lines=String(text).replace(/<!--[\s\S]*?-->/g,'').replace(/\r\n?/g,'\n').split('\n');
  let index=0;
  const add=(tag,content)=>{const node=document.createElement(tag);inline(node,content,onTopic);out.append(node);return node;};
  while(index<lines.length){
    const line=lines[index];
    if(!line.trim()){index++;continue;}
    if(/^```/.test(line)){
      const code=[];index++;while(index<lines.length&&!/^```/.test(lines[index]))code.push(lines[index++]);index++;
      const block=document.createElement('pre'),inner=document.createElement('code');inner.textContent=code.join('\n');block.append(inner);out.append(block);continue;
    }
    const heading=line.match(/^(#{1,4})\s+(.*)$/);
    if(heading){add('h'+Math.min(4,heading[1].length+1),heading[2]);index++;continue;}
    if(/^\s*\|.*\|\s*$/.test(line)){
      const rows=[];while(index<lines.length&&/^\s*\|.*\|\s*$/.test(lines[index]))rows.push(lines[index++]);
      const table=document.createElement('table');
      rows.filter(row=>!/^\s*\|[\s:|-]+\|\s*$/.test(row)).forEach((row,number)=>{
        const tr=document.createElement('tr');
        for(const cell of row.trim().slice(1,-1).split('|')){const td=document.createElement(number?'td':'th');inline(td,cell.trim(),onTopic);tr.append(td);}
        table.append(tr);
      });
      out.append(table);continue;
    }
    if(/^>\s?/.test(line)){
      const quote=[];while(index<lines.length&&/^>\s?/.test(lines[index]))quote.push(lines[index++].replace(/^>\s?/,''));
      const node=document.createElement('blockquote');inline(node,quote.join(' '),onTopic);out.append(node);continue;
    }
    const bullet=/^\s*([-*]|\d+\.)\s+/;
    if(bullet.test(line)){
      const list=document.createElement(/^\s*\d+\./.test(line)?'ol':'ul');
      while(index<lines.length&&(bullet.test(lines[index])||(/^\s{2,}\S/.test(lines[index])&&list.lastChild))){
        if(bullet.test(lines[index])){const item=document.createElement('li');inline(item,lines[index].replace(bullet,''),onTopic);list.append(item);}
        else{list.lastChild.append(' ');inline(list.lastChild,lines[index].trim(),onTopic);}
        index++;
      }
      out.append(list);continue;
    }
    const text=[];
    while(index<lines.length&&lines[index].trim()&&!/^(#{1,4}\s|```|>|\s*\|.*\|\s*$)/.test(lines[index])&&!bullet.test(lines[index]))text.push(lines[index++].trim());
    add('p',text.join(' '));
  }
  return out;
}

/* options:
     pages        array of {topic,title,content}, or a function returning one (or a Promise);
                  default: window.APP_MANUAL_PAGES.topics from manual-pages.js
     title        window heading (default 'Help')
     opener       the Help button: an existing button to use, an element to append a new one to,
                  {before|after|append: selector}, or null for none
     openerLabel  text on that button (default 'Help')
     tutorials    the object returned by AppTutorials.install, for the Tutorials button
     buttons      extra [{id,label,run}] under the page list (for example a keyboard-shortcut list)
     tell         how to show an error message */
function install(options){
  const opt=Object.assign({pages:null,title:'Help',opener:null,openerLabel:'Help',tutorials:null,buttons:[],tell:message=>console.warn(message)},options||{});
  const make=(tag,className,text)=>{const node=document.createElement(tag);if(className)node.className=className;if(text)node.textContent=text;if(tag==='button')node.type='button';return node;};
  const panel=make('dialog','app-manual');panel.id='app-manual';panel.setAttribute('aria-label',opt.title);
  const heading=make('div','app-tutorial-heading');const close=make('button','app-tutorial-close','Close');close.addEventListener('click',()=>panel.close());
  heading.append(make('strong','',opt.title),close);
  const search=make('input');search.id='app-manual-search';search.type='search';search.placeholder='Search the manual';search.setAttribute('aria-label','Search the manual');search.autocomplete='off';
  const topicsHost=make('div','app-manual-topics');topicsHost.id='app-manual-topics';topicsHost.setAttribute('role','list');
  const nav=make('nav','app-manual-nav');nav.setAttribute('aria-label','Manual pages');nav.append(search,topicsHost);
  if(opt.tutorials){const lessons=make('button','app-manual-extra','Tutorials');lessons.id='app-manual-tutorials';lessons.addEventListener('click',()=>{panel.close();opt.tutorials.open();});nav.append(lessons);}
  for(const extra of opt.buttons||[]){const button=make('button','app-manual-extra',extra.label);if(extra.id)button.id=extra.id;button.addEventListener('click',()=>extra.run(panel));nav.append(button);}
  const page=make('article','app-manual-page');page.id='app-manual-page';page.tabIndex=0;
  const body=make('div','app-manual-body');body.append(nav,page);panel.append(heading,body);document.body.append(panel);
  panel.addEventListener('keydown',event=>{if(event.key!=='Escape')event.stopPropagation();});

  let topics=null,current=null,request=0;
  async function all(){
    const source=typeof opt.pages==='function'?await opt.pages():(opt.pages||window.APP_MANUAL_PAGES?.topics);
    if(!Array.isArray(source))throw new Error('The manual could not be loaded.');
    return source;
  }
  const contentOf=topic=>(topics||[]).find(item=>item.topic===topic)?.content||'';
  function list(matches=null){
    topicsHost.replaceChildren();
    const visible=(topics||[]).filter(item=>!matches||matches.has(item.topic));
    if(!visible.length){topicsHost.append(make('p','app-tutorial-intro',matches?'No page mentions that.':'Loading...'));return;}
    for(const item of visible){
      const entry=make('button','app-manual-topic',item.title);entry.dataset.topic=item.topic;entry.setAttribute('aria-current',String(item.topic===current));
      entry.addEventListener('click',()=>show(item.topic));topicsHost.append(entry);
    }
  }
  function show(topic){
    const token=++request;current=topic;
    // A link can lead to a page the search had filtered out; show the full list again.
    if(![...topicsHost.children].some(entry=>entry.dataset?.topic===topic)){search.value='';list();}
    for(const entry of topicsHost.children)entry.setAttribute?.('aria-current',String(entry.dataset.topic===topic));
    if(token!==request)return;
    page.replaceChildren(renderMarkdown(contentOf(topic),show));page.scrollTop=0;
    // Take the reader to the first place their search words appear.
    const words=search.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    if(words.length){const hit=[...page.children].find(node=>words.some(word=>node.textContent.toLowerCase().includes(word)));if(hit){hit.scrollIntoView({block:'start'});hit.classList.add('app-manual-hit');}}
  }
  let timer=0;
  search.addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(()=>{
    const words=search.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    if(!words.length){list();return;}
    const found=new Set((topics||[]).filter(item=>{const text=(item.title+' '+item.content).toLowerCase();return words.every(word=>text.includes(word));}).map(item=>item.topic));
    list(found);
    if(found.size&&!found.has(current))show([...found][0]);else if(current)show(current);
  },150);});
  async function open(topic){
    if(!panel.open)panel.showModal();
    try{
      if(!topics){list();topics=await all();}
      list();show(topics.some(item=>item.topic===topic)?topic:current||topics[0]?.topic);
    }catch(error){page.replaceChildren(make('p','app-tutorial-intro',error.message));opt.tell(error.message);}
  }
  let opener=null;
  if(opt.opener){
    const spec=opt.opener,own=spec instanceof Element&&spec.matches('button,[role=button]');
    // An existing button becomes the opener; any other element or selector says where a new one goes.
    opener=own?spec:make('button','app-manual-open',opt.openerLabel);if(!opener.id)opener.id='app-manual-open';
    opener.title=opener.title||'Open the manual';opener.setAttribute('aria-haspopup','dialog');
    opener.addEventListener('click',()=>open());
    if(own){}
    else if(spec instanceof Element)spec.append(opener);
    else{const where=document.querySelector(spec.before||spec.after||spec.append);
      if(!where)opt.tell('Help button target not found: '+(spec.before||spec.after||spec.append));
      else if(spec.before)where.before(opener);else if(spec.after)where.after(opener);else where.append(opener);}
  }
  return {version:VERSION,open,close:()=>panel.close(),topic:()=>current,topics:()=>(topics||[]).map(({topic,title})=>({topic,title})),panel,opener};
}
window.AppManual={version:VERSION,install,renderMarkdown};
})();
